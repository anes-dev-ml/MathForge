"""Exercise mesh ownership without requiring a real OpenGL context."""

import numpy as np
import pytest

from mathforge.engine.surfaces import sample_surface
from mathforge.ui.surface_geometry import triangulate_surface


def test_gpu_surface_lifecycle(app):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

    canvas = GpuSurfaceCanvas()
    mesh = sample_surface("sqrt(9-x^2-y^2)", -5, 5, -5, 5)
    vertices, faces = triangulate_surface(mesh)
    baseline = len(canvas.items)
    try:
        canvas.set_mesh(mesh)
        artist = canvas.artist
        assert canvas.mesh is mesh
        assert len(canvas.items) == baseline + 2
        data = artist.opts["meshdata"]
        np.testing.assert_array_equal(data.faces(), faces)
        assert data.vertexes().shape == vertices.shape
        assert np.isfinite(data.vertexes()).all()
        canvas.zoom(1.12)
        assert canvas.artist is artist
        assert canvas.opts["distance"] < 18
        canvas.reset_camera()
        assert canvas.opts["distance"] == 18
        canvas.set_mesh(mesh, wireframe=True)
        assert artist not in canvas.items
        assert len(canvas.items) == baseline + 2
        assert not canvas.artist.visible()
        assert canvas.wire_artist.visible()
        assert not canvas.artist.opts["drawEdges"]
        canvas.clear_mesh()
        assert len(canvas.items) == baseline
        assert canvas.artist is None and canvas.mesh is None
        assert canvas.wire_artist is None
    finally:
        canvas.close()


def test_gpu_z_limit_and_style_preserve_mesh_and_camera(app):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas
    from mathforge.ui.surface_geometry import clip_surface_faces

    canvas = GpuSurfaceCanvas()
    mesh = sample_surface("sin(x)*cos(y)", -5, 5, -5, 5)
    vertices, faces = triangulate_surface(mesh)
    try:
        canvas.set_mesh(mesh)
        initial = canvas.artist
        wire = canvas.wire_artist
        initial_layout = canvas.axis_layout
        fitted = canvas.get_z_limits()
        canvas.setCameraPosition(distance=13, elevation=45, azimuth=10)
        assert canvas.axis_layout is initial_layout
        canvas.set_z_limits(-0.2, 0.2)
        assert canvas.axis_layout is not initial_layout
        assert {"-0.2", "0.2"} <= {label.text for label in canvas.axis_layout.labels}
        expected = clip_surface_faces(vertices, faces, (-0.2, 0.2))
        assert 0 < len(expected) < len(faces)
        np.testing.assert_array_equal(initial.opts["meshdata"].faces(), expected)
        canvas.set_wireframe(True)
        assert canvas.artist is initial and canvas.mesh is mesh
        assert not initial.visible()
        assert canvas.wire_artist is wire and wire.visible()
        from mathforge.ui.surface_geometry import normalize_surface_vertices, quad_wire_edges

        display = normalize_surface_vertices(vertices, mesh.bounds, (-0.2, 0.2))
        np.testing.assert_array_equal(wire.pos, display[quad_wire_edges(expected)].reshape(-1, 3))
        assert canvas.get_z_limits() == (-0.2, 0.2)
        assert (canvas.opts["distance"], canvas.opts["elevation"], canvas.opts["azimuth"]) == (
            13,
            45,
            10,
        )
        canvas.set_z_limits(2.0, 3.0)
        assert not initial.visible() and not wire.visible() and canvas.mesh is mesh
        canvas.fit_z()
        assert wire.visible() and canvas.get_z_limits() == fitted
        canvas.set_wireframe(False)
        assert initial.visible() and not wire.visible()
        np.testing.assert_array_equal(initial.opts["meshdata"].faces(), faces)
    finally:
        canvas.close()


def test_gpu_wheel_zoom_limits_and_reset(app):
    pytest.importorskip("pyqtgraph.opengl")
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

    canvas = GpuSurfaceCanvas()

    def wheel(delta, modifiers=Qt.KeyboardModifier.NoModifier, *, pixels=False):
        event = QWheelEvent(
            QPointF(),
            QPointF(),
            QPoint(0, delta if pixels else 0),
            QPoint(0, 0 if pixels else delta),
            Qt.MouseButton.NoButton,
            modifiers,
            Qt.ScrollPhase.ScrollUpdate,
            False,
        )
        canvas.wheelEvent(event)
        assert event.isAccepted()

    try:
        wheel(120)
        assert 8 < canvas.opts["distance"] < 18
        wheel(120, pixels=True)
        assert canvas.opts["distance"] < 16
        wheel(100000)
        assert canvas.opts["distance"] == 8
        wheel(-100000)
        assert canvas.opts["distance"] == 36
        wheel(100000, Qt.KeyboardModifier.ControlModifier)
        assert canvas.opts["fov"] == 30
        wheel(-100000, Qt.KeyboardModifier.ControlModifier)
        assert canvas.opts["fov"] == 90
        assert canvas.opts["distance"] == 36
        canvas.reset_camera()
        assert canvas.opts["fov"] == 60
        assert canvas.opts["distance"] == 18
    finally:
        canvas.close()


