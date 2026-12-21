"""Graph interaction rendering regressions, independent of GPU availability."""

import numpy as np
from PySide6.QtWidgets import QApplication

from mathforge.ui.graph_canvas import GraphCanvas


def _pixels(canvas):
    return np.asarray(canvas.buffer_rgba()).copy()


def _settle(canvas):
    QApplication.processEvents()
    canvas.grab()


def test_trace_blits_without_redrawing_and_restores_pixels(app):
    canvas = GraphCanvas()
    try:
        canvas.resize(640, 400)
        canvas.set_curve(1, (((-5, -5), (-1, -1)), ((1, 1), (5, 5))), "#A5A6FF")
        canvas.show()
        _settle(canvas)
        clean = _pixels(canvas)
        draws = []
        canvas.mpl_connect("draw_event", lambda event: draws.append(event))
        canvas.trace_at(1, -3)
        first = _pixels(canvas)
        assert not np.array_equal(first, clean)
        canvas.trace_at(1, 3)
        second = _pixels(canvas)
        assert not np.array_equal(second, first)
        assert not draws
        # The fast path must match a full redraw, including label and marker.
        canvas.draw()
        np.testing.assert_array_equal(_pixels(canvas), second)
        draws.clear()
        assert canvas.trace_at(1, 0) is None
        assert not canvas.annotation.get_visible()
        np.testing.assert_array_equal(_pixels(canvas), clean)
        assert not draws
    finally:
        canvas.close()


def test_pin_cache_refreshes_on_scene_view_and_resize(app):
    canvas = GraphCanvas()
    try:
        canvas.resize(640, 400)
        canvas.set_curve(1, (((-5, -5), (5, 5)),), "#A5A6FF")
        canvas.show()
        _settle(canvas)
        old_background = canvas._pin_background
        canvas.trace_at(1, 2)
        canvas.recolor(1, "#6ED6A0")
        canvas.trace_at(1, 2)
        # A pending redraw must not restore the previous curve color.
        assert canvas._pin_background is old_background
        _settle(canvas)
        assert canvas._pin_background is not old_background
        assert canvas.marker.get_color() == "#6ED6A0"
        fast_pixels = _pixels(canvas)
        canvas.draw()
        np.testing.assert_array_equal(_pixels(canvas), fast_pixels)
        old_background = canvas._pin_background
        canvas.set_view((-4, 4), (-3, 3))
        _settle(canvas)
        assert not canvas.annotation.get_visible()
        assert canvas._pin_background is not old_background
        canvas.trace_at(1, 1)
        old_background = canvas._pin_background
        canvas.resize(800, 500)
        _settle(canvas)
        assert canvas._pin_background is not old_background
        assert not canvas.annotation.get_visible()
        clean = _pixels(canvas)
        canvas.trace_at(1, 1)
        assert not np.array_equal(_pixels(canvas), clean)
        canvas.remove_curve(1)
        _settle(canvas)
        assert not canvas.annotation.get_visible()
        assert 1 not in canvas._artists
    finally:
        canvas.close()


def test_pan_changes_spine_position_only_when_zero_leaves_view(app, monkeypatch):
    canvas = GraphCanvas()
    try:
        calls = []
        for name in ("left", "bottom"):
            spine = canvas.axes.spines[name]
            original = spine.set_position

            def tracked(position, name=name, original=original):
                calls.append((name, position))
                original(position)

            monkeypatch.setattr(spine, "set_position", tracked)
        canvas.set_view((-5, 5), (-3, 3))
        canvas.set_view((-4, 6), (-3, 3))
        assert calls == []
        canvas.set_view((1, 5), (-3, 3))
        canvas.set_view((2, 6), (-3, 3))
        assert calls == [("left", ("outward", 0))]
        canvas.set_view((-4, 4), (1, 3))
        assert calls[1:] == [("left", ("data", 0)), ("bottom", ("outward", 0))]
    finally:
        canvas.close()


def test_fit_y_uses_clipped_visible_segments_without_joining_gaps(app):
    canvas = GraphCanvas()
    try:
        canvas.set_curve(1, (((-10, -10), (10, 10)),), "#A5A6FF")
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
