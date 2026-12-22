"""Matplotlib implementation of the surface renderer contract."""

from dataclasses import dataclass, replace

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection
from PySide6.QtWidgets import QWidget

from mathforge.engine.graphing import validate_y_viewport
from mathforge.engine.surfaces import Geometry3D, ParametricMesh, SurfaceMesh
from mathforge.ui.surface_geometry import fit_surface_z_limits, geometry_arrays
from mathforge.ui.surface_renderer import SurfaceLayer
from mathforge.ui.theme import COLORS


@dataclass
class _RasterLayer:
    layer: SurfaceLayer
    artist: Poly3DCollection | Line3DCollection
    faces: np.ndarray
    colors: np.ndarray
    limits: tuple[float, float]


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
        self._layers: dict[int, _RasterLayer] = {}
        self._overlay = None
        self._zoom = 1.0
        self._fit_z = (-1.0, 1.0)
        self._equal_scale = False
        self.mpl_connect("scroll_event", lambda e: self.zoom(1.12 if e.step > 0 else 1 / 1.12))
        self.reset_camera()

    @property
    def widget(self) -> QWidget:
        return self

    def reset_camera(self):
        self._zoom = 1.0
        self.axes.view_init(elev=27, azim=-55)
        self._apply_aspect()
        self.draw_idle()

    def zoom(self, factor):
        self._zoom = min(1.8, max(0.5, self._zoom * factor))
        self._apply_aspect()
        self.draw_idle()

    def _apply_aspect(self):
        aspect = (1, 1, 0.8)
        if self._equal_scale:
            aspect = tuple(
                hi - lo
                for lo, hi in (self.axes.get_xlim(), self.axes.get_ylim(), self.axes.get_zlim())
            )
        self.axes.set_box_aspect(aspect, zoom=self._zoom)

    @property
    def _first(self):
        return next(iter(self._layers.values()), None)

    @property
    def mesh(self):
        return self._first.layer.mesh if self._first else None

    @property
    def artist(self):
        return self._first.artist if self._first else None

    def clear_mesh(self):
        self.set_scene(())

    def set_mesh(self, mesh: Geometry3D, wireframe: bool = False):
        self.clear_mesh()
        self.set_scene((SurfaceLayer(0, mesh, wireframe=wireframe),), fit=True)

    def _create_layer(self, layer):
        vertices, triangles = geometry_arrays(layer.mesh)
        curve = isinstance(layer.mesh, ParametricMesh) and layer.mesh.kind == "curve"
        if not isinstance(layer.mesh, SurfaceMesh):
            faces = vertices[triangles]
        else:
            pairs = triangles.reshape(-1, 2, 3)
            faces = vertices[np.column_stack((pairs[:, 0, :], pairs[:, 1, 2]))]
        lo, hi = fit_surface_z_limits(vertices)
        colors = self.palette((faces[:, :, 2].mean(axis=1) - lo) / (hi - lo))
        artist = (
            Line3DCollection(faces, linewidths=2, axlim_clip=True)
            if curve
            else Poly3DCollection(faces, linewidths=0.35, axlim_clip=True)
        )
        self.axes.add_collection3d(artist)
        return _RasterLayer(layer, artist, faces, colors, (lo, hi))

    def set_scene(self, layers: tuple[SurfaceLayer, ...], *, fit=False):
        if layers and any(layer.mesh.bounds != layers[0].mesh.bounds for layer in layers):
            raise ValueError("All surfaces must share X/Y bounds.")
        if len({layer.key for layer in layers}) != len(layers):
            raise ValueError("Duplicate surface key.")
        updated = {}
        for layer in layers:
            previous = self._layers.get(layer.key)
            if previous is not None and previous.layer.mesh is layer.mesh:
                changed = previous.layer != layer
                previous.layer = layer
                updated[layer.key] = previous
                if changed:
                    self._apply_style(previous)
            else:
                state = self._create_layer(layer)
                self._apply_style(state)
                updated[layer.key] = state
        for key, previous in self._layers.items():
            if updated.get(key) is not previous:
                previous.artist.remove()
        self._layers = updated
        self._equal_scale = any(not isinstance(layer.mesh, SurfaceMesh) for layer in layers)
        if layers:
            x0, x1, y0, y1 = layers[0].mesh.bounds
            self.axes.set_xlim(x0, x1)
            self.axes.set_ylim(y0, y1)
        visible = [state.limits for state in updated.values() if state.layer.visible]
        if visible:
            self._fit_z = (min(lo for lo, _ in visible), max(hi for _, hi in visible))
            if fit:
                self.axes.set_zlim(*self._fit_z)
        self._apply_aspect()
        self.draw_idle()

    @staticmethod
    def _apply_style(state):
        layer = state.layer
        artist = state.artist
        artist.set_visible(layer.visible)
        if isinstance(layer.mesh, ParametricMesh) and layer.mesh.kind == "curve":
            colors = (
                np.tile(to_rgba(layer.color), (len(state.faces), 1))
                if layer.color
                else state.colors.copy()
            )
            colors[:, 3] = layer.opacity
            artist.set_color(colors)
        elif layer.wireframe:
            artist.set_facecolor((0, 0, 0, 0))
            artist.set_edgecolor(to_rgba(layer.color or COLORS["accent"], layer.opacity))
        else:
            colors = (
                np.tile(to_rgba(layer.color), (len(state.faces), 1))
                if layer.color
                else state.colors.copy()
            )
            colors[:, 3] = layer.opacity
            artist.set_facecolor(colors)
            artist.set_edgecolor((0.08, 0.09, 0.12, 0.35 * layer.opacity))

    def set_overlay(self, segments):
        if not len(segments):
            if self._overlay is not None:
                self._overlay.remove()
                self._overlay = None
                self.draw_idle()
            return
        if self._overlay is None:
            self._overlay = Line3DCollection(
                segments, colors="#FFF3AA", linewidths=2, axlim_clip=True
            )
            self.axes.add_collection3d(self._overlay, autolim=False)
        else:
            self._overlay.set_segments(segments)
        self.draw_idle()

    def set_wireframe(self, wireframe: bool) -> None:
        if self._first:
            self._first.layer = replace(self._first.layer, wireframe=wireframe)
            self._apply_style(self._first)
            self.draw_idle()

    def get_z_limits(self) -> tuple[float, float]:
        lo, hi = self.axes.get_zlim()
        return float(lo), float(hi)

    def set_z_limits(self, lower: float, upper: float) -> None:
        validate_y_viewport(lower, upper)
        self.axes.set_zlim(lower, upper)
        self._apply_aspect()
        self.draw_idle()

    def fit_z(self):
        self.set_z_limits(*self._fit_z)
