"""Reproducible source-mode graph sampling and renderer benchmark.

Run with QT_QPA_PLATFORM=offscreen on Linux or on a desktop session on Windows.
PyQtGraph comparison is optional (install the GPU extra to include it).
No benchmark timing assertions enter unit tests.
"""

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import statistics
import subprocess
import sys
from dataclasses import asdict, replace
from time import perf_counter

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtWidgets import QApplication

from mathforge.application.calculator import CalculationOperation, CalculationRequest, calculate
from mathforge.application.protocol import decode_result, encode_request, encode_result
from mathforge.engine.graphing import sample_graph

WIDTH, HEIGHT = 960, 600


def timings(action, frames):
    for i in range(2):
        action(i)
    times = []
    for i in range(frames):
        start = perf_counter()
        action(i)
        times.append((perf_counter() - start) * 1000)
    ordered = sorted(times)
    return {
        "p50_ms": round(statistics.median(times), 2),
        "p95_ms": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 2),
    }


def mpl_benchmark(xs, ys, frames, *, rebuild):
    figure = Figure(figsize=(WIDTH / 100, HEIGHT / 100), dpi=100)
    canvas = FigureCanvasQTAgg(figure)
    canvas.resize(WIDTH, HEIGHT)
    axes = figure.add_subplot()

    def setup():
        for curve in ys:
            axes.plot(xs, curve)
        axes.set_ylim(-2, 2)
        axes.grid(True)

    setup()

    def frame(index):
        if rebuild:
            axes.clear()
            setup()
        start = (index % 10) * 0.1
        axes.set_xlim(start, start + 10)
        canvas.draw()
        canvas.grab()

    result = timings(frame, frames)
    canvas.close()
    return result


def pyqtgraph_benchmark(pg, xs, ys, frames):
    widget = pg.PlotWidget()
    widget.resize(WIDTH, HEIGHT)
    widget.showGrid(x=True, y=True)
    for index, curve in enumerate(ys):
        widget.plot(xs, curve, pen=pg.intColor(index))
    widget.setYRange(-2, 2, padding=0)

    def frame(index):
        start = (index % 10) * 0.1
        widget.setXRange(start, start + 10, padding=0)
        widget.grab()

    result = timings(frame, frames)
    widget.close()
    return result


def production_canvas_benchmark(frames, *, factory=None, overlays=False):
    """Measure actual GraphCanvas pan, trace and viewport-independent draws."""
    from mathforge.ui.graph_canvas import GraphCanvas

    canvas = (factory or GraphCanvas)()
    canvas.resize(WIDTH, HEIGHT)
    xs = np.linspace(-12, 12, 2000)
    for index, color in enumerate(("#A5A6FF", "#6ED6A0", "#75C9F0", "#F5BE76")):
        points = tuple(zip(xs, np.sin((index + 1) * xs), strict=True))
        canvas.set_curve(index, (points,), color)
    if overlays:
        # Same sampled relation, discontinuous function and piecewise endpoints.
        for key, series in enumerate(
            sample_graph(("x^2+y^2<=4", "1/x", "piece(x^2,x<0;x-1,x>=0)"), -5, 5, -2, 2), 10
        ):
            canvas.set_curve(
                key,
                series.segments,
                "#F19DBE",
                relation=series.relation,
                regions=series.regions,
                endpoints=series.endpoints,
            )
    canvas.set_view((-5, 5), (-2, 2), notify=False)
    canvas.show()
    QApplication.processEvents()

    def pan(index):
        shift = (index % 10) * 0.1
        canvas.set_view((-5 + shift, 5 + shift), (-2, 2), notify=False)
        canvas.grab()

    def trace(index):
        canvas.trace_at(0, -3 + (index % 10) * 0.6)
        canvas.grab()

    try:
        return {
            "environment": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "qt": importlib.metadata.version("PySide6"),
                "matplotlib": importlib.metadata.version("matplotlib"),
                "numpy": np.__version__,
                "qt_platform": QApplication.platformName(),
                "canvas_logical_pixels": [canvas.width(), canvas.height()],
                "device_pixel_ratio": canvas.devicePixelRatioF(),
                "frames": frames,
            },
            "curves": 4,
            "points_per_curve": len(xs),
            "overlays": overlays,
            "pan": timings(pan, frames),
            "trace": timings(trace, frames),
        }
    finally:
        canvas.close()


