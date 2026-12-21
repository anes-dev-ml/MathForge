"""Canvas-first graph controls and curve-attached approximate coordinate inspection."""

import math

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.patches import PathPatch
from matplotlib.path import Path
from matplotlib.ticker import AutoMinorLocator, MaxNLocator
from PySide6.QtCore import Signal

from mathforge.engine.graphing import MAX_X, MIN_WIDTH
from mathforge.ui.theme import COLORS


class GraphCanvas(FigureCanvasQTAgg):
    viewport_changed = Signal()
    point_pinned = Signal(object, float, float)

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
        self._region_artists = {}
        self._endpoint_artists = {}
        self._relation_keys = set()
        self._parameter_path_keys = set()
        self._drag = None
        self.trace_enabled = False
        self._trace_key = None
        self._landmarks = ()
        self._changing = False
        (self.marker,) = ax.plot([], [], marker="o", linestyle="none", markersize=6, zorder=9)
        self.landmark_artist = ax.scatter(
            [],
            [],
            s=28,
            color=COLORS["accent"],
            edgecolors=COLORS["background"],
            linewidths=0.7,
            zorder=8,
        )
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
        # Pins are composited over a clean static graph after every full draw.
        self.marker.set_animated(True)
        self.annotation.set_animated(True)
        self._pin_background = None
        self.mpl_connect("draw_event", self._cache_pin_background)
        self._position_axes()
        ax.callbacks.connect("xlim_changed", self._view_changed)
        ax.callbacks.connect("ylim_changed", self._view_changed)
        self.mpl_connect("button_press_event", self._press)
        self.mpl_connect("button_release_event", self._release)
        self.mpl_connect("motion_notify_event", self._move)
        self.mpl_connect("scroll_event", self._scroll)
        self.mpl_connect("resize_event", self._resize_pin_background)

    def _position_axes(self):
        ax = self.axes
        for name, limits in (("left", ax.get_xlim()), ("bottom", ax.get_ylim())):
            position = ("data", 0) if limits[0] < 0 < limits[1] else ("outward", 0)
            # set_position resets axis ticks, even for an identical position.
            if ax.spines[name].get_position() != position:
                ax.spines[name].set_position(position)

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
            if xlim != self.axes.get_xlim():
                self.axes.set_xlim(*xlim)
            if ylim != self.axes.get_ylim():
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

    def set_curve(self, key, segments, color, *, relation="function", regions=(), endpoints=()):
        self.clear_pin()
        if relation in ("function", "piecewise"):
            self._relation_keys.discard(key)
        else:
            self._relation_keys.add(key)
        if relation in ("parametric", "polar"):
            self._parameter_path_keys.add(key)
        else:
            self._parameter_path_keys.discard(key)
        for patch in self._region_artists.pop(key, []):
            patch.remove()
        patches = []
        for polygon in regions:
            paths = [Path(ring, closed=True) for ring in polygon]
            path = Path.make_compound_path(*paths)
            patch = PathPatch(path, facecolor=color, edgecolor="none", alpha=0.18, zorder=1)
            self.axes.add_patch(patch)
            patches.append(patch)
        self._region_artists[key] = patches
        for marker in self._endpoint_artists.pop(key, []):
            marker.remove()
        markers = []
        # Open markers paint over the line with the canvas background.
        for x, y, closed in sorted(endpoints, key=lambda point: point[2]):
            (marker,) = self.axes.plot(
                [x],
                [y],
                marker="o",
                linestyle="none",
                markersize=6,
                markeredgewidth=1.6,
                markeredgecolor=color,
                markerfacecolor=color if closed else COLORS["background"],
                zorder=6,
            )
            markers.append(marker)
        self._endpoint_artists[key] = markers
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
            line.set_linestyle("--" if relation in ("<", ">") else "-")
        self.draw_idle()

    def remove_curve(self, key):
        self._relation_keys.discard(key)
        self._parameter_path_keys.discard(key)
        for patch in self._region_artists.pop(key, []):
            patch.remove()
        for marker in self._endpoint_artists.pop(key, []):
            marker.remove()
        for line in self._artists.pop(key, []):
            line.remove()
        self.clear_pin()
        self.draw_idle()

    def recolor(self, key, color):
        for patch in self._region_artists.get(key, []):
            patch.set_facecolor(color)
        for marker in self._endpoint_artists.get(key, []):
            closed = marker.get_markerfacecolor() != COLORS["background"]
            marker.set_markeredgecolor(color)
            if closed:
                marker.set_markerfacecolor(color)
        for line in self._artists.get(key, []):
            line.set_color(color)
        self.clear_pin()
        self.draw_idle()

    def clear_curves(self):
        for key in list(self._artists):
            self.remove_curve(key)

    def _resize_pin_background(self, _event):
        self._pin_background = None
        self.clear_pin()

    def _draw_pin_artists(self):
        if self.annotation.get_visible():
            self.axes.draw_artist(self.marker)
            self.axes.draw_artist(self.annotation)

    def _cache_pin_background(self, _event):
        # A save can draw at a different DPI and includes animated artists.
        if self.is_saving():
            self._pin_background = None
            return
        self._pin_background = self.copy_from_bbox(self.figure.bbox)
        self._draw_pin_artists()

    def _redraw_pin(self):
        # A pending static change must be rendered before reusing the background.
        if self._pin_background is None or self.figure.stale or self._draw_pending:
            self.draw_idle()
            return
        self.restore_region(self._pin_background)
        self._draw_pin_artists()
        # Annotation can extend beyond the axes; repaint the full figure.
        self.blit(self.figure.bbox)

    def clear_pin(self):
        if self.annotation.get_visible():
            self.marker.set_data([], [])
            self.annotation.set_visible(False)

    def set_landmarks(self, points):
        self.clear_pin()
        self._landmarks = tuple(points)
        self.landmark_artist.set_offsets(
            np.array([(p.x, p.y) for p, _ in self._landmarks]).reshape(-1, 2)
        )
        self.draw_idle()

    def pin_landmark(self, index, *, reveal=False):
        if not 0 <= index < len(self._landmarks):
            return
        point, label = self._landmarks[index]
        if reveal:
            lo, hi = self.axes.get_ylim()
            if not lo < point.y < hi:
                half = (hi - lo) / 2
                self.set_view(self.axes.get_xlim(), (point.y - half, point.y + half), notify=False)
        # Full exact coordinates remain in the accessible selector.
        approx = "≈ " if point.approximate else ""
        text = (
            label if len(label) <= 65 else f"{approx}{point.kind.title()} · see selector for point"
        )
        self._show_pin(point.x, point.y, COLORS["accent"], text)

    def _show_pin(self, x, y, color, text):
        px, py = self.axes.transData.transform((x, y))
        self.marker.set_data([x], [y])
        self.marker.set_color(color)
        self.annotation.xy = (x, y)
        self.annotation.set_text(text)
        right = px > (self.axes.bbox.x0 + self.axes.bbox.x1) / 2
        top = py > (self.axes.bbox.y0 + self.axes.bbox.y1) / 2
        self.annotation.set_position((-10 if right else 10, -12 if top else 10))
        self.annotation.set_ha("right" if right else "left")
        self.annotation.set_va("top" if top else "bottom")
        self.annotation.set_visible(True)
        self._redraw_pin()

    def pin_nearest(self, px, py, radius=12, *, landmarks=True, selected_key=None):
        """Project a click onto a returned polyline, never across separate segments."""
        target = np.array([px, py])
        if landmarks and self._landmarks:
            positions = np.array([(p.x, p.y) for p, _ in self._landmarks])
            distances = np.linalg.norm(self.axes.transData.transform(positions) - target, axis=1)
            index = int(np.argmin(distances))
            if distances[index] <= min(radius, 10):
                self.pin_landmark(index)
                return None
        best = None
        for key, lines in self._artists.items():
            if selected_key is not None and key != selected_key:
                continue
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
            label = (
                "Boundary ≈"
                if key in self._relation_keys and key not in self._parameter_path_keys
                else "≈"
            )
            self._show_pin(x, y, color, f"{label} ({x:.6g}, {y:.6g})")
            return key, x, y
        self._redraw_pin()
        return None

    def trace_at(self, key, x):
        """Follow one sampled curve by x; never interpolate across missing segments."""
        if key in self._relation_keys:
            return None  # Implicit curves need two-dimensional tracking.
        for line in self._artists.get(key, ()):
            xs, ys = line.get_xdata(), line.get_ydata()
            if xs[0] <= x <= xs[-1]:
                y = float(np.interp(x, xs, ys))
                self._show_pin(x, y, line.get_color(), f"≈ ({x:.6g}, {y:.6g})")
                return x, y
        self.clear_pin()
        self._redraw_pin()
        return None

    def _press(self, event):
        if event.button == 1 and event.inaxes is self.axes:
            if self.trace_enabled:
                selected = self.pin_nearest(event.x, event.y, landmarks=False)
                self._trace_key = selected[0] if selected else None
                if self._trace_key is not None:
                    return
            self._drag = (event.x, event.y, self.axes.get_xlim(), self.axes.get_ylim(), False)

    def _move(self, event):
        if self._trace_key is not None:
            if event.inaxes is self.axes and event.xdata is not None:
                if self._trace_key in self._relation_keys:
                    self.pin_nearest(
                        event.x, event.y, landmarks=False, selected_key=self._trace_key
                    )
                else:
                    self.trace_at(self._trace_key, event.xdata)
            return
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
        if self._trace_key is not None:
            self._trace_key = None
            return
        drag, self._drag = self._drag, None
        if drag and not drag[-1] and event.inaxes is self.axes:
            selected = self.pin_nearest(event.x, event.y)
            if selected is not None:
                self.point_pinned.emit(*selected)

    def _scroll(self, event):
        if event.inaxes is self.axes:
            self.zoom(0.8 if event.step > 0 else 1.25, event.xdata, event.ydata)
