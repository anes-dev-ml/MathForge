"""Canvas-first graph controls and curve-attached approximate coordinate inspection."""

import math

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator, MaxNLocator
from PySide6.QtCore import Signal

from mathforge.engine.graphing import MAX_X, MIN_WIDTH
from mathforge.ui.theme import COLORS


class GraphCanvas(FigureCanvasQTAgg):
    viewport_changed = Signal()

    def __init__(self):
        self.figure = Figure(facecolor=COLORS["background"])
        super().__init__(self.figure)
        self.setAccessibleName("Graph canvas; drag to pan, scroll to zoom, click a curve")
        self.setMinimumSize(180, 180)
        self.figure.subplots_adjust(left=0.075, right=0.985, bottom=0.075, top=0.985)
        self.axes = self.figure.add_subplot()
        ax = self.axes
        ax.set_facecolor(COLORS["background"])
        ax.tick_params(colors=COLORS["muted"], labelsize=9, length=0)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=10))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=10))
        ax.xaxis.set_minor_locator(AutoMinorLocator(2))
        ax.yaxis.set_minor_locator(AutoMinorLocator(2))
        ax.grid(which="major", color=COLORS["border"], linewidth=0.8)
        ax.grid(which="minor", color=COLORS["border"], linewidth=0.35, alpha=0.55)
        for spine in ax.spines.values():
            spine.set_color(COLORS["muted"])
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.set_xlim(-10, 10)
        ax.set_ylim(-10, 10)
        self._artists = {}
        self._drag = None
        self._changing = False
        (self.marker,) = ax.plot([], [], marker="o", linestyle="none", markersize=6, zorder=9)
        self.annotation = ax.annotate(
            "",
            (0, 0),
            xytext=(10, 10),
            textcoords="offset points",
            color=COLORS["text"],
            fontsize=10,
            zorder=10,
            bbox={"boxstyle": "round,pad=0.45", "fc": COLORS["panel"], "ec": COLORS["border"]},
        )
        self.annotation.set_visible(False)
        self._position_axes()
        ax.callbacks.connect("xlim_changed", self._view_changed)
        ax.callbacks.connect("ylim_changed", self._view_changed)
        self.mpl_connect("button_press_event", self._press)
        self.mpl_connect("button_release_event", self._release)
        self.mpl_connect("motion_notify_event", self._move)
        self.mpl_connect("scroll_event", self._scroll)
        self.mpl_connect("resize_event", lambda _: self.clear_pin())

    def _position_axes(self):
        ax = self.axes
        ax.spines["left"].set_position(
            ("data", 0) if ax.get_xlim()[0] < 0 < ax.get_xlim()[1] else ("outward", 0)
        )
        ax.spines["bottom"].set_position(
            ("data", 0) if ax.get_ylim()[0] < 0 < ax.get_ylim()[1] else ("outward", 0)
        )

    def _view_changed(self, _axes):
        if not self._changing:
            self._position_axes()
            self.clear_pin()
            self.draw_idle()
            self.viewport_changed.emit()

    @staticmethod
    def _bounded(bounds, limit, minimum):
        lo, hi = bounds
        if not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo:
            return None
        width = min(2 * limit, max(minimum, hi - lo))
        center = (lo + hi) / 2
        lo = max(-limit, min(limit - width, center - width / 2))
        return lo, lo + width

    def set_view(self, xlim, ylim, *, notify=True):
        xlim = self._bounded(xlim, MAX_X, MIN_WIDTH)
        ylim = self._bounded(ylim, 1e12, MIN_WIDTH)
        if xlim is None or ylim is None:
            return
        self._changing = True
        try:
            self.axes.set_xlim(*xlim)
            self.axes.set_ylim(*ylim)
            self._position_axes()
            self.clear_pin()
            self.draw_idle()
        finally:
            self._changing = False
        if notify:
            self.viewport_changed.emit()

    def reset(self):
        self.set_view((-10, 10), (-10, 10))

    def zoom(self, factor, x=None, y=None):
        xl, yl = self.axes.get_xlim(), self.axes.get_ylim()
        x = sum(xl) / 2 if x is None else x
        y = sum(yl) / 2 if y is None else y
        self.set_view(
            tuple(x + (v - x) * factor for v in xl), tuple(y + (v - y) * factor for v in yl)
        )

    def fit_y(self):
        lo_x, hi_x = self.axes.get_xlim()
        segments = []
        for lines in self._artists.values():
            for line in lines:
                xs, ys = np.asarray(line.get_xdata()), np.asarray(line.get_ydata())
                segments.append(ys[(xs >= lo_x) & (xs <= hi_x)])
        if not segments:
            return
        values = np.concatenate(segments)
        if len(values):
            lo, hi = np.percentile(values, [2, 98])
            pad = max((hi - lo) * 0.1, 0.5)
            self.set_view(self.axes.get_xlim(), (lo - pad, hi + pad))

    def square_units(self):
        xl, yl = self.axes.get_xlim(), self.axes.get_ylim()
        bbox = self.axes.bbox
        half = (xl[1] - xl[0]) * bbox.height / max(bbox.width, 1) / 2
        center = sum(yl) / 2
        self.set_view(xl, (center - half, center + half))

    def set_curve(self, key, segments, color):
        self.clear_pin()
        lines = self._artists.setdefault(key, [])
        while len(lines) > len(segments):
            lines.pop().remove()
        for index, segment in enumerate(segments):
            xs, ys = zip(*segment, strict=True)
            if index == len(lines):
                (line,) = self.axes.plot([], [], linewidth=1.9, zorder=3)
                lines.append(line)
            line = lines[index]
            line.set_data(xs, ys)
            line.set_color(color)
            line.set_marker("o" if len(segment) == 1 else "")
        self.draw_idle()

    def remove_curve(self, key):
        for line in self._artists.pop(key, []):
            line.remove()
        self.clear_pin()
        self.draw_idle()

    def recolor(self, key, color):
        for line in self._artists.get(key, []):
            line.set_color(color)
        self.clear_pin()
        self.draw_idle()

    def clear_curves(self):
        for key in list(self._artists):
            self.remove_curve(key)

    def clear_pin(self):
        self.marker.set_data([], [])
        self.annotation.set_visible(False)

    def pin_nearest(self, px, py, radius=12):
        """Project a click onto a returned polyline, never across separate segments."""
        target = np.array([px, py])
        best = None
        for key, lines in self._artists.items():
            for line in lines:
                xy = np.column_stack((line.get_xdata(), line.get_ydata()))
                display = self.axes.transData.transform(xy)
                if len(display) == 1:
                    distance = float(np.linalg.norm(display[0] - target))
                    point = xy[0]
                else:
                    delta = display[1:] - display[:-1]
                    lengths = np.sum(delta * delta, axis=1)
                    t = np.clip(
                        np.sum((target - display[:-1]) * delta, axis=1)
                        / np.maximum(lengths, 1e-30),
                        0,
                        1,
                    )
                    distances = np.linalg.norm(display[:-1] + delta * t[:, None] - target, axis=1)
                    i = int(np.argmin(distances))
                    distance = float(distances[i])
                    point = xy[i] + (xy[i + 1] - xy[i]) * t[i]
                if distance <= radius and (best is None or distance < best[0]):
                    best = distance, point, line.get_color(), key
        self.clear_pin()
        if best:
            _, point, color, key = best
            x, y = map(float, point)
            self.marker.set_data([x], [y])
            self.marker.set_color(color)
            self.annotation.xy = (x, y)
            self.annotation.set_text(f"≈ ({x:.6g}, {y:.6g})")
            self.annotation.set_position(
                (
                    -10 if px > self.axes.bbox.x1 - 125 else 10,
                    -12 if py > self.axes.bbox.y1 - 55 else 10,
                )
            )
            self.annotation.set_ha("right" if px > self.axes.bbox.x1 - 125 else "left")
            self.annotation.set_va("top" if py > self.axes.bbox.y1 - 55 else "bottom")
            self.annotation.set_visible(True)
            self.draw_idle()
            return key, x, y
        self.draw_idle()
        return None

    def _press(self, event):
        if event.button == 1 and event.inaxes is self.axes:
            self._drag = (event.x, event.y, self.axes.get_xlim(), self.axes.get_ylim(), False)

    def _move(self, event):
        if self._drag is None or event.x is None or event.y is None:
            return
        px, py, xl, yl, moved = self._drag
        dx, dy = event.x - px, event.y - py
        if moved or abs(dx) + abs(dy) > 4:
            self._drag = px, py, xl, yl, True
            sx = (xl[1] - xl[0]) * dx / max(self.axes.bbox.width, 1)
            sy = (yl[1] - yl[0]) * dy / max(self.axes.bbox.height, 1)
            self.set_view(tuple(v - sx for v in xl), tuple(v - sy for v in yl))

    def _release(self, event):
        drag, self._drag = self._drag, None
        if drag and not drag[-1] and event.inaxes is self.axes:
            self.pin_nearest(event.x, event.y)

    def _scroll(self, event):
        if event.inaxes is self.axes:
            self.zoom(0.8 if event.step > 0 else 1.25, event.xdata, event.ydata)
