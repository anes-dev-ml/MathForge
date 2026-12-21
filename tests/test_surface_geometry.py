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
        -5,
        5,
        -5,
        5,
    )

    vertices, faces = triangulate_surface(mesh)

    assert vertices.shape == (SURFACE_SIZE**2, 3)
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
        -5,
        5,
        -5,
        5,
    )

    vertices, faces = triangulate_surface(mesh)

    valid_cells = sum(sum(row) for row in mesh.cells)

    assert len(faces) == 2 * valid_cells
    assert np.isfinite(vertices).all()
    assert faces.max() < len(vertices)


def test_normalization_preserves_small_offsets_at_large_world_coordinates():
    from mathforge.ui.surface_geometry import normalize_surface_vertices

    vertices = np.array(
        [
            [1e8, -1e8, 1e10],
            [1e8 + 0.01, -1e8 + 0.02, 1e10],
        ]
    )
    original = vertices.copy()
    display = normalize_surface_vertices(vertices, (1e8, 1e8 + 0.01, -1e8, -1e8 + 0.02))

    assert display.dtype == np.float32
    np.testing.assert_allclose(display, [[-5, -5, 0], [5, 5, 0]])
    np.testing.assert_array_equal(vertices, original)


def test_z_clipping_discards_both_triangles_of_partial_cells():
    from mathforge.ui.surface_geometry import clip_surface_faces

    mesh = SurfaceMesh(
        expression="test",
        bounds=(0, 2, 0, 1),
        values=((0.0, 0.0, 2.0), (0.0, 0.0, 0.0)),
        cells=((True, True),),
    )
    vertices, faces = triangulate_surface(mesh)
    clipped = clip_surface_faces(vertices, faces, (0.0, 1.0))
    np.testing.assert_array_equal(clipped, faces[:2])
    assert clip_surface_faces(vertices, faces, (3.0, 4.0)).shape == (0, 3)
    np.testing.assert_array_equal(clip_surface_faces(vertices, faces, (0.0, 2.0)), faces)


def test_quad_wire_edges_omit_triangle_diagonals_and_shared_duplicates():
    from mathforge.ui.surface_geometry import quad_wire_edges

    mesh = SurfaceMesh(
        expression="test",
        bounds=(0, 2, 0, 1),
        values=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        cells=((True, True),),
    )
    _, faces = triangulate_surface(mesh)
    expected = np.array([[0, 1], [0, 3], [1, 2], [1, 4], [2, 5], [3, 4], [4, 5]])
    np.testing.assert_array_equal(quad_wire_edges(faces), expected)
    np.testing.assert_array_equal(quad_wire_edges(faces[:2]), [[0, 1], [0, 3], [1, 4], [3, 4]])
    assert quad_wire_edges(faces[:0]).shape == (0, 2)