def engine_sampling_benchmark(frames):
    """Repeated real-function sampling without Qt rendering or process startup."""
    expressions = ("sin(x)", "cos(x)", "tan(x)", "exp(x)", "(x^2-1)/(x-1)")
    result = sample_graph(expressions, -10, 10)
    payload = json.dumps([asdict(series) for series in result], sort_keys=True)
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sympy": importlib.metadata.version("sympy"),
        "expressions": expressions,
        "range": [-10, 10],
        "frames": frames,
        "points": [sum(map(len, series.segments)) for series in result],
        "geometry_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "sampling": timings(lambda _: sample_graph(expressions, -10, 10), frames),
    }


def navigation_buffer_benchmark(frames):
    """Compare sampling cost for exact and padded views, excluding worker startup."""
    from mathforge.engine.graphing import MAX_X, MAX_Y
    from mathforge.ui.graph_geometry import covers_view, padded_bounds

    view = (-10, 10)
    padded = padded_bounds(view, MAX_X)
    workloads = []
    for expressions, relation in (
        (("sin(x)", "cos(x)", "1/x", "x^2"), False),
        (("sin(x)", "1/x", "x^2+y^2<=4"), True),
    ):
        row = {"expressions": expressions}
        for name, x, y in (
            ("visible", view, view),
            ("buffered", padded, padded_bounds(view, MAX_Y) if relation else view),
        ):
            series = sample_graph(expressions, *x, *y)
            row[name] = {
                "x_range": x,
                "y_range": y,
                "sample_points": sum(len(run) for curve in series for run in curve.segments),
                "region_vertices": sum(
                    len(ring) for curve in series for polygon in curve.regions for ring in polygon
                ),
                "underresolved": [curve.underresolved for curve in series],
                "errors": [curve.error for curve in series],
                "sampling": timings(
                    lambda _, expressions=expressions, x=x, y=y: sample_graph(expressions, *x, *y),
                    frames,
                ),
            }
        workloads.append(row)
    # Deterministic coverage model: assumes each requested refill completes immediately.
    # This counts potential reuse, not wall-clock behavior or actual FPS.
    coverage = padded
    refills = 0
    for step in range(1, 101):
        xl = (-10 + step * 0.25, 10 + step * 0.25)
        if not covers_view(coverage, xl, MAX_X, headroom=True):
            coverage = padded_bounds(xl, MAX_X)
            refills += 1
    return {
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "frames": frames,
        },
        "workloads": workloads,
        "idealized_pan_coverage": {
            "pan_steps": 100,
            "refills_after_initial_plot": refills,
            "covered_steps": 100 - refills,
            "assumption": "Immediate refill completion; excludes worker and renderer latency.",
        },
    }


def reusable_worker_benchmark(request, expected, frames, *, moving=False):
    """Use the desktop's actual asynchronous supervisor and sequence protocol."""
    from PySide6.QtCore import QCoreApplication, QEventLoop

    from mathforge.ui.calculation_worker import CalculationWorker

    app = QCoreApplication.instance() or QCoreApplication([])
    worker = CalculationWorker(reuse_graph=True)
    loop = QEventLoop()
    results = []
    pids = []
    # Precompute reference results outside the timed worker path, including
    # a sequence of distinct windows for realistic resampling comparisons.
    jobs = [(request, expected)]
    if moving:
        for index in range(1, frames + 3):
            shift = index * 0.75
            changed = replace(
                request,
                graph_lower=request.graph_lower + shift,
                graph_upper=request.graph_upper + shift,
            )
            jobs.append((changed, calculate(changed)))
    index = 0

    def completed(result):
        results.append(result)
        pids.append(worker._process.processId() if worker._process else None)
        loop.quit()

    worker.finished.connect(completed)

    def round_trip(_):
        nonlocal index
        current, reference = jobs[index] if moving else jobs[0]
        index += 1
        results.clear()
        if not worker.start(current):
            raise RuntimeError("Worker rejected benchmark request.")
        if not results:
            loop.exec()
        if results != [reference]:
            raise RuntimeError("Reusable worker response differed from local calculation.")

    try:
        start = perf_counter()
        round_trip(0)
        first_ms = (perf_counter() - start) * 1000
        warm = timings(round_trip, frames)
        return {
            "first_request_ms": round(first_ms, 2),
            "subsequent_requests": warm,
            "distinct_retained_worker_pids": len(set(pids) - {None}),
            "retired_at_completion": pids.count(None),
        }
    finally:
        worker.shutdown()
        app.processEvents()


