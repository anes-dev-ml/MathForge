import numpy as np

from mathforge.engine.surfaces import (
    SURFACE_SIZE,
    SurfaceMesh,
    sample_surface,
)
from mathforge.ui.surface_geometry import triangulate_surface

def test_full_surface_geometry():
    mesh = sample_surface(
        "sin(x)*cos(y)",
        -5, 5, -5, 5,
    )

    vertices, faces = triangulate_surface(mesh)

    assert vertices.shape == (SURFACE_SIZE ** 2, 3)
    assert faces.shape == (
        2 * (SURFACE_SIZE - 1) ** 2,
        3,
    )

    assert np.isfinite(vertices).all()
    assert faces.max() < len(vertices)


def test_invalid_cells_are_omitted():
    mesh = SurfaceMesh(
        expression="test",
        bounds=(0, 2, 0, 2),
        values=(
            (0.0, 1.0, 2.0),
            (10.0, 11.0, 12.0),
            (20.0, 21.0, None),
        ),
        cells=(
            (True, False),
            (False, False),
        ),
    )

    vertices, faces = triangulate_surface(mesh)

    np.testing.assert_array_equal(
        vertices,
        [
            [0, 0, 0],
            [1, 0, 1],
            [0, 1, 10],
            [1, 1, 11],
        ],
    )

    np.testing.assert_array_equal(
        faces,
        [
            [0, 1, 3],
            [0, 3, 2],
        ],
    )

def test_restricted_surface_domain():
    mesh = sample_surface(
        "sqrt(9-x^2-y^2)",
        -5, 5, -5, 5,
    )

    vertices, faces = triangulate_surface(mesh)

    valid_cells = sum(
        sum(row) for row in mesh.cells
    )

    assert len(faces) == 2 * valid_cells
    assert np.isfinite(vertices).all()
    assert faces.max() < len(vertices)

