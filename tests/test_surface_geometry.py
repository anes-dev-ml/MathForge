import numpy as np
import pytest

from mathforge.engine.surfaces import (
    SURFACE_SIZE,
    SurfaceMesh,
    sample_surface,
)
from mathforge.ui.surface_geometry import (
    clip_surface_faces,
    normalize_surface_vertices,
    quad_wire_edges,
    triangulate_surface,
)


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


@pytest.mark.parametrize(
    ("expression", "bounds", "limits"),
    [
        ("sin(x)*cos(y)", (-5, 5, -3, 7), (-0.3, 0.4)),
        ("1/(x-y)", (-4, 4, -3, 5), (-5, 5)),
        ("(x-y)/(x-y)", (-4, 4, -4, 4), (0.5, 1.5)),
        ("1/(x-0.01)", (-4, 4, -4, 4), (-10, 10)),
        ("tan(x)", (-4, 4, -2, 2), (-3, 3)),
        ("sqrt(9-x^2-y^2)", (-5, 5, -5, 5), (0.5, 2.5)),
        ("log(x)", (-4, 4, -2, 2), (-1, 1)),
        ("1000000000000", (9999.998, 10000, -10000, -9999.998), (1e12 - 1, 1e12)),
        ("999999999999+(x-9999.998)/2", (9999.998, 10000, -10000, -9999.998), (1e12 - 1, 1e12)),
    ],
)
def test_surface_geometry_matches_every_sampled_cell(expression, bounds, limits):
    """Independent grid-coordinate oracle, including clipped quad boundaries."""
    mesh = sample_surface(expression, *bounds)
    vertices, faces = triangulate_surface(mesh)
    xs = np.linspace(*bounds[:2], len(mesh.values[0]))
    ys = np.linspace(*bounds[2:], len(mesh.values))
    triangles = []
    visible_triangles = []
    expected_edges = set()
    for row, cells in enumerate(mesh.cells):
        for col, valid in enumerate(cells):
            if not valid:
                continue
            a, b, c, d = (
                (float(xs[j]), float(ys[i]), mesh.values[i][j])
                for i, j in ((row, col), (row, col + 1), (row + 1, col + 1), (row + 1, col))
            )
            triangles.extend(((a, b, c), (a, c, d)))
            if all(limits[0] <= p[2] <= limits[1] for p in (a, b, c, d)):
                visible_triangles.extend(((a, b, c), (a, c, d)))
                expected_edges.update(
                    tuple(sorted(edge)) for edge in ((a, b), (b, c), (c, d), (d, a))
                )
    np.testing.assert_array_equal(vertices[faces], triangles)
    clipped = clip_surface_faces(vertices, faces, limits)
    np.testing.assert_array_equal(
        vertices[clipped], np.asarray(visible_triangles).reshape(-1, 3, 3)
    )
    actual_edges = {tuple(sorted(map(tuple, edge))) for edge in vertices[quad_wire_edges(clipped)]}
    assert actual_edges == expected_edges
    display = normalize_surface_vertices(vertices, bounds, limits)
    assert np.isfinite(display).all()
    assert np.all(np.abs(display[clipped]) <= [5, 5, 4])
    assert np.unique(display[:, 0]).size > 1
    assert np.unique(display[:, 1]).size > 1


@pytest.mark.parametrize(
    "expression", ["1/(x-y)", "(x-y)/(x-y)", "tan(x)", "log(x)", "sqrt(9-x^2-y^2)"]
)
def test_no_triangle_crosses_analytic_domain_boundary(expression):
    mesh = sample_surface(expression, -4, 4, -4, 4)
    vertices, faces = triangulate_surface(mesh)
    x, y, _ = vertices[faces].transpose(2, 0, 1)
    if "x-y" in expression:
        assert np.all(np.all(x > y, axis=1) | np.all(x < y, axis=1))
    elif expression == "tan(x)":
        for pole in (-np.pi / 2, np.pi / 2):
            assert np.all(np.all(x < pole, axis=1) | np.all(x > pole, axis=1))
    elif expression == "log(x)":
        assert np.all(x > 0)
    else:
        assert np.all(x * x + y * y <= 9)
