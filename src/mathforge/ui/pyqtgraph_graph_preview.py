"""Experimental Qt scene renderer for evaluating 2D rendering performance.

This is not a drop-in GraphWorkspace canvas. It receives the same immutable
sampled geometry, but deliberately leaves the production UI unchanged.
"""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainterPath
from PySide6.QtWidgets import QGraphicsPathItem

from mathforge.ui.theme import COLORS


class PyQtGraphPreview(pg.PlotWidget):
    """Retain scene items and keep disconnected mathematical runs separate."""

    def __init__(self, *, fast=False):
        super().__init__(background=COLORS["background"])
        self.useOpenGL(False)
        self._fast = fast
        self.setAccessibleName("Experimental 2D graph renderer")
        self.plotItem.hideButtons()
        self.plotItem.setMenuEnabled(False)
        self.showGrid(x=True, y=True, alpha=0.3)
        for name in ("left", "bottom"):
            axis = self.plotItem.getAxis(name)
            axis.setPen(pg.mkPen(COLORS["muted"]))
            axis.setTextPen(pg.mkPen(COLORS["muted"]))
        self.disableAutoRange()
        self._curves = {}
        self._items = {}
        self._marker = pg.ScatterPlotItem(size=6, pxMode=True)
        self._annotation = pg.TextItem(color=COLORS["text"], fill=COLORS["panel"], anchor=(0, 1))
        self._marker.setZValue(9)
        self._annotation.setZValue(10)
        self.addItem(self._marker, ignoreBounds=True)
        self.addItem(self._annotation, ignoreBounds=True)
        self._annotation.hide()

    def set_view(self, xlim, ylim, *, notify=True):
        self.setRange(xRange=xlim, yRange=ylim, padding=0, disableAutoRange=True)
        self.clear_pin()

    def clear_pin(self):
        self._marker.setData([], [])
        self._annotation.hide()

    def remove_curve(self, key):
        for item in self._items.pop(key, ()):
            self.removeItem(item)
        self._curves.pop(key, None)
        self.clear_pin()

    def set_curve(self, key, segments, color, *, relation="function", regions=(), endpoints=()):
        self.remove_curve(key)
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
        if line_runs:
            points = np.concatenate(
                [part for run in line_runs for part in (run, [[np.nan, np.nan]])]
            )
            pen = pg.mkPen(
                color,
                width=1 if self._fast else 1.9,
                style=(Qt.PenStyle.DashLine if relation in ("<", ">") else Qt.PenStyle.SolidLine),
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
                self._marker.setData([x], [y], pen=pg.mkPen(color), brush=pg.mkBrush(color))
                self._annotation.setText(f"≈ ({x:.6g}, {y:.6g})")
                self._annotation.setPos(x, y)
                self._annotation.show()
                return x, y
        self.clear_pin()
        return None
