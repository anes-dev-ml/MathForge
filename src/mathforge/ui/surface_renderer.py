"""Renderer-independent operations needed by the 3D surface workspace."""

from typing import Protocol

from PySide6.QtWidgets import QWidget

from mathforge.engine.surfaces import SurfaceMesh


class SurfaceRenderer(Protocol):
    """The workspace owns requests and controls; the renderer owns its scene.

    Backends must honor the mesh's domain mask and world-coordinate Z limits.
    Restyling and changing Z limits must preserve the current camera.
    """

    @property
    def widget(self) -> QWidget: ...

    @property
    def mesh(self) -> SurfaceMesh | None: ...

    def set_mesh(self, mesh: SurfaceMesh, wireframe: bool = False) -> None: ...

    def clear_mesh(self) -> None: ...

    def set_wireframe(self, wireframe: bool) -> None: ...

    def get_z_limits(self) -> tuple[float, float]: ...

    def set_z_limits(self, lower: float, upper: float) -> None: ...

    def fit_z(self) -> None: ...

    def zoom(self, factor: float) -> None: ...

    def reset_camera(self) -> None: ...
