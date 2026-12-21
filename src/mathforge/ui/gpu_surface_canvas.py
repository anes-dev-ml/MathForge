"""Experimental OpenGL implementation of the surface renderer contract."""

import numpy as np
from pyqtgraph.opengl import GLLinePlotItem, GLMeshItem, GLViewWidget
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QVector3D
from PySide6.QtWidgets import QWidget

from mathforge.engine.graphing import validate_y_viewport
from mathforge.engine.surfaces import SurfaceMesh
from mathforge.ui.surface_axes import build_surface_axes, paint_axis_labels
from mathforge.ui.surface_geometry import (
    clip_surface_faces,
    fit_surface_z_limits,
    normalize_surface_vertices,
    quad_wire_edges,
    triangulate_surface,
)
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


class GpuSurfaceCanvas(GLViewWidget):
    """Display a validated mesh without resampling during camera interaction."""

    rendering_failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setMinimumSize(200, 180)
        self.setAccessibleName("GPU surface; drag to rotate, scroll to zoom")
        self.setBackgroundColor(COLORS["background"])
        self.mesh: SurfaceMesh | None = None
        self.artist: GLMeshItem | None = None
        self.wire_artist: GLLinePlotItem | None = None
        self._axis_bounds = (-5.0, 5.0, -5.0, 5.0)
        self._vertices = self._faces = self._colors = None
        self._fit_z = self._z_limits = (-1.0, 1.0)
        self._wireframe = False
        self._has_cells = False
        self._failed = False
        self._context_check = QTimer(self)
        self._context_check.setSingleShot(True)
        self._context_check.timeout.connect(self._check_context)

        self.axis_layout = build_surface_axes(self._axis_bounds, self._z_limits)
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

    def clear_mesh(self):
        if self.artist is not None:
            self.removeItem(self.artist)
        if self.wire_artist is not None:
            self.removeItem(self.wire_artist)
        self.artist = None
        self.wire_artist = None
        self.mesh = None
        self._vertices = self._faces = self._colors = None
        self._has_cells = False

    def set_mesh(self, mesh: SurfaceMesh, wireframe: bool = False):
        # Build and validate geometry before replacing the previous item.
        vertices, faces = triangulate_surface(mesh)
        fit_z = fit_surface_z_limits(vertices)
        heights = np.clip((vertices[:, 2] - fit_z[0]) / (fit_z[1] - fit_z[0]), 0, 1)
        stops = np.array([0, 1 / 3, 2 / 3, 1])
        palette = np.array([[98, 87, 184], [165, 166, 255], [212, 177, 106], [255, 240, 178]]) / 255
        colors = np.column_stack(
            [np.interp(heights, stops, channel) for channel in palette.T] + [np.ones(len(vertices))]
        ).astype(np.float32)
        self.clear_mesh()
        self.mesh = mesh
        self._vertices, self._faces, self._colors = vertices, faces, colors
        self._fit_z = self._z_limits = fit_z
        self._wireframe = wireframe
        self._axis_bounds = mesh.bounds
        self._update_axes()
        self._update_geometry()

    def _update_axes(self):
        self.axis_layout = build_surface_axes(self._axis_bounds, self._z_limits)
        self.grid.setData(pos=self.axis_layout.grid)
        self.axes_lines.setData(pos=self.axis_layout.lines)

    def _update_geometry(self):
        if self.mesh is None:
            return
        visible = clip_surface_faces(self._vertices, self._faces, self._z_limits)
        self._has_cells = bool(len(visible))
        if not self._has_cells:
            self._apply_style()
            return
        display = normalize_surface_vertices(self._vertices, self.mesh.bounds, self._z_limits)
        data = dict(vertexes=display, faces=visible, vertexColors=self._colors)
        edges = quad_wire_edges(visible)
        wire_positions = np.ascontiguousarray(display[edges].reshape(-1, 3))
        if self.artist is None:
            self.artist = _SurfaceMeshItem(
                self._report_failure,
                **data,
                smooth=True,
                computeNormals=False,
                shader=None,
                drawFaces=True,
                drawEdges=False,
                glOptions="opaque",
            )
            self.wire_artist = _SurfaceLineItem(
                self._report_failure,
                pos=wire_positions,
                mode="lines",
                color=QColor(COLORS["accent"]),
                glOptions="opaque",
            )
            self.addItem(self.artist)
            self.addItem(self.wire_artist)
        else:
            self.artist.setMeshData(**data)
            self.wire_artist.setData(pos=wire_positions)
        self._apply_style()

    def _apply_style(self):
        if self.artist is not None:
            self.artist.setVisible(self._has_cells and not self._wireframe)
            self.wire_artist.setVisible(self._has_cells and self._wireframe)

    def set_wireframe(self, wireframe: bool):
        if self._wireframe == wireframe:
            return
        self._wireframe = wireframe
        self._apply_style()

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
