"""Experimental Qt scene renderer for evaluating 2D rendering performance.

Optional retained Qt raster canvas. The workspace owns mathematical requests;
this class owns geometry, view controls and interaction.
"""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsPathItem

from mathforge.engine.graphing import MAX_X, MIN_WIDTH
from mathforge.ui.graph_geometry import bounded_view, nearest_on_run
from mathforge.ui.theme import COLORS


class PyQtGraphPreview(pg.PlotWidget):
    """Retain scene items and keep disconnected mathematical runs separate."""

    viewport_changed = Signal()
    point_pinned = Signal(object, float, float)
    landmark_pinned = Signal(int)

    def __init__(self, *, fast=False):
        super().__init__(background=COLORS["background"])
        self.useOpenGL(False)
        self._fast = fast
        self.setAccessibleName("Fast graph canvas; drag to pan, scroll to zoom, click a curve")
        self.setMinimumSize(180, 180)
        self.trace_enabled = False
        self._drag = None
        self._trace_key = None
        self._landmarks = ()
        self._changing = False
        self.plotItem.hideButtons()
        self.plotItem.setMenuEnabled(False)
        self.showGrid(x=True, y=True, alpha=0.3)
        for name in ("left", "bottom"):
            axis = self.plotItem.getAxis(name)
            axis.setPen(pg.mkPen(COLORS["muted"]))
            axis.setTextPen(pg.mkPen(COLORS["muted"]))
        self.disableAutoRange()
        self._view = self.plotItem.getViewBox()
        self._view.setMouseEnabled(x=False, y=False)
        self._view.setLimits(
            xMin=-MAX_X, xMax=MAX_X, yMin=-1e12, yMax=1e12, minXRange=MIN_WIDTH, minYRange=MIN_WIDTH
        )
        for angle in (0, 90):
            axis = pg.InfiniteLine(pos=0, angle=angle, pen=pg.mkPen(COLORS["muted"]))
            axis.setZValue(0)
            self.addItem(axis, ignoreBounds=True)
        self._curves = {}
        self._items = {}
        self._geometry = {}
        self._marker = pg.ScatterPlotItem(size=6, pxMode=True)
        self._annotation = pg.TextItem(color=COLORS["text"], fill=COLORS["panel"], anchor=(0, 1))
        self._marker.setZValue(9)
        self._annotation.setZValue(10)
        self.addItem(self._marker, ignoreBounds=True)
        self.addItem(self._annotation, ignoreBounds=True)
        self._annotation.hide()
        self._landmark_item = pg.ScatterPlotItem(
            size=7, pen=pg.mkPen(COLORS["background"]), brush=pg.mkBrush(COLORS["accent"])
        )
        self._landmark_item.setZValue(8)
        self.addItem(self._landmark_item, ignoreBounds=True)
        self.set_view((-10, 10), (-10, 10), notify=False)
        self._view.sigRangeChanged.connect(self._range_changed)

    def get_view(self):
        return tuple(tuple(bounds) for bounds in self._view.viewRange())

    def _range_changed(self, *_):
        if not self._changing:
            self.clear_pin()
            self.viewport_changed.emit()

    def set_view(self, xlim, ylim, *, notify=True):
        xlim = bounded_view(xlim, MAX_X, MIN_WIDTH)
        ylim = bounded_view(ylim, 1e12, MIN_WIDTH)
        if xlim is None or ylim is None:
            return
        self._changing = True
        try:
            self.setRange(xRange=xlim, yRange=ylim, padding=0, disableAutoRange=True)
            self.clear_pin()
        finally:
            self._changing = False
        if notify:
            self.viewport_changed.emit()

    def reset(self):
        self.set_view((-10, 10), (-10, 10))

    def zoom(self, factor, x=None, y=None):
        xl, yl = self.get_view()
        x = sum(xl) / 2 if x is None else x
        y = sum(yl) / 2 if y is None else y
        self.set_view(
            tuple(x + (v - x) * factor for v in xl), tuple(y + (v - y) * factor for v in yl)
        )

    def fit_y(self):
        xl, _ = self.get_view()
        values = [
            run[(run[:, 0] >= xl[0]) & (run[:, 0] <= xl[1]), 1]
            for runs, _, _ in self._curves.values()
            for run in runs
        ]
        if values:
            values = np.concatenate(values)
            if len(values):
                lo, hi = np.percentile(values, [2, 98])
                pad = max((hi - lo) * 0.1, 0.5)
                self.set_view(xl, (lo - pad, hi + pad))

    def square_units(self):
        xl, yl = self.get_view()
        rect = self._view.sceneBoundingRect()
        half = (xl[1] - xl[0]) * rect.height() / max(rect.width(), 1) / 2
        center = sum(yl) / 2
        self.set_view(xl, (center - half, center + half))

    def clear_pin(self):
        if self._annotation.isVisible() or len(self._marker.data):
            self._marker.setData([], [])
            self._annotation.hide()

    def remove_curve(self, key):
        for item in self._items.pop(key, ()):
            self.removeItem(item)
        self._curves.pop(key, None)
        self._geometry.pop(key, None)
        if self._trace_key == key:
            self._trace_key = None
        self.clear_pin()

    def clear_curves(self):
        for key in tuple(self._curves):
            self.remove_curve(key)

    def recolor(self, key, color):
        if key in self._geometry:
            segments, relation, regions, endpoints, style = self._geometry[key]
            self.set_curve(
                key,
                segments,
                color,
                relation=relation,
                regions=regions,
                endpoints=endpoints,
                style=style,
            )

    def set_curve(
        self, key, segments, color, *, relation="function", regions=(), endpoints=(), style=None
    ):
        self.remove_curve(key)
        self._geometry[key] = (segments, relation, regions, endpoints, style)
        runs = tuple(np.asarray(segment, dtype=float).reshape(-1, 2) for segment in segments)
        self._curves[key] = (runs, relation, color)
        items = []
        # A single path per region preserves holes and separate rings.
        for polygon in regions:
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.WindingFill)
            for ring in polygon:
                if not ring:
                    continue
                path.moveTo(*ring[0])
                for point in ring[1:]:
                    path.lineTo(*point)
                if len(ring) > 1 and ring[-1] == ring[0]:
                    path.closeSubpath()
            item = QGraphicsPathItem(path)
            brush = QColor(color)
            brush.setAlphaF(0.18)
            item.setBrush(brush)
            item.setPen(pg.mkPen(None))
            item.setZValue(1)
            items.append(item)
        # NaN separators are explicit breaks. Use finite connectivity, never
        # a path spanning two independent mathematical sampling components.
        line_runs = [run for run in runs if len(run) > 1]
        if line_runs and style != "none":
            points = np.concatenate(
                [part for run in line_runs for part in (run, [[np.nan, np.nan]])]
            )
            pen = pg.mkPen(
                color,
                width=1 if self._fast else 1.9,
                style=(
                    Qt.PenStyle.DashLine
                    if style == "--" or (style is None and relation in ("<", ">"))
                    else Qt.PenStyle.SolidLine
                ),
            )
            line = pg.PlotDataItem(
                points[:, 0], points[:, 1], pen=pen, connect="finite", antialias=not self._fast
            )
            line.setZValue(3)
            items.append(line)
        isolated = [run[0] for run in runs if len(run) == 1]
        if isolated:
            points = np.asarray(isolated)
            marker = pg.ScatterPlotItem(
                x=points[:, 0], y=points[:, 1], size=6, pen=pg.mkPen(color), brush=pg.mkBrush(color)
            )
            marker.setZValue(6)
            items.append(marker)
        for x, y, closed in endpoints:
            marker = pg.ScatterPlotItem(
                x=[x],
                y=[y],
                size=6,
                pen=pg.mkPen(color, width=1.6),
                brush=pg.mkBrush(color if closed else COLORS["background"]),
            )
            marker.setZValue(6 if not closed else 7)
            items.append(marker)
        for item in items:
            self.addItem(item, ignoreBounds=True)
        self._items[key] = items

    def trace_at(self, key, x):
        if key not in self._curves:
            self.clear_pin()
            return None
        runs, relation, color = self._curves[key]
        if relation not in ("function", "piecewise"):
            self.clear_pin()
            return None
        for run in runs:
            if len(run) and run[0, 0] <= x <= run[-1, 0]:
                y = float(np.interp(x, run[:, 0], run[:, 1]))
                self._show_pin(x, y, color, f"≈ ({x:.6g}, {y:.6g})")
                return x, y
        self.clear_pin()
        return None

    def _show_pin(self, x, y, color, text):
        self._marker.setData([x], [y], pen=pg.mkPen(color), brush=pg.mkBrush(color))
        self._annotation.setText(text)
        xl, yl = self.get_view()
        self._annotation.setAnchor((1 if x > sum(xl) / 2 else 0, 0 if y > sum(yl) / 2 else 1))
        self._annotation.setPos(x, y)
        self._annotation.show()

    def set_landmarks(self, points):
        self.clear_pin()
        self._landmarks = tuple(points)
        self._landmark_item.setData([p.x for p, _ in points], [p.y for p, _ in points])

    def pin_landmark(self, index, *, reveal=False):
        if not 0 <= index < len(self._landmarks):
            return
        point, label = self._landmarks[index]
        if reveal:
            xl, yl = self.get_view()
            if not yl[0] < point.y < yl[1]:
                half = (yl[1] - yl[0]) / 2
                self.set_view(xl, (point.y - half, point.y + half), notify=False)
        approx = "≈ " if point.approximate else ""
        text = (
            label if len(label) <= 65 else f"{approx}{point.kind.title()} · see selector for point"
        )
        self._show_pin(point.x, point.y, COLORS["accent"], text)

    def _display(self, points):
        # Transform data to logical scene pixels, preserving independent runs.
        transform = self._view.childGroup.sceneTransform()
        return points @ np.array(
            [[transform.m11(), transform.m12()], [transform.m21(), transform.m22()]]
        ) + [transform.dx(), transform.dy()]

    def pin_nearest(self, px, py, radius=12, *, landmarks=True, selected_key=None):
        target = np.array([px, py])
        if landmarks and self._landmarks:
            points = np.array([(p.x, p.y) for p, _ in self._landmarks])
            distances = np.linalg.norm(self._display(points) - target, axis=1)
            index = int(np.argmin(distances))
            if distances[index] <= min(radius, 10):
                self.pin_landmark(index)
                self.landmark_pinned.emit(index)
                return None
        self.landmark_pinned.emit(-1)
        best = None
        for key, (runs, relation, color) in self._curves.items():
            if selected_key is not None and key != selected_key:
                continue
            for run in runs:
                if not len(run):
                    continue
                display = self._display(run)
                distance, point = nearest_on_run(run, display, target)
                if distance <= radius and (best is None or distance < best[0]):
                    best = distance, point, key, relation, color
        self.clear_pin()
        if best is None:
            return None
        _, point, key, relation, color = best
        x, y = map(float, point)
        label = (
            "Boundary ≈"
            if relation not in ("function", "piecewise", "polar", "parametric")
            else "≈"
        )
        self._show_pin(x, y, color, f"{label} ({x:.6g}, {y:.6g})")
        return key, x, y

    def _scene_position(self, event):
        return self.mapToScene(event.position().toPoint())

    def mousePressEvent(self, event):
        pos = self._scene_position(event)
        if (
            event.button() != Qt.MouseButton.LeftButton
            or not self._view.sceneBoundingRect().contains(pos)
        ):
            super().mousePressEvent(event)
            return
        if self.trace_enabled:
            selected = self.pin_nearest(pos.x(), pos.y(), landmarks=False)
            if selected is not None:
                self._trace_key = selected[0]
                event.accept()
                return
        self._drag = (pos, self.get_view(), False)
        event.accept()

    def mouseMoveEvent(self, event):
        pos = self._scene_position(event)
        if self._trace_key is not None:
            if self._view.sceneBoundingRect().contains(pos):
                _, relation, _ = self._curves[self._trace_key]
                if relation in ("function", "piecewise"):
                    self.trace_at(self._trace_key, self._view.mapSceneToView(pos).x())
                else:
                    self.pin_nearest(
                        pos.x(), pos.y(), landmarks=False, selected_key=self._trace_key
                    )
            event.accept()
            return
        if self._drag is None:
            super().mouseMoveEvent(event)
            return
        start, (xl, yl), moved = self._drag
        delta = pos - start
        if moved or abs(delta.x()) + abs(delta.y()) > 4:
            self._drag = (start, (xl, yl), True)
            rect = self._view.sceneBoundingRect()
            dx = (xl[1] - xl[0]) * delta.x() / max(rect.width(), 1)
            dy = (yl[1] - yl[0]) * delta.y() / max(rect.height(), 1)
            self.set_view(tuple(v - dx for v in xl), tuple(v + dy for v in yl))
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        if self._trace_key is not None:
            self._trace_key = None
            event.accept()
            return
        drag, self._drag = self._drag, None
        if drag is None:
            super().mouseReleaseEvent(event)
            return
        pos = self._scene_position(event)
        if not drag[-1] and self._view.sceneBoundingRect().contains(pos):
            selected = self.pin_nearest(pos.x(), pos.y())
            if selected is not None:
                self.point_pinned.emit(*selected)
        event.accept()

    def wheelEvent(self, event):
        pos = self._scene_position(event)
        delta = event.angleDelta().y()
        if delta and self._view.sceneBoundingRect().contains(pos):
            point = self._view.mapSceneToView(pos)
            self.zoom(0.8 if delta > 0 else 1.25, point.x(), point.y())
            event.accept()
            return
        super().wheelEvent(event)
