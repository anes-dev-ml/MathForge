"""Geometry, domain, transport and persistence oracles for implicit surfaces."""

import json
from dataclasses import asdict, replace

import numpy as np
import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate
from mathforge.application.protocol import (
    PROTOCOL_VERSION,
    ProtocolError,
    decode_request,
    decode_result,
    encode_request,
    encode_result,
)
from mathforge.engine.parsing import InvalidExpression
from mathforge.engine.surface_analysis import surface_section
from mathforge.engine.surfaces import (
    SurfaceScene,
    SurfaceSpec,
    VolumeMesh,
    is_implicit_surface,
    surface_parameter_names,
)
from mathforge.engine.volume_surfaces import sample_volume_surface
from mathforge.storage.codec import decode_saved_request, encode_saved_request
from mathforge.ui.surface_geometry import clip_triangle_faces, triangle_wire_edges

BOUNDS = (-5, 5, -5, 5)
Z = (-5, 5)


@pytest.mark.parametrize(
    ("expression", "euler"),
    [
        ("x^2+y^2+z^2=4", 2),
        ("(x^2+y^2+z^2+3)^2=16*(x^2+y^2)", 0),
    ],
)
def test_closed_manifold_topology(expression, euler):
    mesh = sample_volume_surface(expression, BOUNDS, Z, size=129)
    v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    edges, counts = np.unique(
        np.sort(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1),
        axis=0,
        return_counts=True,
    )
    assert np.all(counts == 2)
    assert len(v) - len(edges) + len(f) == euler
    assert len(v) == len(np.unique(v, axis=0))
    assert np.all(
        np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) > 0
    )


def test_sphere_geometry_and_section():
    mesh = sample_volume_surface("x^2+y^2+z^2=a^2", BOUNDS, Z, size=129, parameters=(20, 10, 0))
    v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    assert np.max(np.abs((v**2).sum(axis=1) - 4)) < 0.04
    normals = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    assert (np.sum(normals * v[f].mean(axis=1), axis=1) > 0).all()
    section = surface_section(mesh, "z", 0)
    assert len(section.segments)
    assert np.allclose(section.segments[:, :, 2], 0)
    assert np.max(np.abs((section.segments[:, :, :2] ** 2).sum(axis=2) - 4)) < 0.06
    clipped = clip_triangle_faces(v, f, (-1, 1))
    assert 0 < len(clipped) < len(f)
    assert np.all(np.abs(v[clipped, 2]) <= 1)
    edges = triangle_wire_edges(clipped)
    assert len(edges) > 0


def test_vertical_plane_exact_grid_and_cylinder():
    mesh = sample_volume_surface("x=0", BOUNDS, Z, size=65)
    assert np.all(np.asarray(mesh.vertices)[:, 0] == 0)
    assert len(mesh.faces) == 2 * (mesh.resolution - 1) ** 2
    cylinder = sample_volume_surface("x^2+y^2=4", BOUNDS, (-2, 3), size=257)
    vertices = np.asarray(cylinder.vertices)
    assert np.min(vertices[:, 2]) == -2
    assert np.max(vertices[:, 2]) == 3
    assert np.max(np.abs((vertices[:, :2] ** 2).sum(axis=1) - 4)) < 0.03


@pytest.mark.parametrize("expr", ["1/x=0", "(x/x)=0", "tan(x)=0.5+tan(x)", "z^2=-1", "x=x"])
def test_no_false_surfaces(expr):
    with pytest.raises(InvalidExpression):
        sample_volume_surface(expr, BOUNDS, Z, size=65)


def test_implicit_type_and_independent_parameters():
    assert not is_implicit_surface("z=x^2+y^2")
    assert not is_implicit_surface("x+y=z")
    assert is_implicit_surface("z^2=x^2+y^2")
    assert is_implicit_surface("x^2+y^2=a^2")
    assert surface_parameter_names("x^2+y^2+z^2=a^2+b*c") == frozenset("abc")
    assert calculate(CalculationRequest("x^2+y^2+z^2<=4", Op.SURFACE)).status != (
        CalculationStatus.APPROXIMATE
    )


def test_transport_and_resource_bounds():
    req = CalculationRequest("x^2+y^2+z^2=4", Op.SURFACE, volume_z=(-3, 3))
    assert decode_request(encode_request(req)) == req
    result = calculate(req)
    assert result.status is CalculationStatus.APPROXIMATE
    assert isinstance(result.surface, VolumeMesh)
    assert decode_result(encode_result(result)) == result
    for bad in (
        replace(result.surface, faces=((0, 0, 1),)),
        replace(result.surface, faces=((0, 1, len(result.surface.vertices)),)),
        replace(result.surface, vertices=((1e10, 0, 0),) + result.surface.vertices[1:]),
        replace(result.surface, resolution=45),
    ):
        raw = {"version": PROTOCOL_VERSION, "result": asdict(replace(result, surface=bad))}
        with pytest.raises(ProtocolError):
            decode_result(json.dumps(raw).encode())
    with pytest.raises(ProtocolError):
        encode_request(replace(req, volume_z=(4, 2)))
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("2", volume_z=(-3, 3)))
    heavy = calculate(
        CalculationRequest("sin(20*x)*sin(20*y)*sin(20*z)=0.1", Op.SURFACE, surface_size=257)
    )
    assert heavy.status != CalculationStatus.APPROXIMATE


@pytest.mark.parametrize("z", [Z, (-3, 7)])
def test_volume_scene_v15_round_trip(z):
    scene = SurfaceScene((SurfaceSpec("x^2+y^2+z^2=4"), SurfaceSpec("1")), BOUNDS, volume_z=z)
    req = CalculationRequest("", Op.SURFACE, surface_scene=scene)
    encoded = encode_saved_request(req)
    assert json.loads(encoded)["document_version"] == 15
    assert decode_saved_request(encoded) == req


def test_equal_world_units_for_implicit_geometry(app):
    from mathforge.ui.surface_axes import build_surface_axes
    from mathforge.ui.surface_canvas import SurfaceCanvas
    from mathforge.ui.surface_geometry import normalize_surface_vertices

    bounds = (-5, 5, -3, 3)
    z = (-2, 2)
    points = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)])
    display = normalize_surface_vertices(points, bounds, z, equal_scale=True)
    np.testing.assert_allclose(np.linalg.norm(display[1:] - display[0], axis=1), 1)
    axes = build_surface_axes(bounds, z, equal_scale=True)
    np.testing.assert_allclose(axes.grid.min(axis=0), [-5, -3, -2])
    np.testing.assert_allclose(axes.grid.max(axis=0), [5, 3, 2])
    mesh = sample_volume_surface("x^2+y^2+z^2=1", bounds, z, size=65)
    canvas = SurfaceCanvas()
    try:
        canvas.set_mesh(mesh)
        canvas.set_z_limits(*z)
        aspect = canvas.axes.get_box_aspect()
        np.testing.assert_allclose(aspect / aspect[0], [1, 0.6, 0.4])
        canvas.zoom(1.1)
        aspect = canvas.axes.get_box_aspect()
        np.testing.assert_allclose(aspect / aspect[0], [1, 0.6, 0.4])
    finally:
        canvas.close()
