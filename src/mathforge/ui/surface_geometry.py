"""Convert sampled mathematical surfaces into indexed triangle meshes."""

import numpy as np

from mathforge.engine.graphing import MAX_Y, validate_y_viewport
from mathforge.engine.surfaces import Geometry3D, ParametricMesh, SurfaceMesh, VolumeMesh


def triangulate_surface(
    mesh: SurfaceMesh | VolumeMesh,
) -> tuple[np.ndarray, np.ndarray]:
    if isinstance(mesh, VolumeMesh):
        return np.asarray(mesh.vertices, dtype=np.float64), np.asarray(mesh.faces, dtype=np.uint32)
    z = np.asarray(mesh.values, dtype=np.float64)
    cells = np.asarray(mesh.cells, dtype=bool)

    if z.ndim != 2:
        raise ValueError("Expected a two-dimensional surface grid.")

    ny, nx = z.shape

    if nx < 2 or ny < 2 or cells.shape != (ny - 1, nx - 1):
        raise ValueError("Invalid surface grid shape.")

    x0, x1, y0, y1 = mesh.bounds

    x, y = np.meshgrid(
        np.linspace(x0, x1, nx),
        np.linspace(y0, y1, ny),
    )

    points = np.column_stack((x.ravel(), y.ravel(), z.ravel()))

    rows, cols = np.nonzero(cells)

    if rows.size == 0:
        raise ValueError("Surface contains no valid cells.")

    a = rows * nx + cols
    b = a + 1
    c = a + nx + 1
    d = a + nx

    faces = np.stack(
        (a, b, c, a, c, d),
        axis=1,
    ).reshape(-1, 3)

    used, remapped = np.unique(
        faces.ravel(),
        return_inverse=True,
    )

    vertices = points[used]

    if not np.isfinite(vertices).all():
        raise ValueError("A valid surface cell references a nonfinite vertex.")

    return vertices, remapped.reshape(-1, 3).astype(np.uint32)


def geometry_arrays(mesh: Geometry3D) -> tuple[np.ndarray, np.ndarray]:
    if isinstance(mesh, ParametricMesh):
        return np.asarray(mesh.vertices, dtype=np.float64), np.asarray(
            mesh.elements, dtype=np.uint32
        )
    return triangulate_surface(mesh)


def fit_surface_z_limits(vertices: np.ndarray) -> tuple[float, float]:
    """Match the Matplotlib surface's fitted world-coordinate Z range."""
    lo, hi = float(vertices[:, 2].min()), float(vertices[:, 2].max())
    if hi - lo < 0.001:
        center = (lo + hi) / 2
        lo, hi = max(-MAX_Y, center - 1), min(MAX_Y, center + 1)
    return lo, hi


def clip_surface_faces(
    vertices: np.ndarray, faces: np.ndarray, limits: tuple[float, float]
) -> np.ndarray:
    """Hide entire quad cells with any corner outside the world Z limits.

    The adapter emits two consecutive triangles per valid cell. Keep or
    discard both together, matching the production Matplotlib clipping rule.
    """
    lower, upper = limits
    validate_y_viewport(lower, upper)
    pairs = faces.reshape(-1, 2, 3)
    heights = vertices[pairs, 2]
    visible = np.all((heights >= lower) & (heights <= upper), axis=(1, 2))
    return np.ascontiguousarray(pairs[visible].reshape(-1, 3))


def surface_display_spans(bounds, z_limits, *, equal_scale=False):
    if not equal_scale:
        return np.array((10.0, 10.0, 8.0))
    x0, x1, y0, y1 = bounds
    z0, z1 = z_limits
    spans = np.array((x1 - x0, y1 - y0, z1 - z0), dtype=float)
    return 10 * spans / spans.max()


def normalize_surface_vertices(
    vertices: np.ndarray,
    bounds: tuple[float, float, float, float],
    z_limits: tuple[float, float] | None = None,
    *,
    equal_scale=False,
) -> np.ndarray:
    """Map world coordinates to a 10 × 10 × 8 display box.

    Subtract the world origin in float64 before converting to GPU float32.
    The source geometry remains unchanged.
    """
    x0, x1, y0, y1 = bounds
    z0, z1 = z_limits if z_limits is not None else fit_surface_z_limits(vertices)
    validate_y_viewport(z0, z1)
    lower = np.array([x0, y0, z0], dtype=np.float64)
    spans = np.array([x1 - x0, y1 - y0, z1 - z0], dtype=np.float64)
    if not np.isfinite(spans).all() or np.any(spans <= 0):
        raise ValueError("Surface bounds must be finite and increasing.")
    display_spans = surface_display_spans(bounds, (z0, z1), equal_scale=equal_scale)
    normalized = ((vertices - lower) / spans - 0.5) * display_spans
    return np.ascontiguousarray(normalized, dtype=np.float32)


def quad_wire_edges(faces: np.ndarray) -> np.ndarray:
    """Return deduplicated original cell edges, omitting triangulation diagonals."""
    pairs = faces.reshape(-1, 2, 3)
    a, b, c = pairs[:, 0].T
    d = pairs[:, 1, 2]
    edges = np.stack((a, b, b, c, c, d, d, a), axis=1).reshape(-1, 2)
    return np.ascontiguousarray(np.unique(np.sort(edges, axis=1), axis=0), dtype=np.uint32)


def clip_triangle_faces(vertices, faces, limits):
    """Keep triangles wholly inside the display Z range."""
    lower, upper = limits
    validate_y_viewport(lower, upper)
    heights = vertices[faces, 2]
    return np.ascontiguousarray(faces[np.all((heights >= lower) & (heights <= upper), axis=1)])


def triangle_wire_edges(faces):
    edges = faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    return np.ascontiguousarray(np.unique(np.sort(edges, axis=1), axis=0), dtype=np.uint32)
