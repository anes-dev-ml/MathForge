"""Matplotlib implementation of the surface renderer contract."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from PySide6.QtWidgets import QWidget

from mathforge.engine.graphing import MAX_Y, validate_y_viewport
from mathforge.engine.surfaces import SurfaceMesh
from mathforge.ui.theme import COLORS


class SurfaceCanvas(FigureCanvasQTAgg):
    def __init__(self):
        figure = Figure(facecolor=COLORS["background"])
        super().__init__(figure)
        self.setMinimumSize(200, 180)
        self.setAccessibleName("3D surface; drag to rotate, scroll to zoom")
        figure.subplots_adjust(left=0.02, right=0.98, bottom=0.03, top=0.98)
        self.axes = figure.add_subplot(projection="3d")
        self.axes.set_facecolor(COLORS["background"])
        self.axes.tick_params(colors=COLORS["muted"], labelsize=8)
        for axis, label in zip(
            (self.axes.xaxis, self.axes.yaxis, self.axes.zaxis), "xyz", strict=True
        ):
            axis.set_label_text(label, color=COLORS["text"])
            axis.set_pane_color((0.10, 0.12, 0.16, 0.7))
        self.palette = LinearSegmentedColormap.from_list(
            "forge", ["#6257B8", "#A5A6FF", "#D4B16A", "#FFF0B2"]
        )
        self.mesh = None
        self.artist = None
        self._face_colors = None
        self._zoom = 1.0
        self._fit_z = (-1.0, 1.0)
        self.mpl_connect("scroll_event", lambda e: self.zoom(1.12 if e.step > 0 else 1 / 1.12))
        self.reset_camera()

    @property
    def widget(self) -> QWidget:
        return self

    def reset_camera(self):
        self._zoom = 1.0
        self.axes.view_init(elev=27, azim=-55)
        self.axes.set_box_aspect((1, 1, 0.8), zoom=self._zoom)
        self.draw_idle()

    def zoom(self, factor):
        self._zoom = min(1.8, max(0.5, self._zoom * factor))
        self.axes.set_box_aspect((1, 1, 0.8), zoom=self._zoom)
        self.draw_idle()

    def clear_mesh(self):
        if self.artist is not None:
            self.artist.remove()
            self.artist = None
        self.mesh = None
        self._face_colors = None
        self.draw_idle()

    def set_mesh(self, mesh: SurfaceMesh, wireframe: bool = False):
        self.clear_mesh()
        self.mesh = mesh
        x0, x1, y0, y1 = mesh.bounds
        z = np.array(mesh.values, dtype=float)
        ny, nx = z.shape
        x, y = np.meshgrid(np.linspace(x0, x1, nx), np.linspace(y0, y1, ny))
        points = np.stack((x, y, z), axis=-1)
        faces = np.stack(
            (points[:-1, :-1], points[:-1, 1:], points[1:, 1:], points[1:, :-1]), axis=2
        )[np.array(mesh.cells)]
        heights = faces[:, :, 2]
        lo, hi = float(heights.min()), float(heights.max())
        if hi - lo < 0.001:
            center = (lo + hi) / 2
            lo, hi = max(-MAX_Y, center - 1), min(MAX_Y, center + 1)
        self._fit_z = (lo, hi)
        self.artist = Poly3DCollection(faces, linewidths=0.35, axlim_clip=True)
        self._face_colors = self.palette((heights.mean(axis=1) - lo) / (hi - lo))
        self.set_wireframe(wireframe)
        self.axes.add_collection3d(self.artist)
        self.axes.set_xlim(x0, x1)
        self.axes.set_ylim(y0, y1)
        self.fit_z()

    def set_wireframe(self, wireframe: bool) -> None:
        """Restyle the current artist without rebuilding its geometry or viewport."""
        if self.artist is None:
            return
        if wireframe:
            self.artist.set_facecolor((0, 0, 0, 0))
            self.artist.set_edgecolor(COLORS["accent"])
        else:
            self.artist.set_facecolor(self._face_colors)
            self.artist.set_edgecolor((0.08, 0.09, 0.12, 0.35))
        self.draw_idle()

    def get_z_limits(self) -> tuple[float, float]:
        lo, hi = self.axes.get_zlim()
        return float(lo), float(hi)

    def set_z_limits(self, lower: float, upper: float) -> None:
        validate_y_viewport(lower, upper)
        self.axes.set_zlim(lower, upper)
        self.draw_idle()

    def fit_z(self):
        self.set_z_limits(*self._fit_z)
