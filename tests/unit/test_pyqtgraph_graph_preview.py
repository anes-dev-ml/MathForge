"""Geometry and lifecycle of the experimental renderer without an OpenGL context."""

import numpy as np
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QGraphicsPathItem


def test_preview_preserves_disconnected_runs_points_and_trace(app):
    pg = pytest.importorskip("pyqtgraph")
    from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview

    canvas = PyQtGraphPreview(fast=True)
    try:
        canvas.set_view((-5, 5), (-5, 5))
        canvas.set_curve(
            1,
            (((-3, -3), (-1, -1)), ((1, 1), (3, 3)), ((4, 4),)),
            "#A5A6FF",
            endpoints=((-1, -1, False), (1, 1, True)),
        )
        items = canvas._items[1]
        line = next(item for item in items if isinstance(item, pg.PlotDataItem))
        x, y = line.getData()
        np.testing.assert_array_equal(x, [-3, -1, np.nan, 1, 3, np.nan])
        np.testing.assert_array_equal(y, x)
        assert line.opts["connect"] == "finite"
        assert len([item for item in items if isinstance(item, pg.ScatterPlotItem)]) == 3
        assert canvas.trace_at(1, 2) == (2, 2)
        assert canvas._annotation.isVisible()
        assert canvas.trace_at(1, 0) is None
        assert not canvas._annotation.isVisible()
        canvas.set_curve(1, (((0, 0), (1, 1)),), "#6ED6A0")
        assert all(item.scene() is None for item in items)
        canvas.remove_curve(1)
        assert 1 not in canvas._curves and 1 not in canvas._items
    finally:
        canvas.close()


def test_preview_preserves_polygon_holes_and_shading(app):
    pytest.importorskip("pyqtgraph")
    from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview

    canvas = PyQtGraphPreview()
    try:
        outer = ((-3, -3), (3, -3), (3, 3), (-3, 3), (-3, -3))
        hole = ((-1, -1), (-1, 1), (1, 1), (1, -1), (-1, -1))
        canvas.set_curve(1, (), "#F5BE76", relation="<=", regions=((outer, hole),))
        region = next(item for item in canvas._items[1] if isinstance(item, QGraphicsPathItem))
        assert region.path().contains(QPointF(2, 2))
        assert not region.path().contains(QPointF(0, 0))
        assert not region.path().contains(QPointF(4, 4))
        assert canvas.trace_at(1, 0) is None
        canvas.remove_curve(1)
        assert region.scene() is None
    finally:
        canvas.close()


def test_fast_canvas_real_mouse_interaction_and_bounded_view(app):
    pytest.importorskip("pyqtgraph")
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest

    from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview

    canvas = PyQtGraphPreview(fast=True)
    canvas.resize(600, 400)
    canvas.show()
    app.processEvents()
    try:
        canvas.set_view((-5, 5), (-5, 5), notify=False)
        canvas.set_curve(1, (((-4, -4), (-1, -1)), ((1, 1), (4, 4))), "#A5A6FF")
        pins, changes = [], []
        canvas.point_pinned.connect(lambda *point: pins.append(point))
        canvas.viewport_changed.connect(lambda: changes.append(canvas.get_view()))

        def pixel(x, y):
            return canvas.mapFromScene(canvas._view.mapViewToScene(QPointF(x, y)))

        at = pixel(2, 2)
        QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at)
        assert pins[0][0] == 1
        assert pins[0][1:] == pytest.approx((2, 2), abs=0.05)
        QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pixel(0, 0))
        assert len(pins) == 1 and not canvas._annotation.isVisible()
        canvas.trace_enabled = True
        QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at)
        QTest.mouseMove(canvas.viewport(), pixel(3, -1))
        assert canvas._annotation.isVisible()
        assert canvas._annotation.pos().x() == pytest.approx(3, abs=0.05)
        QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pixel(3, -1))
        assert canvas._trace_key is None
        canvas.trace_enabled = False
        center = pixel(0, 0)
        QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(canvas.viewport(), center + QPoint(70, 25))
        QTest.mouseRelease(
            canvas.viewport(), Qt.MouseButton.LeftButton, pos=center + QPoint(70, 25)
        )
        assert changes and canvas.get_view()[0][0] < -5
        canvas.reset()
        assert canvas.get_view() == ((-10, 10), (-10, 10))
        canvas.zoom(0.8)
        assert canvas.get_view() == ((-8, 8), (-8, 8))
        canvas.fit_y()
        assert canvas.get_view()[1][1] < 8
        canvas.square_units()
        xl, yl = canvas.get_view()
        rect = canvas._view.sceneBoundingRect()
        assert (yl[1] - yl[0]) / (xl[1] - xl[0]) == pytest.approx(rect.height() / rect.width())
        canvas.set_view((1, 1), (-2, 2))
        assert canvas.get_view() == (xl, yl)
    finally:
        canvas.close()


