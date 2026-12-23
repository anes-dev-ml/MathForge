"""Hardware-accelerated OpenGL implementation of the surface renderer contract."""

from dataclasses import dataclass, replace

import numpy as np
from pyqtgraph.opengl import GLLinePlotItem, GLMeshItem, GLViewWidget
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QVector3D
from PySide6.QtWidgets import QWidget

from mathforge.engine.graphing import validate_y_viewport
from mathforge.engine.surfaces import Geometry3D, ParametricMesh, SurfaceMesh
from mathforge.ui.surface_axes import build_surface_axes, paint_axis_labels
from mathforge.ui.surface_geometry import (
    clip_surface_faces,
    clip_triangle_faces,
    fit_surface_z_limits,
    geometry_arrays,
    normalize_surface_vertices,
    quad_wire_edges,
    triangle_wire_edges,
    triangulate_surface,
)
from mathforge.ui.surface_renderer import SurfaceLayer
from mathforge.ui.theme import COLORS


class _SurfaceMeshItem(GLMeshItem):
    """Forward mesh paint errors that PyQtGraph would otherwise log and swallow."""

    def __init__(self, on_failure, **kwargs):
        self._on_failure = on_failure
        super().__init__(**kwargs)

    def paint(self):
        try:
            super().paint()
        except Exception as error:
            self._on_failure(f"OpenGL mesh rendering failed: {error}")


class _SurfaceLineItem(GLLinePlotItem):
    """Report line rendering failures instead of silently dropping the grid or mesh."""

    def __init__(self, on_failure, **kwargs):
        self._on_failure = on_failure
        super().__init__(**kwargs)

    def paint(self):
        try:
            super().paint()
        except Exception as error:
            self._on_failure(f"OpenGL line rendering failed: {error}")


@dataclass
class _GpuLayer:
    layer: SurfaceLayer
    vertices: np.ndarray
    faces: np.ndarray
    limits: tuple[float, float]
    artist: GLMeshItem | GLLinePlotItem | None = None
    wire: GLLinePlotItem | None = None
    has_cells: bool = False
    coordinates: tuple | None = None


