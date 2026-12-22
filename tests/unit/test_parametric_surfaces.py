"""Parametric mathematical oracles, geometry transport and scene persistence."""

import json
from dataclasses import asdict, replace

import numpy as np
import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate
from mathforge.application.protocol import (
    PROTOCOL_VERSION,
    ProtocolError,
    decode_result,
    encode_result,
)
from mathforge.engine.parametric_surfaces import sample_parametric_geometry
from mathforge.engine.parsing import InvalidExpression
from mathforge.engine.surface_analysis import (
    curve_plane_crossings,
    geometry_measure,
    surface_section,
)
from mathforge.engine.surfaces import (
    ParametricMesh,
    SurfaceScene,
    SurfaceSpec,
    parametric_kind,
    surface_parameter_names,
)
from mathforge.storage.codec import decode_saved_request, encode_saved_request

BOUNDS = (-5, 5, -5, 5)
TORUS = "param((2+cos(v))*cos(u),(2+cos(v))*sin(u),sin(v),0,2*pi,0,2*pi)"
HELIX = "curve(cos(t),sin(t),t/2,0,4*pi)"
MOBIUS = "param((2+v*cos(u/2))*cos(u),(2+v*cos(u/2))*sin(u),v*sin(u/2),0,2*pi,-1,1)"


@pytest.mark.parametrize("source", [TORUS, MOBIUS])
def test_surface_sampling(source):
    mesh = sample_parametric_geometry(source, BOUNDS, size=257)
    assert mesh.kind == "param" and mesh.resolution == 129
    v, f = np.array(mesh.vertices), np.array(mesh.elements)
    assert v.shape == (129**2, 3)
    assert f.shape == (2 * 128**2, 3)
    assert np.isfinite(v).all()
    if source == TORUS:
        np.testing.assert_allclose((np.linalg.norm(v[:, :2], axis=1) - 2) ** 2 + v[:, 2] ** 2, 1)
        assert geometry_measure(mesh) == pytest.approx(8 * np.pi**2, rel=0.002)
        section = surface_section(mesh, "z", 0)
        assert len(section.segments)


def test_curve_coordinates_length_crossings():
    mesh = sample_parametric_geometry(HELIX, BOUNDS, size=129)
    assert mesh.kind == "curve" and mesh.resolution == 513
    v = np.asarray(mesh.vertices)
    np.testing.assert_allclose(np.linalg.norm(v[:, :2], axis=1), 1)
    assert v[-1, 2] == pytest.approx(2 * np.pi)
    assert geometry_measure(mesh) == pytest.approx(4 * np.pi * np.sqrt(1.25), rel=0.001)
    points, coincident = curve_plane_crossings(mesh, "z", np.pi)
    assert len(points) == 1 and coincident == 0
    np.testing.assert_allclose(points, [[1, 0, np.pi]], atol=1e-10)


def test_asymptote_and_xy_clipping():
    curve = sample_parametric_geometry("curve(t,1/t,0,-2,2)", BOUNDS, size=65)
    lines = np.asarray(curve.vertices)[np.asarray(curve.elements)]
    assert np.all(lines[:, 0, 0] * lines[:, 1, 0] > 0)
    assert np.all(np.abs(lines[:, :, 1]) <= 5)
    surface = sample_parametric_geometry("param(u,v,1/u,-2,2,-1,1)", BOUNDS, size=65)
    points = np.asarray(surface.vertices)[np.asarray(surface.elements)]
    assert np.all((points[:, :, 0] > 0).all(axis=1) | (points[:, :, 0] < 0).all(axis=1))


@pytest.mark.parametrize(
    "source",
    [
        "curve(t,t,0,1,0)",
        "curve(t,t,0,0,a)",
        "curve(t,t,0,0,1/0)",
        "curve(t,v,0,0,1)",
        "param(u,v,z,0,1,0,1)",
        "curve(t,t,0,-10001,1)",
        "curve(1,1,1,0,1)",
        "param(u,0,0,0,1,0,1)",
        "curve(t,t,0,0,1,2)",
        "curve(t,t,0,0,1)garbage",
    ],
)
def test_invalid_geometry(source):
    with pytest.raises(InvalidExpression):
        sample_parametric_geometry(source, BOUNDS, size=65)