def test_gpu_repeated_plot_clip_style_and_clear(app, monkeypatch):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui import gpu_surface_canvas

    canvas = gpu_surface_canvas.GpuSurfaceCanvas()
    meshes = [
        sample_surface(expression, -5, 5, -5, 5)
        for expression in ("sin(x)*cos(y)", "sqrt(9-x^2-y^2)", "1/(x-y)", "10^12")
    ]
    calls = []

    def tracked(mesh):
        calls.append(mesh)
        return triangulate_surface(mesh)

    monkeypatch.setattr(gpu_surface_canvas, "triangulate_surface", tracked)
    base = tuple(canvas.items)
    try:
        for index in range(24):
            mesh = meshes[index % len(meshes)]
            previous = canvas.artist
            canvas.set_mesh(mesh)
            assert previous not in canvas.items
            artist, wire = canvas.artist, canvas.wire_artist
            assert len(canvas.items) == len(base) + 2
            fitted = canvas.get_z_limits()
            original_faces = artist.opts["meshdata"].faces().copy()
            canvas.setCameraPosition(distance=14, elevation=40, azimuth=index)
            canvas.set_z_limits(-1e12, -1e12 + 1)
            assert not artist.visible() and not wire.visible()
            canvas.set_wireframe(True)
            canvas.fit_z()
            assert canvas.artist is artist and canvas.wire_artist is wire
            assert not artist.visible() and wire.visible()
            np.testing.assert_array_equal(artist.opts["meshdata"].faces(), original_faces)
            assert np.isfinite(wire.pos).all()
            assert canvas.get_z_limits() == fitted
            assert canvas.mesh is mesh
            assert (canvas.opts["distance"], canvas.opts["elevation"], canvas.opts["azimuth"]) == (
                14,
                40,
                index,
            )
            canvas.set_wireframe(False)
            assert artist.visible() and not wire.visible()
            if index % 3 == 0:
                canvas.clear_mesh()
                assert tuple(canvas.items) == base
                assert canvas.mesh is canvas.artist is canvas.wire_artist is None
                assert canvas._vertices is canvas._faces is canvas._colors is None
            assert len(calls) == index + 1
    finally:
        canvas.close()


def test_gpu_multi_surface_common_z_and_cached_geometry(app, monkeypatch):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui import gpu_surface_canvas
    from mathforge.ui.surface_geometry import normalize_surface_vertices
    from mathforge.ui.surface_renderer import SurfaceLayer

    canvas = gpu_surface_canvas.GpuSurfaceCanvas()
    first = sample_surface("x+y", -5, 5, -5, 5)
    second = sample_surface("4", -5, 5, -5, 5)
    calls = []

    def tracked(mesh):
        calls.append(mesh)
        return triangulate_surface(mesh)

    monkeypatch.setattr(gpu_surface_canvas, "triangulate_surface", tracked)
    baseline = len(canvas.items)
    try:
        a = SurfaceLayer(1, first, "#D7B46A")
        b = SurfaceLayer(2, second, "#66C7DF", opacity=0.5)
        canvas.set_scene((a, b), fit=True)
        assert len(canvas.items) == baseline + 4
        assert canvas.get_z_limits() == (-10, 10)
        artist = canvas.artist
        state = canvas._layers[2]
        expected = normalize_surface_vertices(state.vertices, second.bounds, (-10, 10))
        np.testing.assert_allclose(state.artist.opts["meshdata"].vertexes(), expected)
        canvas.setCameraPosition(distance=13, elevation=48, azimuth=15)
        canvas.set_scene((a, SurfaceLayer(2, second, "#66C7DF", visible=False)))
        assert canvas.artist is artist and not state.artist.visible()
        assert len(calls) == 2
        canvas.set_scene((a,))
        assert canvas.artist is artist and len(canvas.items) == baseline + 2
        assert canvas.opts["distance"] == 13
        assert canvas.get_z_limits() == (-10, 10)
        canvas.clear_mesh()
        assert len(canvas.items) == baseline
    finally:
        canvas.close()


def test_gpu_analysis_overlay_keeps_camera_and_clips_by_z(app):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.engine.surface_analysis import surface_section
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

    canvas = GpuSurfaceCanvas()
    mesh = sample_surface("x+y", -2, 2, -2, 2)
    try:
        canvas.set_mesh(mesh)
        artist = canvas.artist
        canvas.setCameraPosition(distance=13, elevation=40, azimuth=10)
        lines = surface_section(mesh, "z", 0).segments
        canvas.set_overlay(lines)
        assert canvas._overlay.visible()
        assert canvas.artist is artist
        canvas.set_z_limits(1, 2)
        assert not canvas._overlay.visible()
        canvas.fit_z()
        assert canvas._overlay.visible()
        assert canvas.opts["distance"] == 13
        canvas.set_overlay(np.empty((0, 2, 3)))
        assert not canvas._overlay.visible()
    finally:
        canvas.close()


def test_gpu_mixed_triangle_and_quad_scene(app):
    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.engine.volume_surfaces import sample_volume_surface
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas
    from mathforge.ui.surface_geometry import clip_triangle_faces, normalize_surface_vertices
    from mathforge.ui.surface_renderer import SurfaceLayer

    canvas = GpuSurfaceCanvas()
    implicit = sample_volume_surface("x^2+y^2+z^2=4", (-5, 5, -5, 5), (-5, 5), size=65)
    explicit = sample_surface("0", -5, 5, -5, 5)
    try:
        canvas.set_scene((SurfaceLayer(1, implicit), SurfaceLayer(2, explicit)), fit=True)
        v, f = triangulate_surface(implicit)
        artist = canvas.artist
        np.testing.assert_array_equal(artist.opts["meshdata"].faces(), f)
        np.testing.assert_allclose(
            artist.opts["meshdata"].vertexes(),
            normalize_surface_vertices(v, implicit.bounds, canvas.get_z_limits(), equal_scale=True),
        )
        canvas.set_z_limits(-1, 1)
        np.testing.assert_array_equal(
            artist.opts["meshdata"].faces(), clip_triangle_faces(v, f, (-1, 1))
        )
        canvas.set_wireframe(True)
        assert canvas.wire_artist.visible() and not artist.visible()
        canvas.fit_z()
        assert canvas.artist is artist
    finally:
        canvas.close()
