"""Convert sampled mathematical surfaces into indexed triangle meshes."""

import numpy as np

from mathforge.engine.surfaces import SurfaceMesh

def triangulate_surface(
    mesh: SurfaceMesh,
) -> tuple[np.ndarray, np.ndarray]:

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

    points = np.column_stack(
        (x.ravel(), y.ravel(), z.ravel())
    )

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
        raise ValueError(
            "A valid surface cell references a nonfinite vertex."
        )

    return vertices, remapped.reshape(-1, 3).astype(np.uint32)

