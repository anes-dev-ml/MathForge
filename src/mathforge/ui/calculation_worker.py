"""Supervise isolated calculations, with bounded reuse for graph and surface requests."""

import sys
from pathlib import Path

import psutil
from PySide6.QtCore import (
    QElapsedTimer,
    QObject,
    QProcess,
    QProcessEnvironment,
    Qt,
    QTimer,
    Signal,
    Slot,
)

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)
from mathforge.application.protocol import (
    GRAPH_FRAME_OVERHEAD,
    GRAPH_WORKER_MAX_JOBS,
    GRAPH_WORKER_OPERATIONS,
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    MAX_STDERR_BYTES,
    ProtocolError,
    ProtocolLimit,
    decode_graph_frame,
    decode_result,
    encode_graph_frame,
    encode_request,
)
from mathforge.application.worker_environment import WORKER_THREAD_ENV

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
GRAPH_IDLE_TIMEOUT_MS = 30_000


def worker_command() -> tuple[str, list[str]]:
    """Use a console worker in frozen builds so standard streams remain available."""
    if getattr(sys, "frozen", False):
        name = "MathForgeWorker.exe" if sys.platform == "win32" else "MathForgeWorker"
        return str(Path(sys.executable).resolve().parent / "worker" / name), []
    return sys.executable, ["-I", "-m", "mathforge", "--worker"]


def graph_worker_command() -> tuple[str, list[str]]:
    executable, arguments = worker_command()
    if getattr(sys, "frozen", False):
        return executable, ["--graph-worker"]
    return executable, [*arguments[:-1], "--graph-worker"]


