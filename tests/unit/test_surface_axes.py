"""World-coordinate tick placement and text projection without OpenGL."""

import numpy as np
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QMatrix4x4, QPainter

from mathforge.ui.surface_axes import (
    build_surface_axes,
    paint_axis_labels,
    project_label,
    world_ticks,
)


@pytest.mark.parametrize(
    ("lo", "hi", "half"),
    [(-5.0, 5.0, 5), (20.0, 20.001, 5), (1e12 - 0.005, 1e12, 4), (-1e12, 1e12, 4)],
)
def test_world_ticks_are_bounded_distinct_and_use_surface_normalization(lo, hi, half):
    ticks = world_ticks(lo, hi, half)
    assert 3 <= len(ticks) <= 6
    assert len({tick.text for tick in ticks}) == len(ticks)
    for tick in ticks:
        assert lo <= tick.value <= hi
        assert float(tick.text) == tick.value
        assert tick.position == pytest.approx(((tick.value - lo) / (hi - lo) - 0.5) * 2 * half)


def test_axes_layout_uses_world_values_and_bounded_geometry():
    axes = build_surface_axes((10, 20, -2, 2), (100, 200))
    assert [label.text for label in axes.labels[:3]] == ["x", "y", "z"]
    assert {"10", "20", "100", "200"} <= {label.text for label in axes.labels}
    assert len(axes.labels) <= 21
    assert axes.lines.shape[1] == axes.grid.shape[1] == 3
    assert np.isfinite(axes.lines).all()
    assert np.isfinite(axes.grid).all()


def test_projection_and_single_painter_overlay(app):
    rect = QRectF(0, 0, 200, 100)
    matrix = QMatrix4x4()
    assert project_label((0, 0, 0), matrix, rect) == (100, 50)
    assert project_label((0.5, 0.5, 0), matrix, rect) == (150, 25)
    assert project_label((2, 0, 0), matrix, rect) is None
    matrix.perspective(60, 2, 0.1, 100)
    assert project_label((0, 0, 1), matrix, rect) is None

    image = QImage(400, 300, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        projection = QMatrix4x4()
        projection.scale(0.12)
        paint_axis_labels(
            painter,
            projection,
            QRectF(image.rect()),
            build_surface_axes((-5, 5, -5, 5), (-1, 1)).labels,
        )
    finally:
        painter.end()
    assert any(
        image.pixelColor(x, y).alpha() for x in range(image.width()) for y in range(image.height())
    )
