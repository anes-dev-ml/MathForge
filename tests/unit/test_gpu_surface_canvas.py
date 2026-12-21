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
        assert len(canvas.items) == baseline + 1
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
        assert len(canvas.items) == baseline + 1
        assert canvas.artist.opts["drawEdges"]
        assert not canvas.artist.opts["drawFaces"]
        canvas.clear_mesh()
        assert len(canvas.items) == baseline
        assert canvas.artist is None and canvas.mesh is None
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
        fitted = canvas.get_z_limits()
        canvas.setCameraPosition(distance=13, elevation=45, azimuth=10)
        canvas.set_z_limits(-0.2, 0.2)
        expected = clip_surface_faces(vertices, faces, (-0.2, 0.2))
        assert 0 < len(expected) < len(faces)
        np.testing.assert_array_equal(initial.opts["meshdata"].faces(), expected)
        canvas.set_wireframe(True)
        assert canvas.artist is initial and canvas.mesh is mesh
        assert initial.opts["drawEdges"] and not initial.opts["drawFaces"]
        assert canvas.get_z_limits() == (-0.2, 0.2)
        assert (canvas.opts["distance"], canvas.opts["elevation"], canvas.opts["azimuth"]) == (
            13,
            45,
            10,
        )
        canvas.set_z_limits(2.0, 3.0)
        assert not initial.visible() and canvas.mesh is mesh
        canvas.fit_z()
        assert initial.visible() and canvas.get_z_limits() == fitted
        np.testing.assert_array_equal(initial.opts["meshdata"].faces(), faces)
    finally:
        canvas.close()
