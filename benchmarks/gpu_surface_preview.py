"""Exercise the actual GPU canvas with the production surface sampler."""

import argparse
import json
from time import perf_counter

from OpenGL.GL import GL_RENDERER, glGetString
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from mathforge.engine.surfaces import sample_surface
from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expression", default="sin(x)*cos(y)")
    parser.add_argument("--wireframe", action="store_true")
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()

    mesh = sample_surface(args.expression, -5, 5, -5, 5)
    app = QApplication([])
    view = GpuSurfaceCanvas()
    view.resize(1000, 700)
    view.setWindowTitle("MathForge — experimental GPU surface")
    view.set_mesh(mesh, wireframe=args.wireframe)

    frames = 0
    start = None
    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)

    def count():
        nonlocal frames
        if start is not None:
            frames += 1

    def tick():
        elapsed = perf_counter() - start
        if elapsed >= 15:
            timer.stop()
            print(
                json.dumps(
                    {
                        "expression": args.expression,
                        "valid_cells": sum(sum(row) for row in mesh.cells),
                        "duration_seconds": round(elapsed, 2),
                        "completed_frames": frames,
                        "fps": round(frames / elapsed, 2),
                    },
                    indent=2,
                ),
                flush=True,
            )
            app.quit()
            return
        view.setCameraPosition(azimuth=-55 + elapsed * 30)

    def begin():
        nonlocal start
        if not view.isValid():
            print("No valid OpenGL context. The production Matplotlib renderer is unchanged.")
            app.exit(2)
            return
        view.makeCurrent()
        try:
            renderer = glGetString(GL_RENDERER)
            print("OpenGL renderer:", renderer, flush=True)
        finally:
            view.doneCurrent()
        if not args.interactive:
            start = perf_counter()
            timer.start(16)

    def failed(reason):
        print(f"GPU preview failed: {reason}", flush=True)
        timer.stop()
        app.exit(2)

    view.rendering_failed.connect(failed, Qt.ConnectionType.QueuedConnection)
    view.frameSwapped.connect(count)
    timer.timeout.connect(tick)
    view.show()
    QTimer.singleShot(1500, begin)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
