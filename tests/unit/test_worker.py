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


def graph_request(lo=-10, hi=10):
    from mathforge.application.calculator import CalculationOperation

    return CalculationRequest(
        "",
        CalculationOperation.GRAPH,
        graph_functions=("sin(x)", "x^2+y^2=5"),
        graph_lower=lo,
        graph_upper=hi,
    )


def inject_graph(monkeypatch, program):
    monkeypatch.setattr(module, "graph_worker_command", lambda: (sys.executable, ["-c", program]))


def test_graph_reuses_child_for_changed_requests_then_releases_for_calculator(app):
    from mathforge.application.calculator import CalculationOperation, calculate

    worker = CalculationWorker(reuse_graph=True)
    results = []
    worker.finished.connect(results.append)
    requests = [
        graph_request(),
        graph_request(13, 25),
        CalculationRequest("sin(x)", CalculationOperation.GRAPH_DERIVATIVE),
        CalculationRequest("", CalculationOperation.GRAPH_ANALYSIS, graph_functions=("x", "x^2")),
    ]
    try:
        for index, request in enumerate(requests, 1):
            assert worker.start(request)
            assert not worker.start(request)
            wait_for_result(results, index)
            assert results[-1] == calculate(request)
            assert not worker.busy
            if index == 1:
                child = worker._process
                pid = child.processId()
            else:
                assert worker._process is child
                assert worker._process.processId() == pid
        assert worker.start(CalculationRequest("2+3"))
        wait_for_result(results, 5)
        assert results[-1].text == "5"
        assert worker._process is None
    finally:
        worker.shutdown()


def test_graph_worker_recycles_after_bounded_jobs_and_idle(app, monkeypatch):
    monkeypatch.setattr(module, "GRAPH_WORKER_MAX_JOBS", 2)
    worker = CalculationWorker(reuse_graph=True)
    worker._idle.setInterval(100)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(graph_request())
        wait_for_result(results)
        child = worker._process
        assert child is not None and not worker.busy
        worker.start(graph_request(0, 20))
        wait_for_result(results, 2)
        assert worker._process is None
        worker.start(graph_request())
        wait_for_result(results, 3)
        assert worker._process is not child
        QTest.qWait(180)
        assert worker._process is None and not worker.busy
        assert len(results) == 3
    finally:
        worker.shutdown()


@pytest.mark.parametrize(
    ("program", "status"),
    [
        ("import sys; sys.stdin.buffer.readline(); print('2:{}', flush=True)", Status.FAILED),
        (
            "import sys; sys.stdin.buffer.readline(); print('1:{}'.format('{}'), flush=True)",
            Status.FAILED,
        ),
        ("import sys; sys.stdin.buffer.readline(); sys.stdout.write('1:partial')", Status.FAILED),
        (
            f"import sys; sys.stdin.buffer.readline(); print('x'*{MAX_RESPONSE_BYTES + 5})",
            Status.LIMIT,
        ),
        (
            "import sys; sys.stdin.buffer.readline(); "
            f"sys.stderr.write('x'*{MAX_STDERR_BYTES + 1})",
            Status.LIMIT,
        ),
    ],
)
def test_graph_worker_fault_retires_and_recovers(app, monkeypatch, program, status):
    original = module.graph_worker_command
    inject_graph(monkeypatch, program)
    worker = CalculationWorker(reuse_graph=True)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(graph_request())
        wait_for_result(results)
        assert results[0].status is status
        assert worker._process is None and not worker.busy
        monkeypatch.setattr(module, "graph_worker_command", original)
        worker.start(graph_request())
        wait_for_result(results, 2)
        assert results[-1].status is Status.APPROXIMATE
    finally:
        worker.shutdown()


@pytest.mark.parametrize("cancel", [True, False])
def test_graph_worker_second_job_cancel_or_timeout_restarts(app, monkeypatch, cancel):
    from mathforge.application.calculator import calculate
    from mathforge.application.protocol import encode_graph_frame, encode_result

    first = encode_graph_frame(1, encode_result(calculate(graph_request())), MAX_RESPONSE_BYTES)
    original = module.graph_worker_command
    program = (
        "import sys,time; sys.stdin.buffer.readline(); "
        f"sys.stdout.buffer.write({first!r}); sys.stdout.buffer.flush(); "
        "sys.stdin.buffer.readline(); time.sleep(5)"
    )
    inject_graph(monkeypatch, program)
    worker = CalculationWorker(reuse_graph=True, timeout_ms=1500)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(graph_request())
        wait_for_result(results)
        assert results[0].status is Status.APPROXIMATE
        child = worker._process
        worker.start(graph_request(20, 30))
        assert worker._process is child
        if cancel:
            worker.cancel()
            worker.cancel()
        wait_for_result(results, 2)
        assert results[-1].status is (Status.CANCELLED if cancel else Status.TIMEOUT)
        assert worker._process is None
        monkeypatch.setattr(module, "graph_worker_command", original)
        worker.start(graph_request())
        wait_for_result(results, 3)
        assert results[-1].status is Status.APPROXIMATE
        assert worker._process is not child
    finally:
        worker.shutdown()


