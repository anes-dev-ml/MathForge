import json
from time import perf_counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from mathforge.engine.surfaces import sample_surface
from mathforge.ui.surface_canvas import SurfaceCanvas


def main():
    app = QApplication([])

    view = SurfaceCanvas()
    view.resize(1000, 700)
    view.setWindowTitle("MathForge Matplotlib Benchmark")

    mesh = sample_surface("sin(x)*cos(y)", -5, 5, -5, 5)

    view.set_mesh(mesh)

    duration = 15
    completed_draws = 0
    recording = False
    start_time = 0.0

    def on_draw(event):
        nonlocal completed_draws

        if recording:
            completed_draws += 1

    view.mpl_connect("draw_event", on_draw)

    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)

    def tick():
        nonlocal recording

        elapsed = perf_counter() - start_time

        if elapsed >= duration:
            timer.stop()
            recording = False

            print(
                json.dumps(
                    {
                        "duration_seconds": round(elapsed, 2),
                        "completed_draws": completed_draws,
                        "draws_per_second": round(completed_draws / elapsed, 2),
                    },
                    indent=2,
                )
            )

            app.quit()
            return

        view.axes.view_init(elev=27, azim=-55 + elapsed * 30)

        view.draw_idle()

    def start_benchmark():
        nonlocal recording, start_time

        start_time = perf_counter()
        recording = True
        timer.start(16)

    timer.timeout.connect(tick)

    view.show()

    QTimer.singleShot(1500, start_benchmark)

    app.exec()


if __name__ == "__main__":
    main()
