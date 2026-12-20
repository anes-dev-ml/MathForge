"""Qt supervision of one local symbolic computation process at a time."""

import json
import sys
from dataclasses import asdict

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from mathforge.application.calculator import (
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)


class CalculationWorker(QObject):
    finished = Signal(object)

    def __init__(self, parent: QObject | None = None, *, timeout_ms: int = 8000) -> None:
        super().__init__(parent)
        self._process = QProcess(self)
        self._process.started.connect(self._send_request)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(timeout_ms)
        self._timer.timeout.connect(self._timeout)
        self._pending: bytes | None = None
        self._override: CalculationResult | None = None

    @property
    def busy(self) -> bool:
        return self._pending is not None

    def start(self, request: CalculationRequest) -> None:
        if self.busy:
            return
        self._pending = json.dumps(asdict(request)).encode("utf-8")
        self._override = None
        self._process.setProgram(sys.executable)
        self._process.setArguments(["-m", "mathforge.application.worker"])
        self._timer.start()
        self._process.start()

    def _send_request(self) -> None:
        if self._pending is not None:
            self._process.write(self._pending)
            self._process.closeWriteChannel()

    def cancel(self) -> None:
        self._stop(CalculationStatus.CANCELLED, "Calculation cancelled.")

    def _timeout(self) -> None:
        self._stop(CalculationStatus.TIMEOUT, "Calculation exceeded the time limit.")

    def _stop(self, status: CalculationStatus, text: str) -> None:
        if self.busy:
            self._override = CalculationResult(status, text)
            self._process.kill()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._complete(CalculationResult(CalculationStatus.FAILED, "Worker could not start."))

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        output = bytes(self._process.readAllStandardOutput())
        self._process.readAllStandardError()
        if not self.busy:
            return
        if self._override is not None:
            self._complete(self._override)
            return
        try:
            if exit_code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
                raise ValueError("Worker failed.")
            data = json.loads(output)
            result = CalculationResult(
                CalculationStatus(data["status"]),
                data["text"],
                data["formatted"],
                data["latex"],
                data["note"],
            )
        except (ValueError, KeyError, TypeError):
            result = CalculationResult(CalculationStatus.FAILED, "Calculation worker failed.")
        self._complete(result)

    def _complete(self, result: CalculationResult) -> None:
        self._timer.stop()
        self._pending = None
        self._override = None
        self.finished.emit(result)

    def shutdown(self) -> None:
        if self.busy:
            self.cancel()
            self._process.waitForFinished(1000)
