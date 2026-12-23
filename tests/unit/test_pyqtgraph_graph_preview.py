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


def test_graph_renderer_explicit_legacy_and_missing_dependency_fallback(app, monkeypatch):
    import sys

    from mathforge.ui.graph_canvas import GraphCanvas
    from mathforge.ui.graph_workspace import GraphWorkspace

    default = GraphWorkspace()
    try:
        assert isinstance(default.canvas, GraphCanvas)
        assert default.renderer_status.text() == "2D compatibility rendering"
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


def test_fast_live_buffer_reuses_samples_and_refills_without_debounce_starvation(app):
    pytest.importorskip("pyqtgraph")
    from PySide6.QtTest import QTest

    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.inputs[0].setText("1/x")
        relation = graph.add_row("x^2+y^2<=4")
        requests = []
        cancellations = []
        graph.requested.connect(requests.append)
        graph.superseded.connect(lambda: cancellations.append(True))
        graph.plot()
        first = requests[-1]
        assert (first.graph_lower, first.graph_upper) == (-15, 15)
        assert (first.graph_y_lower, first.graph_y_upper) == (-15, 15)
        assert graph.job_history_request.graph_lower == -10
        assert graph.finish(calculate(first))
        key = graph.rows[0].key
        paths = graph.canvas._items[key]
        region = graph.canvas._items[relation.key]
        assert graph.canvas.trace_at(key, 12) is not None
        assert graph.canvas.trace_at(key, 0) is None
        graph.canvas.set_view((-8, 12), (-9, 11))
        assert graph._result is not None
        assert graph.canvas._items[key] is paths
        assert graph.canvas._items[relation.key] is region
        assert not graph.timer.isActive()
        assert len(requests) == 1
        for shift in (4.5, 5, 5.5, 6, 6.5, 7):
            graph.canvas.set_view((-10 + shift, 10 + shift), (-9, 11))
            QTest.qWait(25)
        assert len(requests) == 2
        assert graph.canvas._items[relation.key] is region
        assert not cancellations
        graph.finish(calculate(requests[-1]))
        assert graph._result is not None
        assert graph.canvas.trace_at(key, 18) is not None
        assert graph.capture()[0].graph_upper == 17
    finally:
        graph.set_active(False)
        graph.close()


def test_fast_buffer_rejects_outdated_results_and_falls_back_to_exact_range(app):
    pytest.importorskip("pyqtgraph")
    from PySide6.QtTest import QTest

    from mathforge.application.calculator import CalculationStatus, calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.inputs[0].setText("sin(600*x)")
        graph.canvas.set_view((-1, 1), (-2, 2))
        requests = []
        graph.requested.connect(requests.append)
        graph.plot()
        padded = requests[-1]
        result = calculate(padded)
        assert result.status == CalculationStatus.APPROXIMATE
        assert result.graph_series[0].underresolved
        assert not graph.finish(result)
        QTest.qWait(10)
        exact = requests[-1]
        assert (exact.graph_lower, exact.graph_upper) == (-1, 1)
        result = calculate(exact)
        assert result.graph_series[0].segments
        assert not result.graph_series[0].underresolved
        assert graph.finish(result)
        graph.canvas.set_view((20, 22), (-2, 2))
        graph.resample()
        outdated = requests[-1]
        old = graph.canvas._items[graph.rows[0].key]
        graph.canvas.set_view((40, 42), (-2, 2))
        assert not graph.finish(calculate(outdated))
        assert graph.canvas._items[graph.rows[0].key] is old
        QTest.qWait(130)
        assert requests[-1].graph_lower < 40 < requests[-1].graph_upper
        graph.inputs[0].setText("x")
        assert graph._coverage is None
        assert graph.rows[0].key not in graph.canvas._items
        assert not graph.finish(calculate(requests[-1]))
    finally:
        graph.set_active(False)
        graph.close()


