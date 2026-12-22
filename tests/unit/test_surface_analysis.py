import numpy as np
import pytest

from mathforge.engine.surface_analysis import probe_surface, surface_intersection, surface_section
from mathforge.engine.surfaces import sample_surface


def mesh(expression):
    return sample_surface(expression, -2, 2, -2, 2)


def test_planar_probe_and_sections():
    surface = mesh("2*x-3*y+1")
    assert probe_surface(surface, 0.13, -0.23) == pytest.approx(1.95)
    assert probe_surface(surface, 3, 1) is None
    for axis, value in (("x", 0.03), ("y", -0.2), ("z", 1)):
        result = surface_section(surface, axis, value)
        assert len(result.segments)
        points = result.segments.reshape(-1, 3)
        np.testing.assert_allclose(points[:, "xyz".index(axis)], value, atol=1e-12)
        np.testing.assert_allclose(
            points[:, 2], 2 * points[:, 0] - 3 * points[:, 1] + 1, atol=1e-12
        )


def test_intersections_and_coincident_surfaces():
    a, b = mesh("x+y"), mesh("0")
    result = surface_intersection(a, b)
    assert len(result.segments)
    np.testing.assert_allclose(result.segments[:, :, 2], 0, atol=1e-12)
    assert not len(surface_intersection(a, mesh("9")).segments)
    coincident = surface_intersection(a, a)
    assert not len(coincident.segments)
    assert coincident.coincident_triangles == 2 * 64**2


def test_unresolved_cells_are_not_bridged():
    surface = mesh("1/x")
    assert probe_surface(surface, 0, 0) is None
    result = surface_section(surface, "y", 0)
    assert len(result.segments)
    assert np.all(result.segments[:, 0, 0] * result.segments[:, 1, 0] > 0)
    assert not len(surface_intersection(surface, mesh("0")).segments)