def navigation_latency_benchmark(frames):
    """Measure fresh-worker round trips and real reusable Qt worker requests."""
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication([])
    expressions = ("sin(x)", "x^2+y^2=5", "x^2", "x-y=2")
    workloads = (
        ("plot", CalculationRequest("", CalculationOperation.GRAPH, graph_functions=expressions)),
        ("derivative", CalculationRequest("sin(x)", CalculationOperation.GRAPH_DERIVATIVE)),
        (
            "analyze",
            CalculationRequest(
                "", CalculationOperation.GRAPH_ANALYSIS, graph_functions=expressions
            ),
        ),
    )
    rows = []
    for name, request in workloads:
        expected = calculate(request)
        payload = encode_request(request)

        def cold_worker(_, payload=payload, expected=expected):
            process = subprocess.run(
                [sys.executable, "-I", "-m", "mathforge", "--worker"],
                input=payload,
                capture_output=True,
                timeout=30,
                check=True,
            )
            if decode_result(process.stdout) != expected:
                raise RuntimeError("Fresh worker response differed from local calculation.")

        rows.append(
            {
                "operation": name,
                "status": expected.status.value,
                "in_process": timings(lambda _, request=request: calculate(request), frames),
                "fresh_worker_round_trip": timings(cold_worker, frames),
                "reusable_qt_worker": reusable_worker_benchmark(request, expected, frames),
            }
        )
    moving_request = workloads[0][1]
    moving_plot = reusable_worker_benchmark(
        moving_request, calculate(moving_request), frames, moving=True
    )
    app.processEvents()
    return {
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "frames": frames,
        },
        "expressions": expressions,
        "workloads": rows,
        "moving_plot_reusable_qt_worker": {
            "world_units_per_request": 0.75,
            **moving_plot,
        },
        "scope": (
            "Fresh subprocess includes startup, calculation and IPC; reusable Qt worker "
            "also includes Qt event dispatch. Neither includes rendering. "
            "Subsequent requests include any mandatory worker recycling."
        ),
    }