class GpuSurfaceCanvas(GLViewWidget):
    """Display a validated mesh without resampling during camera interaction."""

    rendering_failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setMinimumSize(200, 180)
        self.setAccessibleName("GPU surface; drag to rotate, scroll to zoom")
        self.setBackgroundColor(COLORS["background"])
        self._layers: dict[int, _GpuLayer] = {}
        self._axis_bounds = (-5.0, 5.0, -5.0, 5.0)
        self._fit_z = self._z_limits = (-1.0, 1.0)
        self._failed = False
        self._equal_scale = False
        self._context_check = QTimer(self)
        self._context_check.setSingleShot(True)
        self._context_check.timeout.connect(self._check_context)

        self.axis_layout = build_surface_axes(
            self._axis_bounds, self._z_limits, equal_scale=self._equal_scale
        )
        self.grid = _SurfaceLineItem(
            self._report_failure,
            pos=self.axis_layout.grid,
            mode="lines",
            color=QColor(COLORS["border"]),
            glOptions="opaque",
        )
        self.axes_lines = _SurfaceLineItem(
            self._report_failure,
            pos=self.axis_layout.lines,
            mode="lines",
            color=QColor(COLORS["muted"]),
            glOptions="opaque",
        )
        self.addItem(self.grid)
        self.addItem(self.axes_lines)
        self._overlay_segments = np.empty((0, 2, 3))
        self._overlay = _SurfaceLineItem(
            self._report_failure,
            pos=np.empty((0, 3)),
            mode="lines",
            color=QColor("#FFF3AA"),
            width=2,
            glOptions="opaque",
        )
        self._overlay.setDepthValue(2)
        self.addItem(self._overlay)
        self._overlay.setVisible(False)
        self.reset_camera()

    @property
    def widget(self) -> QWidget:
        return self

    def _report_failure(self, reason: str):
        if not self._failed:
            self._failed = True
            self.rendering_failed.emit(reason)

    def showEvent(self, event):
        super().showEvent(event)
        self._context_check.start(250)

    def _check_context(self):
        if self.isVisible() and not self.isValid():
            self._report_failure("A valid OpenGL widget context could not be created.")

    def initializeGL(self):
        try:
            super().initializeGL()
        except Exception as error:
            self._report_failure(f"OpenGL initialization failed: {error}")

    def paintGL(self):
        if self._failed:
            return
        try:
            super().paintGL()
            if not self._failed:
                painter = QPainter(self)
                if not painter.isActive():
                    raise RuntimeError("Could not initialize the axis text overlay.")
                try:
                    paint_axis_labels(
                        painter,
                        self.currentProjection() * self.currentModelView(),
                        QRectF(self.rect()),
                        self.axis_layout.labels,
                    )
                finally:
                    painter.end()
        except Exception as error:
            self._report_failure(f"OpenGL drawing failed: {error}")

    def reset_camera(self):
        self.opts["fov"] = 60
        self.setCameraPosition(pos=QVector3D(0, 0, 0), distance=18, elevation=27, azimuth=-55)

    def zoom(self, factor: float):
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError("Zoom factor must be finite and positive.")
        self.setCameraPosition(distance=min(36, max(8, self.opts["distance"] / factor)))

    def wheelEvent(self, event):
        # Keep wheel and toolbar zoom within the same camera limits. Preserve
        # Ctrl+wheel field-of-view adjustment, but do not allow a singular projection.
        angle = event.angleDelta()
        pixels = event.pixelDelta()
        delta = angle.y() or angle.x() or pixels.y() or pixels.x()
        if delta:
            factor = 0.999 ** max(-2400, min(2400, delta))
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.opts["fov"] = min(90, max(30, self.opts["fov"] * factor))
                self.update()
            else:
                self.zoom(1 / factor)
        event.accept()

    @property
    def _first(self):
        return next(iter(self._layers.values()), None)

    @property
    def mesh(self):
        return self._first.layer.mesh if self._first else None

    @property
    def artist(self):
        return self._first.artist if self._first else None

    @property
    def wire_artist(self):
        return self._first.wire if self._first else None

    @property
    def _vertices(self):
        return self._first.vertices if self._first else None

    @property
    def _faces(self):
        return self._first.faces if self._first else None

    @property
    def _colors(self):
        return self._layer_colors(self._first) if self._first else None

    def _remove(self, state):
        if state.artist is not None:
            self.removeItem(state.artist)
        if state.wire is not None:
            self.removeItem(state.wire)

    def clear_mesh(self):
        self.set_scene(())

    def set_mesh(self, mesh: Geometry3D, wireframe: bool = False):
        self.clear_mesh()
        self.set_scene((SurfaceLayer(0, mesh, wireframe=wireframe),), fit=True)

    def set_scene(self, layers: tuple[SurfaceLayer, ...], *, fit=False):
        bounds = layers[0].mesh.bounds if layers else self._axis_bounds
        if any(layer.mesh.bounds != bounds for layer in layers):
            raise ValueError("All surfaces must share X/Y bounds.")
        if len({layer.key for layer in layers}) != len(layers):
            raise ValueError("Duplicate surface key.")
        updated = {}
        for layer in layers:
            previous = self._layers.get(layer.key)
            if previous is not None and previous.layer.mesh is layer.mesh:
                if (previous.layer.color, previous.layer.opacity) != (layer.color, layer.opacity):
                    previous.coordinates = None
                previous.layer = layer
                updated[layer.key] = previous
            else:
                vertices, faces = (
                    geometry_arrays(layer.mesh)
                    if isinstance(layer.mesh, ParametricMesh)
                    else triangulate_surface(layer.mesh)
                )
                updated[layer.key] = _GpuLayer(
                    layer, vertices, faces, fit_surface_z_limits(vertices)
                )
        for key, old in self._layers.items():
            if updated.get(key) is not old:
                self._remove(old)
        self._layers = updated
        old_axes = (self._axis_bounds, self._z_limits, self._equal_scale)
        self._axis_bounds = bounds
        self._equal_scale = any(not isinstance(layer.mesh, SurfaceMesh) for layer in layers)
        visible = [state.limits for state in updated.values() if state.layer.visible]
        if visible:
            self._fit_z = (min(lo for lo, _ in visible), max(hi for _, hi in visible))
        if fit and visible:
            self._z_limits = self._fit_z
        if old_axes != (self._axis_bounds, self._z_limits, self._equal_scale):
            self._update_axes()
        self._update_geometry()
        self.update()

    def _update_axes(self):
        self.axis_layout = build_surface_axes(
            self._axis_bounds, self._z_limits, equal_scale=self._equal_scale
        )
        self.grid.setData(pos=self.axis_layout.grid)
        self.axes_lines.setData(pos=self.axis_layout.lines)

    @staticmethod
    def _layer_colors(state):
        layer = state.layer
        if layer.color:
            rgb = QColor(layer.color).getRgbF()[:3]
            return np.tile((*rgb, layer.opacity), (len(state.vertices), 1)).astype(np.float32)
        lo, hi = state.limits
        heights = np.clip((state.vertices[:, 2] - lo) / (hi - lo), 0, 1)
        stops = np.array([0, 1 / 3, 2 / 3, 1])
        palette = np.array([[98, 87, 184], [165, 166, 255], [212, 177, 106], [255, 240, 178]]) / 255
        return np.column_stack(
            [np.interp(heights, stops, channel) for channel in palette.T]
            + [np.full(len(state.vertices), layer.opacity)]
        ).astype(np.float32)

    def _update_geometry(self):
        for state in self._layers.values():
            self._update_layer(state)
        self._update_overlay()

    def set_overlay(self, segments):
        self._overlay_segments = np.asarray(segments, dtype=float).reshape(-1, 2, 3)
        self._update_overlay()

    def _update_overlay(self):
        lo, hi = self._z_limits
        segments = self._overlay_segments
        visible = segments[np.all((segments[:, :, 2] >= lo) & (segments[:, :, 2] <= hi), axis=1)]
        if len(visible):
            points = normalize_surface_vertices(
                visible.reshape(-1, 3),
                self._axis_bounds,
                self._z_limits,
                equal_scale=self._equal_scale,
            )
            self._overlay.setData(pos=points)
        self._overlay.setVisible(bool(len(visible)))

    def _update_layer(self, state):
        layer = state.layer
        coordinates = (self._axis_bounds, self._z_limits, self._equal_scale)
        if state.coordinates == coordinates:
            self._apply_style(state)
            return
        state.coordinates = coordinates
        if isinstance(layer.mesh, ParametricMesh) and layer.mesh.kind == "curve":
            self._update_curve(state)
            return
        implicit = not isinstance(layer.mesh, SurfaceMesh)
        clip = clip_triangle_faces if implicit else clip_surface_faces
        visible = clip(state.vertices, state.faces, self._z_limits)
        state.has_cells = bool(len(visible))
        if not state.has_cells:
            self._apply_style(state)
            return
        display = normalize_surface_vertices(
            state.vertices, self._axis_bounds, self._z_limits, equal_scale=self._equal_scale
        )
        data = dict(vertexes=display, faces=visible, vertexColors=self._layer_colors(state))
        edges = triangle_wire_edges(visible) if implicit else quad_wire_edges(visible)
        wire_positions = np.ascontiguousarray(display[edges].reshape(-1, 3))
        color = QColor(layer.color or COLORS["accent"])
        color.setAlphaF(layer.opacity)
        options = "opaque" if layer.opacity == 1 else "translucent"
        if state.artist is None:
            state.artist = _SurfaceMeshItem(
                self._report_failure,
                **data,
                smooth=True,
                computeNormals=False,
                shader=None,
                drawFaces=True,
                drawEdges=False,
                glOptions=options,
            )
            state.wire = _SurfaceLineItem(
                self._report_failure,
                pos=wire_positions,
                mode="lines",
                color=color,
                glOptions=options,
            )
            self.addItem(state.artist)
            self.addItem(state.wire)
        else:
            state.artist.setMeshData(**data)
            state.wire.setData(pos=wire_positions, color=color)
            state.artist.setGLOptions(options)
            state.wire.setGLOptions(options)
        # Draw opaque layers before translucent layers. This is not full depth sorting.
        state.artist.setDepthValue(1 if layer.opacity < 1 else 0)
        state.wire.setDepthValue(1 if layer.opacity < 1 else 0)
        self._apply_style(state)

    def _update_curve(self, state):
        lo, hi = self._z_limits
        heights = state.vertices[state.faces, 2]
        visible = state.faces[np.all((heights >= lo) & (heights <= hi), axis=1)]
        state.has_cells = bool(len(visible))
        if not state.has_cells:
            self._apply_style(state)
            return
        display = normalize_surface_vertices(
            state.vertices, self._axis_bounds, self._z_limits, equal_scale=self._equal_scale
        )
        pos = np.ascontiguousarray(display[visible].reshape(-1, 3))
        color = np.ascontiguousarray(self._layer_colors(state)[visible].reshape(-1, 4))
        options = "opaque" if state.layer.opacity == 1 else "translucent"
        if state.artist is None:
            state.artist = _SurfaceLineItem(
                self._report_failure, pos=pos, color=color, width=2, mode="lines", glOptions=options
            )
            self.addItem(state.artist)
        else:
            state.artist.setData(pos=pos, color=color)
            state.artist.setGLOptions(options)
        state.artist.setDepthValue(1 if state.layer.opacity < 1 else 0)
        self._apply_style(state)

    @staticmethod
    def _apply_style(state):
        if state.artist is not None:
            shown = state.has_cells and state.layer.visible
            if isinstance(state.layer.mesh, ParametricMesh) and state.layer.mesh.kind == "curve":
                state.artist.setVisible(shown)
            else:
                state.artist.setVisible(shown and not state.layer.wireframe)
                state.wire.setVisible(shown and state.layer.wireframe)

    def set_wireframe(self, wireframe: bool):
        if self._first:
            self._first.layer = replace(self._first.layer, wireframe=wireframe)
            self._apply_style(self._first)

    def get_z_limits(self) -> tuple[float, float]:
        return self._z_limits

    def set_z_limits(self, lower: float, upper: float):
        validate_y_viewport(lower, upper)
        if self._z_limits != (lower, upper):
            self._z_limits = (lower, upper)
            self._update_axes()
            self._update_geometry()

    def fit_z(self):
        self.set_z_limits(*self._fit_z)