def test_graph_idle_crash_and_shutdown_do_not_emit_results(app):
    worker = CalculationWorker(reuse_graph=True)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(graph_request())
        wait_for_result(results)
        worker._process.kill()
        QTest.qWait(150)
        assert worker._process is None and not worker.busy
        assert len(results) == 1
        worker.start(graph_request())
        wait_for_result(results, 2)
        assert worker._process is not None
        worker.shutdown()
        QTest.qWait(100)
        assert worker._process is None and not worker.busy
        assert len(results) == 2
        assert not worker.start(graph_request())
    finally:
        worker.shutdown()


def test_graph_memory_budget(app):
    worker = CalculationWorker(reuse_graph=True, memory_bytes=1)
    results = []
    worker.finished.connect(results.append)
    try:
        worker.start(graph_request())
        wait_for_result(results)
        assert results[0].status is Status.LIMIT
        assert worker._process is None
    finally:
        worker.shutdown()


def test_graph_worker_dispatch_commands(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert module.graph_worker_command() == (
        sys.executable,
        ["-I", "-m", "mathforge", "--graph-worker"],
    )
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert module.graph_worker_command() == (module.worker_command()[0], ["--graph-worker"])


def test_child_thread_policy_and_graph_surface_recovery(app, monkeypatch):
    """Inherit ordinary env, override BLAS threads before the child imports anything."""
    import os

    from mathforge.application.calculator import CalculationOperation, calculate

    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "16")
    monkeypatch.setenv("OMP_NUM_THREADS", "12")
    monkeypatch.setenv("MATHFORGE_TEST_INHERIT", "yes")
    program = (
        "import os,sys; "
        "assert os.environ['OPENBLAS_NUM_THREADS'] == '1'; "
        "assert os.environ['OMP_NUM_THREADS'] == '1'; "
        "assert os.environ['MATHFORGE_TEST_INHERIT'] == 'yes'; "
        "from mathforge.application.worker import main; "
        "raise SystemExit(main())"
    )
    inject(monkeypatch, program)
    inject_graph(
        monkeypatch,
        program.replace("raise SystemExit", "sys.argv.append('--graph-worker'); raise SystemExit"),
    )
    worker = CalculationWorker(reuse_graph=True)
    results = []
    worker.finished.connect(results.append)
    requests = (
        graph_request(),
        CalculationRequest("sin(x)*cos(y)", CalculationOperation.SURFACE, surface_size=257),
        CalculationRequest("2+3"),
    )
    try:
        for index, request in enumerate(requests, 1):
            assert worker.start(request)
            wait_for_result(results, index)
            assert results[-1] == calculate(request)
            if index == 1:
                child = worker._process
                assert child is not None
            elif index == 2:
                assert worker._process is child
        memory = worker.memory_diagnostics
        assert 0 < memory["peak_rss_bytes"] <= memory["budget_bytes"]
        assert memory["peak_private_bytes"] <= memory["budget_bytes"]
        assert os.environ["OPENBLAS_NUM_THREADS"] == "16"
        assert os.environ["OMP_NUM_THREADS"] == "12"
    finally:
        worker.shutdown()


def test_windows_private_commit_still_enforces_memory_limit(app, monkeypatch):
    from types import SimpleNamespace

    budget = module.DEFAULT_MEMORY_BYTES
    rss = 70 * 2**20
    private = 400 * 2**20
    monkeypatch.setattr(
        module.psutil,
        "Process",
        lambda pid: SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=rss, private=private)),
    )
    inject(monkeypatch, "import time; time.sleep(3)")
    worker = CalculationWorker()
    results = []
    worker.finished.connect(results.append)
    try:
        assert worker.start(CalculationRequest("1"))
        wait_for_result(results)
        assert results[0].status is Status.LIMIT
        assert "400.0 MiB" in results[0].text
        assert "384.0 MiB" in results[0].text
        assert worker.memory_diagnostics == {
            "peak_rss_bytes": rss,
            "peak_private_bytes": private,
            "budget_bytes": budget,
        }
    finally:
        worker.shutdown()


def test_direct_worker_configures_threads_before_numpy_import(monkeypatch):
    import subprocess

    from mathforge.application.protocol import decode_result, encode_request

    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "16")
    monkeypatch.setenv("OMP_NUM_THREADS", "12")
    program = """
import builtins
import os
import sys
from mathforge.application.worker import main
assert 'numpy' not in sys.modules
original_import = builtins.__import__
def checked_import(name, *args, **kwargs):
    if name == 'numpy' or name.startswith('numpy.'):
        assert os.environ['OPENBLAS_NUM_THREADS'] == '1'
        assert os.environ['OMP_NUM_THREADS'] == '1'
    return original_import(name, *args, **kwargs)
builtins.__import__ = checked_import
raise SystemExit(main())
"""
    process = subprocess.run(
        [sys.executable, "-I", "-c", program],
        input=encode_request(CalculationRequest("2+3")),
        capture_output=True,
        timeout=20,
        check=True,
    )
    assert decode_result(process.stdout).text == "5"