def test_fast_buffer_history_and_analysis_use_visible_not_padded_bounds(app):
    pytest.importorskip("pyqtgraph")
    from PySide6.QtTest import QTest

    from mathforge.application.calculator import CalculationOperation as Op
    from mathforge.ui.main_window import MainWindow

    window = MainWindow(prefer_fast_graph=True)
    window.show()
    app.processEvents()
    try:
        window.graph_nav.click()
        graph = window.graph_workspace
        graph.inputs[0].setText("x^2-4")
        graph.canvas.set_view((-5, 5), (-8, 8))
        requests = []
        graph.requested.connect(requests.append)

        def wait(predicate):
            for _ in range(500):
                if predicate():
                    return
                QTest.qWait(20)
            pytest.fail("Worker did not finish")

        graph.plot()
        wait(lambda: graph._result is not None and not graph._busy)
        assert requests[0].graph_lower == -7.5
        entry = window._store.entries("history")[0]
        assert entry.request.graph_lower == -5 and entry.request.graph_upper == 5
        graph.analyze_button.click()
        wait(lambda: graph._analysis_cache is not None and not graph._busy)
        analysis = requests[-1]
        assert analysis.operation == Op.GRAPH_ANALYSIS
        assert (analysis.graph_lower, analysis.graph_upper) == (-5, 5)
        graph.calculus_toggle.click()
        graph.calculus_panel.run.click()
        wait(lambda: graph._calculus_coverage is not None and not graph._busy)
        assert graph.calculus_panel.output.text().endswith("2*x")
        assert graph._calculus_coverage[:2] == (-7.5, 7.5)
        overlay = graph.canvas._items[-1]
        graph.canvas.set_view((-4, 5.5), (-8, 8))
        assert graph._result is not None
        assert graph.analyze_button.isChecked()
        assert graph.canvas._landmarks
        wait(lambda: not graph._analysis_pending and not graph._busy)
        assert graph.canvas._items[-1] is overlay
        assert graph.calculus_panel.output.text().endswith("2*x")
        assert len(window._store.entries("history")) == 1
        assert [r.operation for r in requests].count(Op.GRAPH) == 1
    finally:
        window.close()
        app.processEvents()


def test_buffer_bounds_and_zoom_threshold():
    from mathforge.ui.graph_geometry import covers_view, padded_bounds

    assert padded_bounds((-10, 10), 100) == (-15, 15)
    assert padded_bounds((90, 100), 100) == (87.5, 100)
    assert covers_view((-15, 15), (-8, 12), 100, headroom=True)
    assert not covers_view((-15, 15), (-5.5, 14.5), 100, headroom=True)
    assert covers_view((-15, 15), (-5.5, 14.5), 100)
    assert not covers_view((-15, 15), (-2, 2), 100)
    assert covers_view((87.5, 100), (90, 100), 100, headroom=True)


def test_fast_calculus_accepts_covered_inflight_view_and_rejects_distant_view(app):
    pytest.importorskip("pyqtgraph")
    from mathforge.application.calculator import CalculationOperation as Op
    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.inputs[0].setText("sin(x)")
        requests = []
        cancellations = []
        graph.requested.connect(requests.append)
        graph.superseded.connect(lambda: cancellations.append(True))
        graph.plot()
        graph.finish(calculate(requests[-1]))
        graph.calculus_toggle.click()
        graph.calculus_panel.run.click()
        derivative = requests[-1]
        assert derivative.operation == Op.GRAPH_DERIVATIVE
        assert (derivative.graph_lower, derivative.graph_upper) == (-15, 15)
        graph.canvas.set_view((-8, 12), (-10, 10))
        assert not cancellations
        graph.finish(calculate(derivative))
        assert graph._calculus_coverage[:2] == (-15, 15)
        assert not graph._calculus_pending
        assert graph.canvas.trace_at(-1, 12) is not None

        graph.canvas.set_view((-5.5, 14.5), (-10, 10))
        graph.resample()
        graph.finish(calculate(requests[-1]))
        graph._start_calculus()
        outdated = requests[-1]
        assert outdated.operation == Op.GRAPH_DERIVATIVE
        old = graph.canvas._items[-1]
        graph.canvas.set_view((40, 60), (-10, 10))
        graph.finish(calculate(outdated))
        assert graph.canvas._items[-1] is old
        assert graph._calculus_pending
    finally:
        graph.set_active(False)
        graph.close()


def test_fast_calculus_padded_underresolution_retries_exact(app):
    pytest.importorskip("pyqtgraph")
    from dataclasses import replace

    from PySide6.QtTest import QTest

    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.inputs[0].setText("sin(x)")
        requests = []
        graph.requested.connect(requests.append)
        graph.plot()
        graph.finish(calculate(requests[-1]))
        graph.calculus_toggle.click()
        graph.calculus_panel.run.click()
        padded = requests[-1]
        result = calculate(padded)
        graph.finish(
            replace(result, graph_series=(replace(result.graph_series[0], underresolved=True),))
        )
        QTest.qWait(10)
        exact = requests[-1]
        assert (exact.graph_lower, exact.graph_upper) == (-10, 10)
        graph.finish(calculate(exact))
        assert graph._calculus_coverage[:2] == (-10, 10)
        assert not graph._calculus_pending
        assert len(requests) == 3
    finally:
        graph.set_active(False)
        graph.close()


