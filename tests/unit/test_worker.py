"""Failure injection and repeat-use tests for the Qt worker supervisor."""

import sys
from pathlib import Path

import pytest
from PySide6.QtTest import QTest

from mathforge.application.calculator import CalculationRequest
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.application.protocol import MAX_RESPONSE_BYTES, MAX_STDERR_BYTES
from mathforge.ui import calculation_worker as module
from mathforge.ui.calculation_worker import CalculationWorker


def wait_for_result(results, count=1, timeout_ms=10000):
    for _ in range(timeout_ms // 20):
        if len(results) >= count:
            return
        QTest.qWait(20)
    pytest.fail("Worker did not complete in time.")


def inject(monkeypatch, program):
    monkeypatch.setattr(module, "worker_command", lambda: (sys.executable, ["-c", program]))


@pytest.mark.parametrize(
    ("program", "status"),
    [
        ("import sys; sys.stdin.buffer.read(); sys.exit(7)", Status.FAILED),
        ("import sys; sys.stdin.buffer.read(); print('not json')", Status.FAILED),
        (f"import sys; sys.stdin.buffer.read(); print('x'*{MAX_RESPONSE_BYTES + 1})", Status.LIMIT),
        (
            f"import sys; sys.stdin.buffer.read(); sys.stderr.write('x'*{MAX_STDERR_BYTES + 1})",
            Status.LIMIT,
        ),
        (
            'import sys; sys.stdin.buffer.read(); print(\'{"version":1,"result":{}}\')',
            Status.FAILED,
        ),
    ],
)
def test_failed_job_recovers(app, monkeypatch, program, status):
    worker = CalculationWorker()
    results = []
    worker.finished.connect(results.append)
    original = module.worker_command
    inject(monkeypatch, program)
    try:
        assert worker.start(CalculationRequest("1+1"))
        wait_for_result(results)
        assert results[0].status is status
        assert not worker.busy
        monkeypatch.setattr(module, "worker_command", original)
        assert worker.start(CalculationRequest("2+3"))
        wait_for_result(results, 2)
        assert results[1].text == "5"
        assert results[1].status is Status.EXACT
    finally:
        worker.shutdown()


def test_start_failure_and_recovery(app, monkeypatch, tmp_path: Path):
    worker = CalculationWorker()
    results = []
    worker.finished.connect(results.append)
    original = module.worker_command
    monkeypatch.setattr(module, "worker_command", lambda: (str(tmp_path / "nonexistent.exe"), []))
    try:
        worker.start(CalculationRequest("2"))
        wait_for_result(results)
        assert results[0].status is Status.FAILED
        monkeypatch.setattr(module, "worker_command", original)
        worker.start(CalculationRequest("3"))
        wait_for_result(results, 2)
        assert results[1].text == "3"
    finally:
        worker.shutdown()


def test_memory_budget(app, monkeypatch):
    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(3)")
    worker = CalculationWorker(memory_bytes=1)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(CalculationRequest("1"))
        wait_for_result(results)
        assert results[0].status is Status.LIMIT
        assert "memory" in results[0].text
    finally:
        worker.shutdown()


def test_cancel_first_cause_and_reject_overlap(app, monkeypatch):
    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(3)")
    worker = CalculationWorker(timeout_ms=500)
    results = []
    worker.finished.connect(results.append)
    try:
        assert worker.start(CalculationRequest("1"))
        assert not worker.start(CalculationRequest("2"))
        worker.cancel()
        worker.cancel()
        wait_for_result(results)
        QTest.qWait(550)
        assert len(results) == 1
        assert results[0].status is Status.CANCELLED
    finally:
        worker.shutdown()


def test_timeout_then_recovery(app, monkeypatch):
    original = module.worker_command
    worker = CalculationWorker(timeout_ms=2000)
    results = []
    worker.finished.connect(results.append)
    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(4)")
    try:
        worker.start(CalculationRequest("1"))
        wait_for_result(results)
        assert results[0].status is Status.TIMEOUT
        monkeypatch.setattr(module, "worker_command", original)
        worker.start(CalculationRequest("2"))
        wait_for_result(results, 2)
        assert results[1].status is Status.EXACT
        assert results[1].text == "2"
    finally:
        worker.shutdown()


def test_repeat_jobs_and_invalid_request(app):
    worker = CalculationWorker()
    results = []
    worker.finished.connect(results.append)
    try:
        for index in range(5):
            worker.start(CalculationRequest(f"{index}+1"))
            wait_for_result(results, index + 1)
            assert results[index].text == str(index + 1)
        worker.start(CalculationRequest("1" * 513))
        assert len(results) == 6
        assert results[-1].status is Status.LIMIT
        assert not worker.busy
    finally:
        worker.shutdown()


def test_shutdown_no_result_or_new_request(app, monkeypatch):
    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(3)")
    worker = CalculationWorker()
    results = []
    worker.finished.connect(results.append)
    worker.start(CalculationRequest("1"))
    worker.shutdown()
    QTest.qWait(100)
    assert not worker.busy
    assert not worker.start(CalculationRequest("2"))
    assert not results


def test_event_loop_stays_responsive_during_computation(app, monkeypatch):
    from PySide6.QtCore import QTimer

    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(3)")
    worker = CalculationWorker()
    results = []
    ticks = []
    timer = QTimer()
    timer.setInterval(25)
    timer.timeout.connect(lambda: ticks.append(1))
    worker.finished.connect(results.append)
    try:
        timer.start()
        worker.start(CalculationRequest("1"))
        QTest.qWait(250)
        assert worker.busy
        assert len(ticks) >= 3
        worker.cancel()
        wait_for_result(results)
        assert results[0].status is Status.CANCELLED
    finally:
        timer.stop()
        worker.shutdown()


def test_frozen_dispatch_command_shape(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    name = "MathForgeWorker.exe" if sys.platform == "win32" else "MathForgeWorker"
    expected = Path(sys.executable).resolve().parent / "worker" / name
    assert module.worker_command() == (str(expected), [])


def test_source_worker_uses_isolated_python_mode(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert module.worker_command() == (sys.executable, ["-I", "-m", "mathforge", "--worker"])


def test_extended_budget_is_selected_only_for_expensive_operations(app, monkeypatch):
    from mathforge.application.calculator import CalculationOperation

    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(5)")
    worker = CalculationWorker()
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(CalculationRequest("sin(x)/x", CalculationOperation.LIMIT, point="0"))
        assert worker._timeout_ms == module.EXTENDED_TIMEOUT_MS
        worker.cancel()
        wait_for_result(results)
        worker.start(CalculationRequest("2"))
        assert worker._timeout_ms == module.DEFAULT_TIMEOUT_MS
        worker.cancel()
        wait_for_result(results, count=2)
    finally:
        worker.shutdown()


def test_explicit_worker_timeout_overrides_extended_budget(app, monkeypatch):
    from mathforge.application.calculator import CalculationOperation

    inject(monkeypatch, "import sys,time; sys.stdin.buffer.read(); time.sleep(5)")
    worker = CalculationWorker(timeout_ms=10)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(CalculationRequest("sin(x)/x", CalculationOperation.LIMIT, point="0"))
        wait_for_result(results)
        assert results[0].status is Status.TIMEOUT
    finally:
        worker.shutdown()
