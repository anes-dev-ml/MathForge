"""Reproducible source-mode graph sampling and renderer benchmark.

Run with QT_QPA_PLATFORM=offscreen on Linux or on a desktop session on Windows.
PyQtGraph is optional and must be installed separately in a benchmark environment;
it is not a MathForge dependency. No GUI or timing assertions enter unit tests.
"""

import argparse
import importlib.metadata
import json
import math
import os
import platform
import statistics
import subprocess
import sys
from time import perf_counter

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtWidgets import QApplication

from mathforge.application.calculator import CalculationOperation, CalculationRequest, calculate
from mathforge.application.protocol import decode_result, encode_request, encode_result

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
    args = parser.parse_args()
    if args.frames < 3:
        parser.error("At least three measured frames are required.")
    app = QApplication.instance() or QApplication([])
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
