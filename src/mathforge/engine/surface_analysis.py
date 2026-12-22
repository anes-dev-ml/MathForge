"""Bounded analysis of the rendered piecewise-linear surface, not analytic roots."""

from dataclasses import dataclass

import numpy as np

from mathforge.engine.surfaces import SurfaceMesh


@dataclass(frozen=True)
class SurfaceLines:
    segments: np.ndarray
    coincident_triangles: int = 0


def probe_surface(mesh: SurfaceMesh, x: float, y: float) -> float | None:
    """Interpolate the displayed triangle; do not bridge unresolved cells."""
    x0, x1, y0, y1 = mesh.bounds
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return None
    n = len(mesh.values) - 1
    u, v = (x - x0) * n / (x1 - x0), (y - y0) * n / (y1 - y0)
    col, row = min(n - 1, int(u)), min(n - 1, int(v))
    # A boundary point may belong to a valid neighboring cell.
    for j in (row, row - 1):
        for i in (col, col - 1):
            if not (0 <= i < n and 0 <= j < n and mesh.cells[j][i]):
                continue
            a, b = u - i, v - j
            if not (0 <= a <= 1 and 0 <= b <= 1):
                continue
            z00, z10 = mesh.values[j][i : i + 2]
            z01, z11 = mesh.values[j + 1][i : i + 2]
            if a >= b:
                return (1 - a) * z00 + (a - b) * z10 + b * z11
            return (1 - b) * z00 + (b - a) * z01 + a * z11
    return None


def _triangles(mesh, mask):
    n = len(mesh.values)
    x0, x1, y0, y1 = mesh.bounds
    x, y = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    points = np.stack((x, y, np.asarray(mesh.values, dtype=float)), axis=-1)
    r, c = np.nonzero(mask)
    a, b, d, e = r * n + c, r * n + c + 1, (r + 1) * n + c, (r + 1) * n + c + 1
    indices = np.stack((a, b, e, a, e, d), axis=1).reshape(-1, 3)
    return points.reshape(-1, 3)[indices], indices


def _zero_lines(triangles, values):
    # A triangle intersects a plane in at most one line segment. Pick the
    # longest pair of edge crossings (duplicates at exact vertices collapse).
    coincident = np.all(values == 0, axis=1)
    candidates = (~coincident) & (values.min(axis=1) <= 0) & (values.max(axis=1) >= 0)
    points = triangles[candidates]
    val = values[candidates]
    if not len(points):
        return SurfaceLines(np.empty((0, 2, 3)), int(coincident.sum()))
    crossings = []
    valid = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        va, vb = val[:, a], val[:, b]
        crossing = ((va <= 0) & (vb >= 0) | (va >= 0) & (vb <= 0)) & (va != vb)
        t = np.divide(va, va - vb, out=np.zeros_like(va), where=crossing)
        crossings.append(points[:, a] + t[:, None] * (points[:, b] - points[:, a]))
        valid.append(crossing)
    pairs = ((0, 1), (1, 2), (2, 0))
    distances = np.stack(
        [
            np.where(valid[a] & valid[b], np.linalg.norm(crossings[a] - crossings[b], axis=1), -1)
            for a, b in pairs
        ],
        axis=1,
    )
    best = distances.argmax(axis=1)
    lines = np.concatenate(
        [
            np.stack((crossings[a], crossings[b]), axis=1)[(best == i) & (distances[:, i] > 0)]
            for i, (a, b) in enumerate(pairs)
        ]
    )
    return SurfaceLines(lines, int(coincident.sum()))


def surface_section(mesh: SurfaceMesh, axis: str, value: float) -> SurfaceLines:
    """Intersect valid triangles with x, y or z = value."""
    if axis not in ("x", "y", "z") or not np.isfinite(value):
        raise ValueError("Choose a finite section coordinate.")
    triangles, _ = _triangles(mesh, np.asarray(mesh.cells))
    return _zero_lines(triangles, triangles[:, :, "xyz".index(axis)] - value)


def surface_intersection(first: SurfaceMesh, second: SurfaceMesh) -> SurfaceLines:
    """Find intersections of two explicit meshes sampled on the same grid."""
    if first.bounds != second.bounds or len(first.values) != len(second.values):
        raise ValueError("Surfaces must share bounds and resolution.")
    mask = np.asarray(first.cells) & np.asarray(second.cells)
    triangles, indices = _triangles(first, mask)
    other = np.asarray(second.values, dtype=float).ravel()[indices]
    return _zero_lines(triangles, triangles[:, :, 2] - other)
