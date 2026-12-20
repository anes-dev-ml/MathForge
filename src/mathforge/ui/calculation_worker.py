"""Supervise a fresh local calculation process for each request."""

import sys
from pathlib import Path

import psutil
from PySide6.QtCore import QElapsedTimer, QObject, QProcess, Qt, QTimer, Signal, Slot

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)
from mathforge.application.protocol import (
    MAX_RESPONSE_BYTES,
    MAX_STDERR_BYTES,
    ProtocolError,
    ProtocolLimit,
    decode_result,
    encode_request,
)

DEFAULT_TIMEOUT_MS = 8000
EXTENDED_TIMEOUT_MS = 20000
EXTENDED_OPERATIONS = frozenset(
    {
        CalculationOperation.LIMIT,
        CalculationOperation.LIMIT_LHOPITAL,
        CalculationOperation.TAYLOR,
        CalculationOperation.NUMERIC_INTEGRAL,
        CalculationOperation.NUMERIC_ROOT,
        CalculationOperation.GRAPH_INTEGRAL,
        CalculationOperation.GRAPH_AREA,
    }
)
DEFAULT_MEMORY_BYTES = 384 * 1024 * 1024
MONITOR_INTERVAL_MS = 100


def worker_command() -> tuple[str, list[str]]:
    """Use a console worker in frozen builds so standard streams remain available."""
    if getattr(sys, "frozen", False):
        name = "MathForgeWorker.exe" if sys.platform == "win32" else "MathForgeWorker"
        return str(Path(sys.executable).resolve().parent / "worker" / name), []
    return sys.executable, ["-I", "-m", "mathforge", "--worker"]