class CalculationWorker(QObject):
    """One active request, one terminal result, optionally retain an idle graph child."""

    finished = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        timeout_ms: int | None = None,
        memory_bytes: int = DEFAULT_MEMORY_BYTES,
        reuse_graph: bool = False,
    ) -> None:
        super().__init__(parent)
        if (timeout_ms is not None and timeout_ms < 1) or memory_bytes < 1:
            raise ValueError("Worker limits must be positive.")
        self._configured_timeout_ms = timeout_ms
        self._timeout_ms = timeout_ms if timeout_ms is not None else DEFAULT_TIMEOUT_MS
        self._memory_bytes = memory_bytes
        self._peak_rss_bytes = 0
        self._peak_private_bytes = 0
        self._process: QProcess | None = None
        self._active = False
        self._reuse_graph = reuse_graph
        self._persistent = False
        self._sequence = 0
        self._retiring: set[QProcess] = set()
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(GRAPH_IDLE_TIMEOUT_MS)
        self._idle.timeout.connect(self.release_idle)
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
        return self._active

    @property
    def memory_diagnostics(self) -> dict[str, int]:
        """Highest sampled worker memory values in this supervisor session."""
        return {
            "peak_rss_bytes": self._peak_rss_bytes,
            "peak_private_bytes": self._peak_private_bytes,
            "budget_bytes": self._memory_bytes,
        }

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
        persistent = self._reuse_graph and request.operation in GRAPH_WORKER_OPERATIONS
        process = self._process
        if process is not None and (
            not persistent or process.state() != QProcess.ProcessState.Running
        ):
            self._retire(process)
            process = None
        self._idle.stop()
        self._active = True
        self._persistent = persistent
        self._sequence = self._sequence + 1 if process is not None else 1
        self._pending = (
            encode_graph_frame(self._sequence, payload, MAX_REQUEST_BYTES)
            if persistent
            else payload
        )
        self._stdout.clear()
        self._stderr_bytes = 0
        self._override = None
        self._elapsed.start()
        self._deadline.start(self._timeout_ms)
        if process is not None:
            self._send_pending(process)
            return True
        process = QProcess(self)
        self._process = process

        # Receiver-bound slots avoid lambda reference cycles around QProcess.
        process.started.connect(self._started_signal)
        process.readyReadStandardOutput.connect(self._output_signal)
        process.readyReadStandardError.connect(self._output_signal)
        process.finished.connect(self._finished_signal)
        process.errorOccurred.connect(self._error_signal)

        executable, arguments = graph_worker_command() if persistent else worker_command()
        # Set the policy before the bootloader or Python can import NumPy.
        # Do not change the GUI's environment or inherit conflicting thread counts.
        environment = QProcessEnvironment.systemEnvironment()
        for name, value in WORKER_THREAD_ENV.items():
            environment.insert(name, value)
        process.setProcessEnvironment(environment)
        process.setProgram(executable)
        process.setArguments(arguments)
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
        self._send_pending(process)

    def _send_pending(self, process: QProcess) -> None:
        self._check_resources()
        if self._override is not None or process is not self._process:
            return
        if process.write(self._pending) != len(self._pending):
            self._stop(CalculationStatus.FAILED, "Could not send calculation request.")
        elif not self._persistent:
            process.closeWriteChannel()
        self._pending = b""

    def _drain(self, process: QProcess) -> None:
        if process is not self._process:
            return
        output = process.readAllStandardOutput()
        errors = process.readAllStandardError()
        if self._override is not None:
            return
        if not self._active:
            if output.size() or errors.size():
                self._retire(process)  # unsolicited child output, never a new result
            return
        self._stderr_bytes += errors.size()
        budget = MAX_RESPONSE_BYTES + (GRAPH_FRAME_OVERHEAD if self._persistent else 0)
        # Never retain stderr or append oversized stdout to the application buffer.
        if len(self._stdout) + output.size() > budget or self._stderr_bytes > MAX_STDERR_BYTES:
            self._stop(CalculationStatus.LIMIT, "Worker output exceeded its size budget.")
            return
        self._stdout.extend(bytes(output))
        if self._persistent and b"\n" in self._stdout:
            self._check_resources()
            if self._override is not None or process is not self._process:
                return
            try:
                payload = decode_graph_frame(
                    bytes(self._stdout), self._sequence, MAX_RESPONSE_BYTES
                )
                result = decode_result(payload)
            except ProtocolLimit as error:
                self._stop(CalculationStatus.LIMIT, str(error))
            except ProtocolError:
                self._stop(CalculationStatus.FAILED, "Invalid calculation worker response.")
            else:
                self._complete(process, result, retain=True)

    def _check_resources(self) -> None:
        process = self._process
        if process is None or self._override is not None:
            return
        if self._active and self._elapsed.elapsed() >= self._timeout_ms:
            self._timeout()
            return
        pid = process.processId()
        if not pid:
            return
        try:
            memory = psutil.Process(pid).memory_info()
            private = getattr(memory, "private", 0)
            self._peak_rss_bytes = max(self._peak_rss_bytes, memory.rss)
            self._peak_private_bytes = max(self._peak_private_bytes, private)
            used = max(memory.rss, private)
        except psutil.NoSuchProcess:
            return  # normal exit notification may be queued
        except (psutil.AccessDenied, OSError):
            self._stop(CalculationStatus.FAILED, "Unable to monitor worker memory.")
            return
        if used > self._memory_bytes:
            self._stop(
                CalculationStatus.LIMIT,
                "Calculation exceeded the worker memory budget "
                f"({used / 2**20:.1f} MiB used; {self._memory_bytes / 2**20:.1f} MiB allowed).",
            )

    def cancel(self) -> None:
        if self._active:
            self._stop(CalculationStatus.CANCELLED, "Calculation cancelled.")

    def _timeout(self) -> None:
        self._stop(CalculationStatus.TIMEOUT, "Calculation exceeded the time limit.")

    def _stop(self, status: CalculationStatus, text: str) -> None:
        process = self._process
        if process is None or self._override is not None:
            return  # preserve the first terminal cause
        if not self._active:
            self._retire(process)
            return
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
        if process is not self._process:
            return
        if not self._active:
            self._retire(process)
            return
        if self._override is not None:
            result = self._override
        elif self._elapsed.elapsed() >= self._timeout_ms:
            result = CalculationResult(
                CalculationStatus.TIMEOUT, "Calculation exceeded the time limit."
            )
        elif self._persistent or exit_code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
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

    def _complete(self, process: QProcess, result: CalculationResult, *, retain=False) -> None:
        if process is not self._process:
            return
        self._deadline.stop()
        self._active = False
        self._pending = b""
        self._stdout.clear()
        self._stderr_bytes = 0
        self._override = None
        if (
            retain
            and self._persistent
            and self._sequence < GRAPH_WORKER_MAX_JOBS
            and result.status not in (CalculationStatus.LIMIT, CalculationStatus.FAILED)
            and process.state() == QProcess.ProcessState.Running
            and not self._closing
        ):
            self._idle.start()
        else:
            self._retire(process)
        if not self._closing:
            self.finished.emit(result)

    def release_idle(self) -> None:
        """Release a warm child without cancelling an active request."""
        if not self._active and self._process is not None:
            self._retire(self._process)

    def _retire(self, process: QProcess) -> None:
        """Detach first: queued signals from the retired child cannot affect a new job."""
        if process is not self._process:
            return
        self._idle.stop()
        self._monitor.stop()
        self._process = None
        self._sequence = 0
        self._persistent = False
        process.started.disconnect(self._started_signal)
        process.readyReadStandardOutput.disconnect(self._output_signal)
        process.readyReadStandardError.disconnect(self._output_signal)
        process.finished.disconnect(self._finished_signal)
        process.errorOccurred.disconnect(self._error_signal)
        if process.state() == QProcess.ProcessState.NotRunning:
            process.deleteLater()
        else:
            self._retiring.add(process)
            process.finished.connect(self._retired_signal)
            process.errorOccurred.connect(self._retired_error)
            process.kill()

    @Slot(int, QProcess.ExitStatus)
    def _retired_signal(self, _code, _status) -> None:
        process = self.sender()
        if process in self._retiring:
            self._retiring.discard(process)
            process.deleteLater()

    @Slot(QProcess.ProcessError)
    def _retired_error(self, error) -> None:
        process = self.sender()
        if error == QProcess.ProcessError.FailedToStart and process in self._retiring:
            self._retiring.discard(process)
            process.deleteLater()

    def shutdown(self) -> None:
        self._closing = True
        process = self._process
        if process is not None:
            if self._active:
                self.cancel()
                if process is self._process:
                    process.waitForFinished(1000)
            else:
                self._retire(process)
        for retired in tuple(self._retiring):
            if retired in self._retiring:
                retired.waitForFinished(1000)