def test_parameters_and_separate_domains():
    assert parametric_kind(HELIX) == "curve"
    assert surface_parameter_names("curve(a*cos(t),b*sin(t),c*t,0,2*pi)") == frozenset("abc")
    m = sample_parametric_geometry(
        "curve(a*cos(t),b*sin(t),c*t,0,pi)", BOUNDS, size=65, parameters=(20, 30, 10)
    )
    v = np.asarray(m.vertices)
    assert v[0, 0] == 2 and v[-1, 2] == pytest.approx(np.pi)
    assert max(v[:, 1]) == pytest.approx(3)


@pytest.mark.parametrize("expression", [HELIX, TORUS])
def test_geometry_worker_protocol(expression):
    request = CalculationRequest(expression, Op.SURFACE, surface_size=65)
    result = calculate(request)
    assert result.status is CalculationStatus.APPROXIMATE
    mesh = result.surface
    assert isinstance(mesh, ParametricMesh)
    assert decode_result(encode_result(result)) == result
    for bad in (
        replace(mesh, elements=((0, 0),)),
        replace(mesh, elements=((0, 1, len(mesh.vertices)),)),
        replace(mesh, resolution=12),
        replace(mesh, vertices=((1e15, 0, 0),) + mesh.vertices[1:]),
    ):
        raw = {"version": PROTOCOL_VERSION, "result": asdict(replace(result, surface=bad))}
        with pytest.raises(ProtocolError):
            decode_result(json.dumps(raw).encode())


def test_v16_scene_and_existing_versions():
    scene = SurfaceScene((SurfaceSpec(HELIX), SurfaceSpec(TORUS), SurfaceSpec("1")), BOUNDS)
    request = CalculationRequest("", Op.SURFACE, surface_scene=scene)
    encoded = encode_saved_request(request)
    assert json.loads(encoded)["document_version"] == 16
    assert decode_saved_request(encoded) == request


def test_parametric_raster_mixed_scene(app):
    from mathforge.engine.surfaces import sample_surface
    from mathforge.ui.surface_canvas import SurfaceCanvas
    from mathforge.ui.surface_renderer import SurfaceLayer

    canvas = SurfaceCanvas()
    curve = sample_parametric_geometry(HELIX, BOUNDS, size=65)
    surface = sample_parametric_geometry(TORUS, BOUNDS, size=65)
    explicit = sample_surface("1", *BOUNDS)
    layers = (SurfaceLayer(1, curve), SurfaceLayer(2, surface), SurfaceLayer(3, explicit))
    try:
        canvas.set_scene(layers, fit=True)
        artist = canvas.artist
        assert canvas._equal_scale and len(canvas._layers) == 3
        canvas.set_scene((replace(layers[0], opacity=0.5, color="#E88B95"), *layers[1:]))
        assert canvas.artist is artist
        canvas.set_z_limits(0, 1)
        canvas.draw()
        canvas.clear_mesh()
        assert not canvas._layers
    finally:
        canvas.close()


def test_parametric_gpu_mixed_scene(app):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas
    from mathforge.ui.surface_renderer import SurfaceLayer

    canvas = GpuSurfaceCanvas()
    curve = sample_parametric_geometry(HELIX, BOUNDS, size=65)
    surface = sample_parametric_geometry(TORUS, BOUNDS, size=65)
    layers = (SurfaceLayer(1, curve), SurfaceLayer(2, surface))
    try:
        canvas.set_scene(layers, fit=True)
        artist = canvas.artist
        assert len(artist.pos) == 2 * len(curve.elements)
        assert canvas._equal_scale
        canvas.set_z_limits(0, 1)
        assert 0 < len(artist.pos) < 2 * len(curve.elements)
        canvas.set_scene((replace(layers[0], wireframe=True, opacity=0.5), layers[1]))
        assert canvas.artist is artist and artist.visible()
        canvas.set_scene((replace(layers[0], visible=False), layers[1]))
        assert not artist.visible()
        canvas.clear_mesh()
        assert not canvas._layers
    finally:
        canvas.close()