def sample_benchmark(expressions, lower, upper):
    request = CalculationRequest(
        "",
        CalculationOperation.GRAPH,
        graph_functions=expressions,
        graph_lower=lower,
        graph_upper=upper,
    )
    start = perf_counter()
    result = calculate(request)
    elapsed = (perf_counter() - start) * 1000
    payload = encode_result(result)
    cold = perf_counter()
    process = subprocess.run(
        [sys.executable, "-I", "-m", "mathforge", "--worker"],
        input=encode_request(request),
        capture_output=True,
        timeout=30,
        check=True,
    )
    worker_ms = (perf_counter() - cold) * 1000
    worker_result = decode_result(process.stdout)
    if worker_result != result:
        raise RuntimeError("Source worker response differed from local calculation.")
    return {
        "expressions": expressions,
        "range": [lower, upper],
        "sample_ms": round(elapsed, 2),
        "cold_worker_ms": round(worker_ms, 2),
        "ipc_bytes": len(payload),
        "points": [sum(map(len, series.segments)) for series in result.graph_series],
        "underresolved": [series.underresolved for series in result.graph_series],
        "status": result.status.value,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=12)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--production-only", action="store_true")
    modes.add_argument("--sampling-only", action="store_true")
    modes.add_argument("--navigation-buffer", action="store_true")
    modes.add_argument("--navigation-latency", action="store_true")
    modes.add_argument("--compare-renderers", action="store_true")
    modes.add_argument("--candidate-preview", action="store_true")
    args = parser.parse_args()
    if args.frames < 3:
        parser.error("At least three measured frames are required.")
    if args.sampling_only:
        print(json.dumps(engine_sampling_benchmark(args.frames), indent=2))
        return
    if args.navigation_buffer:
        print(json.dumps(navigation_buffer_benchmark(args.frames), indent=2))
        return
    if args.navigation_latency:
        print(json.dumps(navigation_latency_benchmark(args.frames), indent=2))
        return
    app = QApplication.instance() or QApplication([])
    if args.production_only:
        print(json.dumps(production_canvas_benchmark(args.frames), indent=2))
        return
    if args.compare_renderers or args.candidate_preview:
        try:
            from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview
        except ImportError:
            parser.error('Install the optional GPU extra: python -m pip install -e ".[gpu]"')
        if args.candidate_preview:
            view = PyQtGraphPreview(fast=True)
            view.resize(WIDTH, HEIGHT)
            view.setWindowTitle("MathForge — experimental 2D renderer (fast raster)")
            for key, series in enumerate(
                sample_graph(
                    ("sin(x)", "cos(x)", "1/x", "x^2+y^2<=4", "piece(x^2,x<0;x-1,x>=0)"),
                    -10,
                    10,
                    -10,
                    10,
                )
            ):
                view.set_curve(
                    key,
                    series.segments,
                    ("#A5A6FF", "#6ED6A0", "#75C9F0", "#F5BE76", "#F19DBE")[key],
                    relation=series.relation,
                    regions=series.regions,
                    endpoints=series.endpoints,
                )
            view.set_view((-5, 5), (-5, 5))
            view.show()
            app.exec()
            return
        print(
            json.dumps(
                {
                    "pyqtgraph": importlib.metadata.version("pyqtgraph"),
                    "candidate_backend": "Qt raster (no OpenGL)",
                    "workloads": [
                        {
                            "matplotlib_production": production_canvas_benchmark(
                                args.frames, overlays=overlays
                            ),
                            "pyqtgraph_candidate": production_canvas_benchmark(
                                args.frames, factory=PyQtGraphPreview, overlays=overlays
                            ),
                            "pyqtgraph_fast": production_canvas_benchmark(
                                args.frames,
                                factory=lambda: PyQtGraphPreview(fast=True),
                                overlays=overlays,
                            ),
                        }
                        for overlays in (False, True)
                    ],
                },
                indent=2,
            )
        )
        return
    try:
        import pyqtgraph as pg
    except ImportError:
        pg = None
    rows = []
    for count in (1, 4, 10):
        for size in (2000, 10000):
            xs = np.linspace(0, 12, size)
            ys = [np.sin((i + 1) * xs) for i in range(count)]
            row = {
                "curves": count,
                "points_per_curve": size,
                "matplotlib_rebuild": mpl_benchmark(xs, ys, args.frames, rebuild=True),
                "matplotlib_retained": mpl_benchmark(xs, ys, args.frames, rebuild=False),
            }
            if pg is not None:
                row["pyqtgraph"] = pyqtgraph_benchmark(pg, xs, ys, args.frames)
            rows.append(row)
    report = {
        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "qt": importlib.metadata.version("PySide6"),
            "matplotlib": importlib.metadata.version("matplotlib"),
            "numpy": np.__version__,
            "pyqtgraph": pg.__version__ if pg else "not installed",
            "qt_platform": app.platformName(),
            "canvas_logical_pixels": [WIDTH, HEIGHT],
            "frames": args.frames,
        },
        "render": rows,
        "production_canvas": production_canvas_benchmark(args.frames),
        "sample": [
            sample_benchmark(("sin(x)",), -10, 10),
            sample_benchmark(("sin(x)", "cos(x)", "tan(x)", "exp(x)"), -10, 10),
            sample_benchmark(("sin(192*pi*x)",), -1, 1),
            sample_benchmark(("sin(1/x)",), -3, 3),
        ],
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
