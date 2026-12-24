import argparse
import json
from time import perf_counter

import numpy as np
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication

import pyqtgraph.opengl as gl
from OpenGL.GL import glGetString, GL_RENDERER, GL_VENDOR

DURATION = 15
FRAME_INTERVAL_MS = 16

class BenchmarkView(gl.GLViewWidget):

    def __init__(self):
        super().__init__()

        self.recording = False
        self.render_times = []
        self.completed_frames = 0

        self.frameSwapped.connect(self.on_frame_swapped)

    def initializeGL(self):
        super().initializeGL()

        print("GPU vendor:", glGetString(GL_VENDOR))
        print("GPU renderer:", glGetString(GL_RENDERER))

    def paintGL(self, *args, **kwargs):
        start = perf_counter()

        super().paintGL(*args, **kwargs)

        if self.recording:
            elapsed = (perf_counter() - start) * 1000
            self.render_times.append(elapsed)

    def on_frame_swapped(self):
        if self.recording:
            self.completed_frames += 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=65)
    args = parser.parse_args()

    app = QApplication([])

    view = BenchmarkView()
    view.resize(1000, 700)
    view.setWindowTitle(f"MathForge GPU Test — {args.size}")

    view.setCameraPosition(
        distance=18,
        elevation=27,
        azimuth=-55
    )

    x = np.linspace(-5, 5, args.size)
    y = np.linspace(-5, 5, args.size)

    X, Y = np.meshgrid(x, y, indexing="ij")
    Z = np.sin(X) * np.cos(Y)

    surface = gl.GLSurfacePlotItem(
        x=x,
        y=y,
        z=Z,
        color=(0.55, 0.45, 0.95, 1.0),
        shader=None,
        smooth=False,
        computeNormals=False,
        showGrid=True
    )

    view.addItem(surface)

    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)

    start_time = 0.0

    def tick():
        elapsed = perf_counter() - start_time

        if elapsed >= DURATION:
            timer.stop()
            view.recording = False

            times = view.render_times

            result = {
                "resolution": args.size,
                "vertices": args.size ** 2,
                "quadrilateral_cells": (args.size - 1) ** 2,
                "duration_seconds": round(elapsed, 2),
                "completed_frames": view.completed_frames,
                "fps": round(view.completed_frames / elapsed, 2),
                "average_paint_ms": (
                    round(float(np.mean(times)), 2)
                    if times else None
                ),
                "p95_paint_ms": (
                    round(float(np.percentile(times, 95)), 2)
                    if times else None
                )
            }

            print(json.dumps(result, indent=2))
            app.quit()
            return

        view.setCameraPosition(
            azimuth=-55 + elapsed * 30
        )

    def start_benchmark():
        nonlocal start_time

        start_time = perf_counter()
        view.recording = True
        timer.start(FRAME_INTERVAL_MS)

    timer.timeout.connect(tick)

    view.show()

    QTimer.singleShot(1500, start_benchmark)

    app.exec()


if __name__ == "__main__":
    main()