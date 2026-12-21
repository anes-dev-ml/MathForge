"""Shared, renderer-independent viewport and polyline interaction math."""

import math

import numpy as np


def bounded_view(bounds, limit, minimum):
    """Clamp finite, increasing bounds without violating the minimum span."""
    lo, hi = bounds
    if not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo:
        return None
    width = min(2 * limit, max(minimum, hi - lo))
    center = (lo + hi) / 2
    lo = max(-limit, min(limit - width, center - width / 2))
    return lo, lo + width


def nearest_on_run(xy, display, target):
    """Return pixel distance and data coordinates on one connected sampled run."""
    if len(xy) == 1:
        return float(np.linalg.norm(display[0] - target)), xy[0]
    delta = display[1:] - display[:-1]
    lengths = np.sum(delta * delta, axis=1)
    t = np.clip(np.sum((target - display[:-1]) * delta, axis=1) / np.maximum(lengths, 1e-30), 0, 1)
    distances = np.linalg.norm(display[:-1] + delta * t[:, None] - target, axis=1)
    i = int(np.argmin(distances))
    return float(distances[i]), xy[i] + (xy[i + 1] - xy[i]) * t[i]


def visible_y_samples(run, x_bounds):
    """Return vertices and clipped boundary crossings from one connected run."""
    left, right = x_bounds
    xs, ys = run[:, 0], run[:, 1]
    values = [ys[(xs >= left) & (xs <= right)]]
    x0, x1 = xs[:-1], xs[1:]
    y0, y1 = ys[:-1], ys[1:]
    # A segment can span the entire visible interval without an interior vertex.
    # Strict inequalities avoid duplicating vertices exactly on a viewport edge.
    for edge in (left, right):
        crosses = ((x0 < edge) & (edge < x1)) | ((x1 < edge) & (edge < x0))
        t = (edge - x0[crosses]) / (x1[crosses] - x0[crosses])
        values.append(y0[crosses] + t * (y1[crosses] - y0[crosses]))
    return np.concatenate(values)


# Coverage margin is deliberately modest: the worker retains its original budgets.
VIEW_MARGIN = 0.25
MIN_BUFFER_HEADROOM = 0.05


def padded_bounds(bounds, limit):
    lo, hi = bounds
    margin = (hi - lo) * VIEW_MARGIN
    return max(-limit, lo - margin), min(limit, hi + margin)


def covers_view(sampled, visible, limit, *, headroom=False):
    """Check coverage and scale, optionally asking for room before the next pan."""
    lo, hi = sampled
    left, right = visible
    span = right - left
    if not lo <= left < right <= hi or hi - lo > 2 * span:
        return False
    if not headroom or sampled == visible:
        return True
    margin = span * MIN_BUFFER_HEADROOM
    return (lo == -limit or left - lo >= margin) and (hi == limit or hi - right >= margin)
