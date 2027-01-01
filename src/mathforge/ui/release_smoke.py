"""Explicit deployment smoke mode: never uses the real user database."""

import json
import time
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QGraphicsPathItem

from mathforge.storage.local_store import V2Store
from mathforge.ui.main_window import MainWindow


def _wait(app: QApplication, predicate, seconds: float = 25) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.02)
    raise RuntimeError("Timed out waiting for the calculation workspace.")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run_smoke(app: QApplication, report: Path, *, prefer_fast_graph: bool = True) -> int:
    """Exercise the actual GUI, Qt rendering, worker pipes and local storage."""
    window = None
    checks = []
    error = None
    failure_traceback = None
    worker_memory = None
    try:
        # Offscreen Qt cannot validate an actual GL context. Require the GPU
        # backend to import (including in a frozen bundle), then test 3D
        # mathematical correctness with the compatibility canvas.
        from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

        _require(issubclass(GpuSurfaceCanvas, QOpenGLWidget), "GPU renderer unavailable.")
        checks.append("GPU renderer dependencies")
        window = MainWindow(
            V2Store(":memory:"), prefer_gpu=False, prefer_fast_graph=prefer_fast_graph
        )
        window.show()
        app.processEvents()
        _require(not app.windowIcon().pixmap(32, 32).isNull(), "Application icon missing.")
        _require(bool(app.applicationVersion()), "Application version missing.")
        _require(
            app.applicationName() == "MathForge" and app.applicationDisplayName() == "MathForge",
            "Application identity incorrect.",
        )
        checks.append("startup and icon")
        window.expression_input.setText("1/3+1/6")
        window.calculate_button.click()
        _require(window.result_output.toPlainText() == "1/2", "Fraction result incorrect.")
        _require(window.result_stack.currentWidget() is window.math_view, "Math rendering failed.")
        checks.append("exact fraction and MathText")
        window.expression_input.setText("2sin(π/6)")
        window.calculate_button.click()
        _wait(app, lambda: window.copy_button.isEnabled())
        _require(window._result.text == "1", "Scientific worker result incorrect.")
        checks.append("scientific worker and implicit multiplication")

        mode = window.calculator_mode_choice
        mode.setCurrentIndex(mode.findData("complex"))
        window.expression_input.setText("3+4i")
        window.calculate_button.click()
        _wait(app, lambda: window.copy_button.isEnabled())
        _require(
            window._result.text == "3 + 4*I" and "Magnitude: 5" in window.result_note.text(),
            "Complex calculator result incorrect.",
        )
        checks.append("complex calculator and polar representation")
        mode.setCurrentIndex(mode.findData("programmer"))
        window.word_size_choice.setCurrentIndex(window.word_size_choice.findData(8))
        window.expression_input.setText("0xFF")
        window.calculate_button.click()
        _wait(app, lambda: window.copy_button.isEnabled())
        _require(
            window._result.text == "-1" and "HEX: 0xFF" in window.result_note.text(),
            "Programmer calculator result or base representation incorrect.",
        )
        checks.append("programmer calculator and word size")
        mode.setCurrentIndex(mode.findData("scientific"))

        window.calculus_nav.click()
        window.operation_choice.setCurrentText("Limit (L’Hôpital)")
        window.expression_input.setText("(sin(x)-x)/x^3")
        window.calculus_fields.point.setText("0")
        window.calculate_button.click()
        _wait(app, lambda: window.calculate_button.isEnabled())
        _require(
            window.result_output.toPlainText() == "-1/6",
            f"Limit worker result incorrect: {window.result_output.toPlainText()!r}",
        )
        checks.append("symbolic worker and repeated L’Hôpital")

        window.graph_nav.click()
        graph = window.graph_workspace
        # A silent fallback is fine for normal startup, never for a packaging gate.
        _require(
            graph._buffer_navigation == prefer_fast_graph, "Requested 2D renderer unavailable."
        )
        fast = prefer_fast_graph

        def has_curve(key):
            return bool(graph.canvas._items.get(key) if fast else graph.canvas._artists.get(key))

        def has_region(key):
            if fast:
                return any(
                    isinstance(item, QGraphicsPathItem) for item in graph.canvas._items.get(key, ())
                )
            return bool(graph.canvas._region_artists.get(key))

        def dashed(key):
            if fast:
                from pyqtgraph import PlotDataItem

                return any(
                    isinstance(item, PlotDataItem)
                    and item.opts["pen"].style() == Qt.PenStyle.DashLine
                    for item in graph.canvas._items.get(key, ())
                )
            return graph.canvas._artists[key][0].get_linestyle() == "--"

        def endpoint_count(key):
            if fast:
                from pyqtgraph import ScatterPlotItem

                return sum(
                    isinstance(item, ScatterPlotItem) for item in graph.canvas._items.get(key, ())
                )
            return len(graph.canvas._endpoint_artists[key])

        graph.inputs[0].setText("1/x")
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        _require(len(graph._result.graph_series[0].segments) == 2, "Graph discontinuity lost.")
        checks.append("graph worker and " + ("Qt raster" if fast else "QtAgg"))
        graph.live.setChecked(False)
        graph.inputs[0].setText("sin(192*pi*x)")
        graph.lower.setValue(-1)
        graph.upper.setValue(1)
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        curve = graph._result.graph_series[0]
        _require(not curve.underresolved, "Aliasing regression could not be resolved.")
        _require(
            max(y for segment in curve.segments for _, y in segment) > 0.99,
            "Oscillating curve lost its amplitude.",
        )
        checks.append("frequency-aware graph worker")
        graph.inputs[0].setText("x^2-1")
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        graph.analyze_button.click()
        _wait(app, lambda: not graph._busy)
        _require(graph.landmark_list.count() == 4, "Symbolic landmark analysis failed.")
        _require(
            any(
                point.kind == "minimum" and point.exact_y == "-1"
                for point, _ in graph.canvas._landmarks
            ),
            "Exact minimum missing.",
        )
        checks.append("symbolic graph analysis worker")
        graph.canvas.reset()
        graph.inputs[0].setText("x^2+y^2>=25")
        graph.add_row("y>2x+1")
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        circle, half_plane = graph._result.graph_series
        _require(
            circle.relation == ">=" and len(circle.regions[0]) == 2,
            "Implicit exterior region or its hole missing.",
        )
        _require(
            half_plane.relation == ">" and half_plane.regions, "Strict inequality region missing."
        )
        _require(
            dashed(graph.rows[1].key),
            "Strict inequality boundary must be dashed.",
        )
        checks.append("implicit relation and inequality worker")
        graph.inputs[0].setText("x^2")
        graph.rows[1].visible_curve.setChecked(False)
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        graph.calculus_toggle.setChecked(True)
        panel = graph.calculus_panel
        panel.run.click()
        _wait(app, lambda: not graph._busy)
        _require("2*x" in panel.output.text(), "Visual derivative incorrect.")
        panel.mode.setCurrentText("Tangent")
        panel.point.setText("2")
        panel.run.click()
        _wait(app, lambda: not graph._busy)
        _require("slope = 4" in panel.output.text(), "Visual tangent incorrect.")
        panel.mode.setCurrentText("Integral")
        panel.lower.setText("0")
        panel.upper.setText("2")
        panel.run.click()
        _wait(app, lambda: not graph._busy)
        _require(
            "8/3" in panel.output.text() and has_region(-1),
            "Visual integral result or region missing.",
        )
        graph.inputs[0].setText("x")
        graph.inputs[1].setText("x^2")
        graph.rows[1].visible_curve.setChecked(True)
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        panel.mode.setCurrentText("Area")
        panel.source.setCurrentIndex(0)
        panel.second.setCurrentIndex(1)
        panel.lower.setText("0")
        panel.upper.setText("1")
        panel.run.click()
        _wait(app, lambda: not graph._busy)
        _require(
            panel.output.text() == "Area between curves: 1/6" and has_region(-1),
            "Area between curves result or region missing.",
        )
        checks.append("visual calculus worker and overlays")
        graph.inputs[0].setText("param(cos(t),sin(t),0,2*pi)")
        graph.rows[1].visible_curve.setChecked(False)
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        curve = graph._result.graph_series[0]
        _require(
            curve.relation == "parametric"
            and curve.segments
            and abs(curve.segments[0][0][0] - 1) < 1e-9
            and abs(curve.segments[0][-1][1]) < 1e-9,
            "Parametric worker or closed curve failed.",
        )
        checks.append("parametric curve worker and canvas")
        graph.inputs[0].setText("polar(-2,0,pi)")
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        curve = graph._result.graph_series[0]
        _require(
            curve.relation == "polar"
            and curve.segments[0][0] == (-2, 0)
            and abs(curve.segments[0][-1][0] - 2) < 1e-9
            and has_curve(graph.rows[0].key),
            "Polar worker or negative-radius canvas failed.",
        )
        checks.append("polar curve worker and canvas")
        graph.inputs[0].setText("piece(x^2,x<0;x+1,x>=0)")
        graph.plot_button.click()
        _wait(app, lambda: graph._result is not None)
        curve = graph._result.graph_series[0]
        _require(
            curve.relation == "piecewise"
            and curve.endpoints == ((0, 0, False), (0, 1, True))
            and endpoint_count(graph.rows[0].key) == 2,
            "Piecewise branch or endpoint rendering failed.",
        )
        checks.append("piecewise graph worker and endpoints")
        from mathforge.ui.parameter_animation import AnimationSettings

        graph.calculus_toggle.setChecked(False)
        graph.inputs[0].setText("a*x")
        graph._apply_animation_settings("a", AnimationSettings(0, 10, 10, 50, "Once"))
        graph.parameters["a"].setValue(0)
        history_count = len(window._store.entries("history"))
        graph.animation_play.click()
        _wait(app, lambda: not graph._playing and not graph._busy)
        _require(
            graph.parameters["a"].value() == 10
            and graph._result is not None
            and has_curve(graph.rows[0].key)
            and len(window._store.entries("history")) == history_count,
            "Parameter animation or history isolation failed.",
        )
        checks.append("parameter animation worker and history isolation")
        window.surface_nav.click()
        surface = window.surface_workspace
        surface.expression.setText("sqrt(9-x^2-y^2)")
        before = len(window._store.entries("history"))
        surface.plot_button.click()
        _wait(app, lambda: not surface._busy)
        _require(
            surface.canvas.mesh is not None
            and surface.canvas.artist is not None
            and 0 < sum(map(sum, surface.canvas.mesh.cells)) < 4096
            and len(window._store.entries("history")) == before,
            "3D surface worker, domain mask or history isolation failed.",
        )
        surface.style.setCurrentText("Wireframe")
        app.processEvents()
        checks.append("3D surface worker and wireframe canvas")
        _require(len(window._store.entries("history")) >= 2, "Local history not retained.")
        checks.append("local SQLite history")
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        failure_traceback = traceback.format_exc()
    finally:
        if window is not None:
            worker_memory = window._worker.memory_diagnostics
            window.close()
    report.write_text(
        json.dumps(
            {
                "ok": error is None,
                "version": app.applicationVersion(),
                "checks": checks,
                "error": error,
                "traceback": failure_traceback,
                "worker_memory": worker_memory,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return int(error is not None)
