"""Bounded world-coordinate ticks, grid geometry and a single Qt text overlay."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QMatrix4x4, QPainter, QVector4D

from mathforge.ui.surface_geometry import surface_display_spans
from mathforge.ui.theme import COLORS


@dataclass(frozen=True, slots=True)
class AxisTick:
    value: float
    position: float
    text: str


@dataclass(frozen=True, slots=True)
class AxisLabel:
    position: tuple[float, float, float]
    text: str
    title: bool = False


@dataclass(frozen=True, slots=True)
class SurfaceAxes:
    grid: np.ndarray
    lines: np.ndarray
    labels: tuple[AxisLabel, ...]


def _tick_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    if abs(value) >= Decimal("1e6") or abs(value) < Decimal("0.001"):
        return format(value.normalize(), "E").lower()
    return format(value.normalize(), "f")


def world_ticks(lower: float, upper: float, half_width: float) -> tuple[AxisTick, ...]:
    """Generate at most six nice ticks without accumulating float step error.

    Decimal arithmetic preserves distinct labels near large world offsets.
    Display positions use the same float64 normalization as surface vertices.
    """
    if not np.isfinite([lower, upper, half_width]).all() or upper <= lower or half_width <= 0:
        raise ValueError("Tick bounds must be finite and increasing.")
    lo, hi = Decimal(str(lower)), Decimal(str(upper))
    target = (hi - lo) / 4
    scale = Decimal(10) ** target.adjusted()
    step = next(scale * m for m in (1, 2, Decimal("2.5"), 5, 10) if scale * m >= target)
    start = (lo / step).to_integral_value(rounding=ROUND_CEILING) * step
    ticks = []
    for i in range(6):
        value = start + i * step
        if value > hi:
            break
        world = float(value)
        position = ((world - lower) / (upper - lower) - 0.5) * (2 * half_width)
        ticks.append(AxisTick(world, position, _tick_text(value)))
    return tuple(ticks)


def build_surface_axes(
    bounds: tuple[float, float, float, float],
    z_limits: tuple[float, float],
    *,
    equal_scale=False,
) -> SurfaceAxes:
    """Build a three-sided coordinate grid, ticks and labels in display units."""
    x0, x1, y0, y1 = bounds
    xt = world_ticks(x0, x1, 5)
    yt = world_ticks(y0, y1, 5)
    zt = world_ticks(*z_limits, 4)
    origin = (-5, -5, -4)
    grid = []
    lines = [origin, (5, -5, -4), origin, (-5, 5, -4), origin, (-5, -5, 4)]
    labels = [
        AxisLabel((5.55, -5.65, -4), "x", True),
        AxisLabel((-5.65, 5.55, -4), "y", True),
        AxisLabel((-5.55, -5.55, 4.55), "z", True),
    ]

    for tick in xt:
        x = tick.position
        grid.extend(((x, -5, -4), (x, 5, -4), (x, -5, -4), (x, -5, 4)))
        lines.extend(((x, -5, -4), (x, -5.18, -4)))
        labels.append(AxisLabel((x, -5.48, -4), tick.text))

    for tick in yt:
        y = tick.position
        grid.extend(((-5, y, -4), (5, y, -4), (-5, y, -4), (-5, y, 4)))
        lines.extend(((-5, y, -4), (-5.18, y, -4)))
        labels.append(AxisLabel((-5.48, y, -4), tick.text))

    for tick in zt:
        z = tick.position
        grid.extend(((-5, -5, z), (5, -5, z), (-5, -5, z), (-5, 5, z)))
        lines.extend(((-5, -5, z), (-5.18, -5.18, z)))
        labels.append(AxisLabel((-5.48, -5.48, z), tick.text))

    scale = surface_display_spans(bounds, z_limits, equal_scale=equal_scale) / (10, 10, 8)
    if equal_scale:
        labels = [
            AxisLabel(
                tuple(float(v) for v in np.asarray(label.position) * scale), label.text, label.title
            )
            for label in labels
        ]
    return SurfaceAxes(
        np.asarray(np.asarray(grid).reshape(-1, 3) * scale, dtype=np.float32),
        np.asarray(np.asarray(lines).reshape(-1, 3) * scale, dtype=np.float32),
        tuple(labels),
    )


def project_label(
    position: tuple[float, float, float], matrix: QMatrix4x4, rect: QRectF
) -> tuple[float, float] | None:
    """Project onto logical widget pixels, rejecting points behind the camera."""
    point = matrix.map(QVector4D(*position, 1))
    w = point.w()
    if w <= 0:
        return None
    x, y, z = point.x() / w, point.y() / w, point.z() / w
    if not np.isfinite([x, y, z]).all() or abs(z) > 1 or abs(x) > 1 or abs(y) > 1:
        return None
    return (
        rect.left() + (x + 1) * rect.width() / 2,
        rect.top() + (1 - y) * rect.height() / 2,
    )


def paint_axis_labels(
    painter: QPainter, matrix: QMatrix4x4, rect: QRectF, labels: tuple[AxisLabel, ...]
):
    """Batch text in one painter; omit offscreen/overlapping labels during rotation."""
    normal, title = QFont(painter.font()), QFont(painter.font())
    normal.setPointSize(8)
    title.setPointSize(10)
    title.setBold(True)
    metrics = {False: QFontMetricsF(normal), True: QFontMetricsF(title)}
    occupied: list[QRectF] = []
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    for label in labels:  # axis names come first, so they win collisions
        position = project_label(label.position, matrix, rect)
        if position is None:
            continue
        metric = metrics[label.title]
        width, height = metric.horizontalAdvance(label.text) + 4, metric.height() + 2
        x, y = position
        box = QRectF(x - width / 2, y - height / 2, width, height)
        if not rect.contains(box) or any(box.intersects(other) for other in occupied):
            continue
        painter.setFont(title if label.title else normal)
        painter.setPen(QColor(COLORS["text" if label.title else "muted"]))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label.text)
        occupied.append(box.adjusted(-2, -2, 2, 2))
