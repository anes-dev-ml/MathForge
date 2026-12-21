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
