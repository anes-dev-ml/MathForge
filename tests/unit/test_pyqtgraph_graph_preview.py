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
