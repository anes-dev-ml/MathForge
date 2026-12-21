"""Verify the workspace is independent of Matplotlib's axes and artists."""

import numpy as np
from PySide6.QtWidgets import QPushButton, QWidget

from mathforge.application.calculator import calculate
from mathforge.engine.surfaces import sample_surface
from mathforge.ui.surface_canvas import SurfaceCanvas
from mathforge.ui.surface_workspace import SurfaceWorkspace


class RecordingRenderer:
    """An ordinary widget plus the renderer contract, with no Matplotlib axes."""

    def __init__(self):
        self.widget = QWidget()
        self.mesh = None
        self.z_limits = (-1.0, 1.0)
        self.events = []

    def set_mesh(self, mesh, wireframe=False):
        self.mesh = mesh
        self.events.append(("mesh", wireframe))
        self.z_limits = (-3.0, 3.0)

    def clear_mesh(self):
        self.mesh = None
        self.events.append(("clear",))

    def set_wireframe(self, wireframe):
        self.events.append(("style", wireframe))

    def get_z_limits(self):
        return self.z_limits

    def set_z_limits(self, lower, upper):
        self.z_limits = (lower, upper)
        self.events.append(("z", lower, upper))

    def fit_z(self):
        self.z_limits = (-3.0, 3.0)
        self.events.append(("fit",))

    def zoom(self, factor):
        self.events.append(("zoom", factor))

    def reset_camera(self):
        self.events.append(("reset",))


def test_workspace_routes_controls_through_renderer_contract(app):
    renderer = RecordingRenderer()
    workspace = SurfaceWorkspace(renderer=renderer)
    requests = []
    workspace.requested.connect(requests.append)
    try:
        assert workspace.canvas is renderer
        assert renderer.widget.parent() is workspace
        workspace.plot()
        assert len(requests) == 1
        workspace.finish(calculate(requests[0]))
        assert renderer.mesh is not None
        assert renderer.events[-1] == ("mesh", False)
        assert (workspace.z_min.value(), workspace.z_max.value()) == (-3, 3)

        workspace.z_min.setValue(0)
        workspace.z_max.setValue(2)
        workspace._apply_z()
        assert renderer.events[-1] == ("z", 0, 2)
        workspace.style.setCurrentText("Wireframe")
        assert renderer.events[-1] == ("style", True)
        assert renderer.z_limits == (0, 2)
        assert sum(event[0] == "mesh" for event in renderer.events) == 1

        workspace.z_min.setValue(3)
        workspace._apply_z()
        assert renderer.z_limits == (0, 2)
        workspace._fit_z()
        assert renderer.events[-1] == ("fit",)
        assert (workspace.z_min.value(), workspace.z_max.value()) == (-3, 3)

        buttons = {button.text(): button for button in workspace.findChildren(QPushButton)}
        buttons["+"].click()
        buttons["−"].click()
        buttons["Reset camera"].click()
        assert renderer.events[-3:] == [("zoom", 1.12), ("zoom", 1 / 1.12), ("reset",)]
        workspace.expression.setText("x+y")
        assert renderer.mesh is None
        assert renderer.events[-1] == ("clear",)
    finally:
        workspace.close()


def test_matplotlib_restyle_retains_artist_camera_and_world_z_limits(app):
    canvas = SurfaceCanvas()
    try:
        mesh = sample_surface("sqrt(9-x^2-y^2)", -5, 5, -5, 5)
        canvas.set_mesh(mesh)
        canvas.set_z_limits(0.0, 2.0)
        canvas.axes.view_init(elev=48, azim=17)
        canvas.zoom(1.2)
        artist = canvas.artist
        canvas.set_wireframe(True)
        canvas.draw()
        assert canvas.artist is artist
        assert canvas.mesh is mesh
        assert canvas.get_z_limits() == (0, 2)
        assert (canvas.axes.elev, canvas.axes.azim, canvas._zoom) == (48, 17, 1.2)
        assert np.allclose(artist.get_facecolor()[:, 3], 0)

        canvas.set_wireframe(False)
        canvas.draw()
        assert canvas.artist is artist
        assert canvas.get_z_limits() == (0, 2)
        assert np.allclose(artist.get_facecolor()[:, 3], 1)
        canvas.clear_mesh()
        canvas.set_wireframe(True)
        assert canvas.artist is None and canvas.mesh is None
    finally:
        canvas.close()


def test_workspace_default_ignores_optional_gpu_and_missing_import_falls_back(app, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "mathforge.ui.gpu_surface_canvas", None)
    default = SurfaceWorkspace()
    experimental = SurfaceWorkspace(prefer_gpu=True)
    try:
        assert isinstance(default.canvas, SurfaceCanvas)
        assert default.renderer_status.isHidden()
        assert isinstance(experimental.canvas, SurfaceCanvas)
        assert "GPU unavailable" in experimental.renderer_status.text()
    finally:
        default.close()
        experimental.close()


def test_workspace_gpu_failure_preserves_surface_limits_and_worker_request(app):
    import pytest

    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

    workspace = SurfaceWorkspace(prefer_gpu=True)
    requests = []
    workspace.requested.connect(requests.append)
    try:
        gpu = workspace.canvas
        assert isinstance(gpu, GpuSurfaceCanvas)
        assert workspace._gpu_active
        workspace.plot()
        workspace.finish(calculate(requests[0]))
        mesh = gpu.mesh
        workspace.style.setCurrentText("Wireframe")
        workspace.z_min.setValue(-0.5)
        workspace.z_max.setValue(0.5)
        workspace._apply_z()
        gpu._report_failure("Simulated OpenGL failure")
        app.processEvents()
        assert isinstance(workspace.canvas, SurfaceCanvas)
        assert workspace.canvas.mesh is mesh
        assert workspace.canvas.get_z_limits() == (-0.5, 0.5)
        assert "Simulated OpenGL failure" in workspace.renderer_status.text()
        assert not workspace._gpu_active
        assert len(requests) == 1
        # A stale duplicate notification cannot replace the fallback again.
        fallback = workspace.canvas
        workspace._fallback_to_matplotlib("Duplicate error")
        assert workspace.canvas is fallback
        workspace.plot()
        workspace.finish(calculate(requests[1]))
        assert workspace.canvas.mesh is not None
    finally:
        workspace.close()


def test_workspace_gpu_failure_during_pending_calculation(app):
    import pytest

    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

    workspace = SurfaceWorkspace(prefer_gpu=True)
    requests = []
    workspace.requested.connect(requests.append)
    try:
        workspace.plot()
        gpu = workspace.canvas
        assert isinstance(gpu, GpuSurfaceCanvas)
        assert workspace._busy
        gpu._report_failure("Context unavailable")
        app.processEvents()
        assert isinstance(workspace.canvas, SurfaceCanvas)
        assert workspace._busy
        workspace.finish(calculate(requests[0]))
        assert workspace.canvas.mesh is not None and not workspace._busy
        assert len(requests) == 1
    finally:
        workspace.close()
