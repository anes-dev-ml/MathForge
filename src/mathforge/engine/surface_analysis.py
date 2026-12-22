"""Bounded analysis of the rendered piecewise-linear surface, not analytic roots."""

from dataclasses import dataclass

import numpy as np

from mathforge.engine.surfaces import ParametricMesh, SurfaceMesh, VolumeMesh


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


def surface_section(
    mesh: SurfaceMesh | VolumeMesh | ParametricMesh, axis: str, value: float
) -> SurfaceLines:
    """Intersect valid triangles with x, y or z = value."""
    if axis not in ("x", "y", "z") or not np.isfinite(value):
        raise ValueError("Choose a finite section coordinate.")
    if isinstance(mesh, ParametricMesh):
        if mesh.kind == "curve":
            raise ValueError("Spatial curves have point crossings, not section curves.")
        triangles = np.asarray(mesh.vertices)[np.asarray(mesh.elements)]
    elif isinstance(mesh, VolumeMesh):
        triangles = np.asarray(mesh.vertices)[np.asarray(mesh.faces)]
    else:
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


def differential_overlay(data, mode, bounds, z_limits):
    """Local tangent patch and scaled vectors in world coordinates."""
    x0, x1, y0, y1 = bounds
    z0, z1 = z_limits
    origin = np.array([data.x, data.y, data.z], dtype=float)
    lower, upper = np.array([x0, y0, z0]), np.array([x1, y1, z1])
    span = upper - lower
    if not np.all((origin >= lower) & (origin <= upper)):
        return np.empty((0, 2, 3))
    if mode == "Tangent plane":
        # Shrink the patch for steep slopes; no misleading extrapolation.
        half = span[:2] * 0.12
        height = abs(data.dx) * half[0] + abs(data.dy) * half[1]
        if height > span[2] * 0.22:
            half *= span[2] * 0.22 / height
        xa, xb = max(x0, data.x - half[0]), min(x1, data.x + half[0])
        ya, yb = max(y0, data.y - half[1]), min(y1, data.y + half[1])

        def point(x, y):
            return (x, y, data.z + data.dx * (x - data.x) + data.dy * (y - data.y))

        lines = [(point(x, ya), point(x, yb)) for x in np.linspace(xa, xb, 5)]
        lines += [(point(xa, y), point(xb, y)) for y in np.linspace(ya, yb, 5)]
        return np.array(lines)
    if mode == "Gradient":
        direction = np.array([data.dx, data.dy, 0.0])
    elif mode == "Normal":
        direction = np.array([-data.dx, -data.dy, 1.0])
    else:
        return np.empty((0, 2, 3))
    display = direction / span
    length = np.linalg.norm(display)
    if length == 0:
        return np.empty((0, 2, 3))
    unit = display / length
    direction = unit * span
    # Clip the arrow length to the plot box, keeping its direction.
    room = [
        ((upper[i] - origin[i]) if d > 0 else (lower[i] - origin[i])) / d
        for i, d in enumerate(direction)
        if d != 0
    ]
    length = min(0.22, *room)
    if length <= 0:
        return np.empty((0, 2, 3))
    tip = origin + length * direction
    side = np.cross(unit, [0, 0, 1])
    if np.linalg.norm(side) < 1e-8:
        side = np.cross(unit, [1, 0, 0])
    side /= np.linalg.norm(side)
    back = tip - length * 0.23 * direction
    fins = length * 0.1 * side * span
    return np.array([(origin, tip), (tip, back + fins), (tip, back - fins)])


def geometry_measure(mesh: SurfaceMesh | VolumeMesh | ParametricMesh) -> float:
    """Numerical length or area of the resolved, displayed-domain sample."""
    if isinstance(mesh, ParametricMesh):
        points = np.asarray(mesh.vertices)[np.asarray(mesh.elements)]
        if mesh.kind == "curve":
            return float(np.linalg.norm(points[:, 1] - points[:, 0], axis=1).sum())
    elif isinstance(mesh, VolumeMesh):
        points = np.asarray(mesh.vertices)[np.asarray(mesh.faces)]
    else:
        points, _ = _triangles(mesh, np.asarray(mesh.cells))
    return float(
        np.linalg.norm(
            np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]), axis=1
        ).sum()
        / 2
    )


def curve_plane_crossings(mesh: ParametricMesh, axis: str, value: float):
    """Return deduplicated sampled crossing points and coincident segment count."""
    if mesh.kind != "curve" or axis not in ("x", "y", "z") or not np.isfinite(value):
        raise ValueError("Choose a curve and a finite plane coordinate.")
    points = np.asarray(mesh.vertices)[np.asarray(mesh.elements)]
    levels = points[:, :, "xyz".index(axis)] - value
    a, b = levels.T
    coincident = (a == 0) & (b == 0)
    crossing = ((a <= 0) & (b >= 0) | (a >= 0) & (b <= 0)) & ~coincident
    a, b = a[crossing], b[crossing]
    lines = points[crossing]
    ratio = a / (a - b)
    crossings = lines[:, 0] + ratio[:, None] * (lines[:, 1] - lines[:, 0])
    # Exact endpoint crossings must be counted once; near contacts remain approximate.
    crossings[ratio == 1] = lines[ratio == 1, 1]
    return np.unique(crossings, axis=0), int(coincident.sum())