def test_fast_workspace_calculus_analysis_and_recolor(app):
    pg = pytest.importorskip("pyqtgraph")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    graph.resize(1000, 700)
    graph.show()
    graph.set_active(True)
    graph.live.setChecked(False)
    graph.timer.stop()
    # Use the same calculation service; finish synchronously to isolate renderer integration.
    graph.requested.connect(lambda request: graph.finish(calculate(request)))
    try:
        graph.inputs[0].setText("x^2")
        second = graph.add_row("x")
        graph.plot()
        assert graph._result is not None
        canvas = graph.canvas
        assert set(canvas._curves) == {graph.rows[0].key, second.key}
        graph.analyze_button.click()
        assert canvas._landmarks
        graph.calculus_toggle.click()
        panel = graph.calculus_panel
        panel.mode.setCurrentText("Tangent")
        panel.point.setText("2")
        panel.run.click()
        assert "slope = 4" in panel.output.text()
        line = next(item for item in canvas._items[-1] if isinstance(item, pg.PlotDataItem))
        assert line.opts["pen"].style() == Qt.PenStyle.DashLine
        canvas.set_view((-3, 3), (-5, 5))
        assert graph.analyze_button.isChecked() and canvas._landmarks
        assert line.scene() is not None
        panel.mode.setCurrentText("Integral")
        panel.lower.setText("0")
        panel.upper.setText("2")
        panel.run.click()
        assert panel.output.text() == "Signed integral: 8/3"
        assert any(isinstance(item, QGraphicsPathItem) for item in canvas._items[-1])
        second.color.setCurrentIndex((second.color.currentIndex() + 1) % second.color.count())
        assert canvas._curves[second.key][2] == second.color.currentData()
        graph.remove_row(second.key)
        assert second.key not in canvas._curves
        QTest.qWait(300)
    finally:
        graph.set_active(False)
        graph.close()


def test_graph_renderer_opt_in_and_missing_dependency_fallback(app, monkeypatch):
    import sys

    from mathforge.ui.graph_canvas import GraphCanvas
    from mathforge.ui.graph_workspace import GraphWorkspace

    default = GraphWorkspace()
    try:
        assert isinstance(default.canvas, GraphCanvas)
        assert not default.renderer_status.text()
    finally:
        default.close()
    monkeypatch.setitem(sys.modules, "mathforge.ui.pyqtgraph_graph_preview", None)
    fallback = GraphWorkspace(prefer_fast=True)
    try:
        assert isinstance(fallback.canvas, GraphCanvas)
        assert "unavailable" in fallback.renderer_status.text()
    finally:
        fallback.close()


def test_fast_main_window_real_worker(app):
    pytest.importorskip("pyqtgraph")
    from PySide6.QtTest import QTest

    from mathforge.ui.main_window import MainWindow
    from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview

    window = MainWindow(prefer_fast_graph=True)
    window.show()
    app.processEvents()
    try:
        window.graph_nav.click()
        graph = window.graph_workspace
        assert isinstance(graph.canvas, PyQtGraphPreview)
        graph.live.setChecked(False)
        graph.inputs[0].setText("1/x")
        graph.plot()
        for _ in range(500):
            if not graph._busy:
                break
            QTest.qWait(20)
        assert graph._result is not None
        key = graph.rows[0].key
        assert len(graph.canvas._curves[key][0]) >= 2
        assert graph.canvas.trace_at(key, 0) is None
        graph.canvas.set_view((-2, 2), (-4, 4))
        assert graph.lower.value() == -2
        assert graph.y_upper.value() == 4
    finally:
        window.close()
        app.processEvents()