def test_fast_analysis_filters_and_click_sync_without_requests(app):
    pytest.importorskip("pyqtgraph")
    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.live.setChecked(False)
        graph.inputs[0].setText("x^2-2")
        row = graph.add_row("x")
        requests = []
        graph.requested.connect(lambda req: (requests.append(req), graph.finish(calculate(req))))
        graph.plot()
        graph.analyze_button.click()
        panel = graph.analysis_panel
        panel.scope.setCurrentIndex(panel.scope.findData(str(row.key)))
        panel.kind.setCurrentIndex(panel.kind.findData("intersection"))
        assert len(graph.canvas._landmarks) == 2
        assert len(requests) == 2
        points = np.array([(p.x, p.y) for p, _ in graph.canvas._landmarks])
        graph.canvas.pin_nearest(*graph.canvas._display(points)[1])
        assert graph.landmark_list.currentIndex() == 2
        assert panel.detail.text() == graph.canvas._landmarks[1][1]
        graph.canvas.set_view((-3, 3), (-3, 3))
        assert panel.detail.text()
        assert graph.canvas._annotation.isVisible()
    finally:
        graph.set_active(False)
        graph.close()


def test_fast_navigation_does_not_cancel_valid_inflight_analysis(app):
    pytest.importorskip("pyqtgraph")
    from mathforge.application.calculator import CalculationOperation as Op
    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.inputs[0].setText("x^2-4")
        graph.canvas.set_view((-5, 5), (-5, 5))
        requests, cancellations = [], []
        graph.requested.connect(requests.append)
        graph.superseded.connect(lambda: cancellations.append(True))
        graph.plot()
        graph.finish(calculate(requests[-1]))
        graph.analyze_button.click()
        analysis = requests[-1]
        assert analysis.operation == Op.GRAPH_ANALYSIS
        graph.canvas.set_view((-4, 4), (-5, 5))
        assert not cancellations
        graph.finish(calculate(analysis))
        assert graph.canvas._landmarks
        assert not graph._analysis_pending
        # Start another analysis, move entirely outside its coverage.
        graph._start_analysis()
        graph.canvas.set_view((20, 30), (-5, 5))
        assert not cancellations
        graph.finish(calculate(requests[-1]))
        assert not graph.canvas._landmarks
        assert graph._analysis_pending
        assert graph.timer.isActive()
        graph.timer.stop()
        graph._launch_live()
        assert requests[-1].operation == Op.GRAPH
        graph.finish(calculate(requests[-1]))
        graph._start_analysis()
        graph.inputs[0].setText("x^2-9")
        assert cancellations  # Changed mathematical inputs still cancel.
    finally:
        graph.set_active(False)
        graph.close()


def test_fast_fit_y_clips_crossing_runs_in_both_directions(app):
    pytest.importorskip("pyqtgraph")
    from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview

    canvas = PyQtGraphPreview(fast=True)
    try:
        canvas.set_curve(1, (((10, 10), (-10, -10)),), "#A5A6FF")
        canvas.set_view((-1, 1), (20, 30))
        canvas.fit_y()
        assert canvas.get_view()[1][0] < -0.9
        assert canvas.get_view()[1][1] > 0.9
        canvas.set_curve(1, (((-10, -10), (-5, -5)), ((5, 5), (10, 10))), "#A5A6FF")
        canvas.set_view((-1, 1), (20, 30))
        canvas.fit_y()
        assert canvas.get_view()[1] == (20, 30)
    finally:
        canvas.close()


def test_fast_implicit_pair_inspects_both_ordinates(app):
    pytest.importorskip("pyqtgraph")
    from mathforge.application.calculator import calculate
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace(prefer_fast=True)
    try:
        graph.set_active(True)
        graph.live.setChecked(False)
        graph.inputs[0].setText("x^2+y^2=4")
        other = graph.add_row("x=0")
        graph.requested.connect(lambda req: graph.finish(calculate(req)))
        graph.plot()
        graph.analyze_button.click()
        panel = graph.analysis_panel
        panel.scope.setCurrentIndex(panel.scope.findData(f"{graph.rows[0].key},{other.key}"))
        assert {(p.x, p.y) for p, _ in graph.canvas._landmarks} == {(0, -2), (0, 2)}
        for i, (point, label) in enumerate(graph.canvas._landmarks):
            graph.canvas.pin_nearest(*graph.canvas._display(np.array([(point.x, point.y)]))[0])
            assert panel.landmarks.currentIndex() == i + 1
            assert panel.detail.text() == label
    finally:
        graph.set_active(False)
        graph.close()