class CalculationWorker(QObject):
    """One active child, one terminal result, no reused process buffers."""

    finished = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        timeout_ms: int | None = None,
        memory_bytes: int = DEFAULT_MEMORY_BYTES,
    ) -> None:
        super().__init__(parent)
        if (timeout_ms is not None and timeout_ms < 1) or memory_bytes < 1:
            raise ValueError("Worker limits must be positive.")
        self._configured_timeout_ms = timeout_ms
        self._timeout_ms = timeout_ms if timeout_ms is not None else DEFAULT_TIMEOUT_MS
        self._memory_bytes = memory_bytes
        self._process: QProcess | None = None
        self._pending = b""
        self._stdout = bytearray()
        self._stderr_bytes = 0
        self._override: CalculationResult | None = None
        self._closing = False
        self._elapsed = QElapsedTimer()
        self._deadline = QTimer(self)
        self._deadline.setSingleShot(True)
        self._deadline.setTimerType(Qt.TimerType.PreciseTimer)
        self._deadline.timeout.connect(self._timeout)
        self._monitor = QTimer(self)
        self._monitor.setInterval(MONITOR_INTERVAL_MS)
        self._monitor.timeout.connect(self._check_resources)

    @property
    def busy(self) -> bool:
        return self._process is not None

    def start(self, request: CalculationRequest) -> bool:
        """Return False if busy/closed; accepted requests complete exactly once."""
        if self.busy or self._closing:
            return False
        try:
            payload = encode_request(request)
        except ProtocolLimit as error:
            self.finished.emit(CalculationResult(CalculationStatus.LIMIT, str(error)))
            return True
        except ProtocolError:
            self.finished.emit(
                CalculationResult(CalculationStatus.INVALID, "Invalid calculation request.")
            )
            return True

        self._timeout_ms = (
            self._configured_timeout_ms
            if self._configured_timeout_ms is not None
            else EXTENDED_TIMEOUT_MS
            if request.operation in EXTENDED_OPERATIONS
            else DEFAULT_TIMEOUT_MS
        )
        process = QProcess(self)
        self._process = process
        self._pending = payload
        self._stdout.clear()
        self._stderr_bytes = 0
        self._override = None

        # Receiver-bound slots avoid lambda reference cycles around QProcess.
        process.started.connect(self._started_signal)
        process.readyReadStandardOutput.connect(self._output_signal)
        process.readyReadStandardError.connect(self._output_signal)
        process.finished.connect(self._finished_signal)
        process.errorOccurred.connect(self._error_signal)

        executable, arguments = worker_command()
        process.setProgram(executable)
        process.setArguments(arguments)
        self._elapsed.start()
        self._deadline.start(self._timeout_ms)
        process.start()
        return True

    @Slot()
    def _started_signal(self) -> None:
        process = self.sender()
        if isinstance(process, QProcess):
            self._on_started(process)

    @Slot()
    def _output_signal(self) -> None:
        process = self.sender()
        if isinstance(process, QProcess):
            self._drain(process)

    @Slot(int, QProcess.ExitStatus)
    def _finished_signal(self, code: int, status: QProcess.ExitStatus) -> None:
        process = self.sender()
        if isinstance(process, QProcess):
            self._on_finished(process, code, status)

    @Slot(QProcess.ProcessError)
    def _error_signal(self, error: QProcess.ProcessError) -> None:
        process = self.sender()
        if isinstance(process, QProcess):
            self._on_error(process, error)

    def _on_started(self, process: QProcess) -> None:
        if process is not self._process:
            return
        if self._override is not None:
            process.kill()
            return
        if self._elapsed.elapsed() >= self._timeout_ms:
            self._timeout()
            return
        self._monitor.start()
        self._check_resources()
        if self._override is not None:
            return
        if process.write(self._pending) != len(self._pending):
            self._stop(CalculationStatus.FAILED, "Could not send calculation request.")
        else:
            process.closeWriteChannel()

    def _drain(self, process: QProcess) -> None:
        if process is not self._process:
            return
        output = process.readAllStandardOutput()
        errors = process.readAllStandardError()
        if self._override is not None:
            return
        self._stderr_bytes += errors.size()
        # Never retain stderr or append oversized stdout to the application buffer.
        if (
            len(self._stdout) + output.size() > MAX_RESPONSE_BYTES
            or self._stderr_bytes > MAX_STDERR_BYTES
        ):
            self._stop(CalculationStatus.LIMIT, "Worker output exceeded its size budget.")
            return
        self._stdout.extend(bytes(output))

    def _check_resources(self) -> None:
        process = self._process
        if process is None or self._override is not None:
            return
        if self._elapsed.elapsed() >= self._timeout_ms:
            self._timeout()
            return
        pid = process.processId()
        if not pid:
            return
        try:
            memory = psutil.Process(pid).memory_info()
            used = max(memory.rss, getattr(memory, "private", 0))
        except psutil.NoSuchProcess:
            return  # normal exit notification may be queued
        except (psutil.AccessDenied, OSError):
            self._stop(CalculationStatus.FAILED, "Unable to monitor worker memory.")
            return
        if used > self._memory_bytes:
            self._stop(CalculationStatus.LIMIT, "Calculation exceeded the worker memory budget.")

    def cancel(self) -> None:
        self._stop(CalculationStatus.CANCELLED, "Calculation cancelled.")

    def _timeout(self) -> None:
        self._stop(CalculationStatus.TIMEOUT, "Calculation exceeded the time limit.")

    def _stop(self, status: CalculationStatus, text: str) -> None:
        process = self._process
        if process is None or self._override is not None:
            return  # preserve the first terminal cause
        self._override = CalculationResult(status, text)
        self._deadline.stop()
        self._monitor.stop()
        process.kill()

    def _on_error(self, process: QProcess, error: QProcess.ProcessError) -> None:
        if process is not self._process:
            return
        if error == QProcess.ProcessError.FailedToStart:
            self._complete(
                process,
                self._override
                or CalculationResult(CalculationStatus.FAILED, "Worker could not start."),
            )
        elif error in (QProcess.ProcessError.ReadError, QProcess.ProcessError.WriteError):
            self._stop(CalculationStatus.FAILED, "Worker communication failed.")
        # Crashed is followed by finished; process exit is handled there.

    def _on_finished(
        self, process: QProcess, exit_code: int, exit_status: QProcess.ExitStatus
    ) -> None:
        if process is not self._process:
            return
        self._drain(process)
        if self._override is not None:
            result = self._override
        elif self._elapsed.elapsed() >= self._timeout_ms:
            result = CalculationResult(
                CalculationStatus.TIMEOUT, "Calculation exceeded the time limit."
            )
        elif exit_code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
            result = CalculationResult(
                CalculationStatus.FAILED, "Calculation worker exited unexpectedly."
            )
        else:
            try:
                result = decode_result(bytes(self._stdout))
            except ProtocolLimit as error:
                result = CalculationResult(CalculationStatus.LIMIT, str(error))
            except ProtocolError:
                result = CalculationResult(
                    CalculationStatus.FAILED, "Invalid calculation worker response."
                )
        self._complete(process, result)

    def _complete(self, process: QProcess, result: CalculationResult) -> None:
        if process is not self._process:
            return
        self._deadline.stop()
        self._monitor.stop()
        self._process = None
        self._pending = b""
        self._stdout.clear()
        self._stderr_bytes = 0
        self._override = None
        process.started.disconnect(self._started_signal)
        process.readyReadStandardOutput.disconnect(self._output_signal)
        process.readyReadStandardError.disconnect(self._output_signal)
        process.finished.disconnect(self._finished_signal)
        process.errorOccurred.disconnect(self._error_signal)
        process.deleteLater()
        if not self._closing:
            self.finished.emit(result)

    def shutdown(self) -> None:
        self._closing = True
        process = self._process
        if process is not None:
            self.cancel()
            # Only application shutdown waits, and only for a bounded interval.
            if process is self._process:
                process.waitForFinished(1000)
