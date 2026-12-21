"""Opt-in OpenGL surface preview; the production workspace is unchanged."""

import numpy as np
from pyqtgraph.opengl import GLAxisItem, GLGridItem, GLMeshItem, GLViewWidget
from PySide6.QtGui import QVector3D

from mathforge.engine.surfaces import SurfaceMesh
from mathforge.ui.surface_geometry import normalize_surface_vertices, triangulate_surface
from mathforge.ui.theme import COLORS


class GpuSurfaceCanvas(GLViewWidget):
    """Display a validated mesh without resampling during camera interaction."""

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setMinimumSize(200, 180)
        self.setAccessibleName("GPU surface preview; drag to rotate, scroll to zoom")
        self.setBackgroundColor(COLORS["background"])
        self.mesh: SurfaceMesh | None = None
        self.artist: GLMeshItem | None = None

        grid = GLGridItem()
        grid.setSize(10, 10)
        grid.setSpacing(1, 1)
        grid.translate(0, 0, -4)
        self.addItem(grid)

        axes = GLAxisItem(size=QVector3D(10, 10, 8))
        axes.translate(-5, -5, -4)
        self.addItem(axes)
        self.reset_camera()

    def reset_camera(self):
        self.setCameraPosition(pos=QVector3D(0, 0, 0), distance=18, elevation=27, azimuth=-55)

    def zoom(self, factor: float):
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError("Zoom factor must be finite and positive.")
        self.setCameraPosition(distance=min(36, max(8, self.opts["distance"] / factor)))

    def clear_mesh(self):
        if self.artist is not None:
            self.removeItem(self.artist)
        self.artist = None
        self.mesh = None

    def set_mesh(self, mesh: SurfaceMesh, wireframe: bool = False):
        # Build and validate all geometry before replacing the previous item.
        vertices, faces = triangulate_surface(mesh)
        display = normalize_surface_vertices(vertices, mesh.bounds)
        heights = np.clip((display[:, 2] + 4) / 8, 0, 1)
        # Match the production palette without importing Matplotlib.
        stops = np.array([0, 1 / 3, 2 / 3, 1])
        palette = np.array([[98, 87, 184], [165, 166, 255], [212, 177, 106], [255, 240, 178]]) / 255
        colors = np.column_stack(
            [np.interp(heights, stops, channel) for channel in palette.T] + [np.ones(len(vertices))]
        ).astype(np.float32)
        artist = GLMeshItem(
            vertexes=display,
            faces=faces,
            vertexColors=colors,
            smooth=True,
            computeNormals=False,
            shader=None,
            drawFaces=not wireframe,
            drawEdges=wireframe,
            edgeColor=(212 / 255, 177 / 255, 106 / 255, 1),
            glOptions="opaque",
        )
        self.clear_mesh()
        self.addItem(artist)
        self.artist = artist
        self.mesh = mesh
