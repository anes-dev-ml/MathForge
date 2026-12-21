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
