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

    def set_scene(self, layers, *, fit=False):
        self.layers = layers
        self.mesh = layers[0].mesh if layers else None
        self.events.append(("scene", layers, fit))
        if fit:
            self.z_limits = (-3.0, 3.0)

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
        assert renderer.events[-1][0] == "scene"
        assert not renderer.layers[0].wireframe
        assert (workspace.z_min.value(), workspace.z_max.value()) == (-3, 3)

        workspace.z_min.setValue(0)
        workspace.z_max.setValue(2)
        workspace._apply_z()
        assert renderer.events[-1] == ("z", 0, 2)
        workspace.style.setCurrentText("Wireframe")
        assert renderer.events[-1][0] == "scene"
        assert renderer.layers[0].wireframe
        assert renderer.z_limits == (0, 2)
        assert renderer.layers[0].mesh is renderer.mesh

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
        assert renderer.events[-1] == ("scene", (), False)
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


def test_gpu_driver_initialization_failure_uses_compatibility_renderer(app, monkeypatch):
    import pytest

    pytest.importorskip("pyqtgraph.opengl")
    from mathforge.ui import gpu_surface_canvas

    def fail():
        raise AttributeError("Driver could not resolve OpenGL function")

    monkeypatch.setattr(gpu_surface_canvas, "GpuSurfaceCanvas", fail)
    workspace = SurfaceWorkspace(prefer_gpu=True)
    try:
        assert isinstance(workspace.canvas, SurfaceCanvas)
        assert "GPU unavailable" in workspace.renderer_status.text()
        assert "Driver could not resolve" in workspace.renderer_status.toolTip()
        assert not workspace._gpu_active
    finally:
        workspace.close()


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
        assert "Simulated OpenGL failure" in workspace.renderer_status.toolTip()
        assert not workspace._gpu_active
        assert len(requests) == 1
        # A stale duplicate notification cannot replace the fallback again.
        fallback = workspace.canvas
        workspace._fallback_to_matplotlib("Duplicate error")
        assert workspace.canvas is fallback
        workspace.expression.setText("x+y")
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


def test_multi_surface_scene_world_coordinates_and_retained_artists(app):
    from mathforge.ui.surface_renderer import SurfaceLayer

    canvas = SurfaceCanvas()
    a = sample_surface("x+y", -5, 5, -5, 5)
    b = sample_surface("4", -5, 5, -5, 5)
    try:
        first, second = SurfaceLayer(1, a, "#D7B46A"), SurfaceLayer(2, b, "#66C7DF")
        canvas.set_scene((first, second), fit=True)
        assert len(canvas.axes.collections) == 2
        assert canvas.get_z_limits() == (-10, 10)
        artist = canvas.artist
        canvas.axes.view_init(elev=40, azim=12)
        canvas.set_z_limits(-2, 6)
        canvas.set_scene((first, SurfaceLayer(2, b, "#66C7DF", visible=False)))
        assert canvas.artist is artist and not canvas._layers[2].artist.get_visible()
        assert canvas.get_z_limits() == (-2, 6)
        assert (canvas.axes.elev, canvas.axes.azim) == (40, 12)
        canvas.set_scene((first,))
        assert len(canvas.axes.collections) == 1 and canvas.artist is artist
        canvas.clear_mesh()
        assert len(canvas.axes.collections) == 0
    finally:
        canvas.close()


def test_workspace_multi_surface_queue_errors_cache_and_cancel(app):
    workspace = SurfaceWorkspace()
    requests = []
    workspace.requested.connect(requests.append)
    try:
        first = workspace.rows[0]
        first.expression.setText("x^2+y^2")
        second = workspace.add_row("4")
        invalid = workspace.add_row("x^y")
        workspace.plot()
        assert workspace._busy and len(requests) == 1
        workspace.finish(calculate(requests[0]))
        assert len(requests) == 2 and workspace._busy
        workspace.finish(calculate(requests[1]))
        assert len(requests) == 3 and workspace._busy
        workspace.finish(calculate(requests[2]))
        assert not workspace._busy
        assert first.mesh and second.mesh and invalid.mesh is None
        assert "constant" in invalid.note.text()
        artist = workspace.canvas.artist
        first_mesh = first.mesh
        second.expression.setText("3")
        assert first.mesh is first_mesh and workspace.canvas.artist is artist
        workspace.plot()
        assert len(requests) == 4
        workspace.mark_cancelled()
        workspace.finish(calculate(requests[3]))
        assert not workspace._busy and len(requests) == 4
        assert first.mesh is first_mesh and second.mesh is None
        workspace.remove_row(invalid)
        workspace.plot()
        workspace.finish(calculate(requests[4]))
        assert workspace.canvas.artist is artist and second.mesh
        workspace.remove_row(second)
        assert len(workspace.canvas._layers) == 1
        workspace.bounds[0].setValue(-3)
        assert first.mesh is None
        assert not workspace.canvas._layers
    finally:
        workspace.close()


def test_gpu_fallback_preserves_all_scene_layers(app):
    import pytest

    pytest.importorskip("pyqtgraph.opengl")
    workspace = SurfaceWorkspace(prefer_gpu=True)
    requests = []
    workspace.requested.connect(requests.append)
    try:
        second = workspace.add_row("4")
        second.opacity.setCurrentIndex(2)
        workspace.plot()
        workspace.finish(calculate(requests[0]))
        workspace.finish(calculate(requests[1]))
        second.visible_surface.setChecked(False)
        workspace.canvas.set_z_limits(-0.5, 5)
        workspace.canvas._report_failure("Simulated scene failure")
        app.processEvents()
        assert isinstance(workspace.canvas, SurfaceCanvas)
        assert workspace.canvas.get_z_limits() == (-0.5, 5)
        layer = workspace.canvas._layers[second.key].layer
        assert layer.mesh is second.mesh and not layer.visible and layer.opacity == 0.5
        assert len(workspace.canvas._layers) == 2
    finally:
        workspace.close()


def test_surface_parameter_scopes_analysis_and_playback(app):
    from mathforge.ui.parameter_animation import AnimationSettings

    workspace = SurfaceWorkspace()
    requests = []
    workspace.requested.connect(requests.append)
    try:
        workspace.expression.setText("a*x")
        second = workspace.add_row("a*y")
        workspace.parameter_scope.setCurrentIndex(2)
        workspace.parameter_independent.setChecked(True)
        workspace.parameter_boxes[0].setValue(2)
        workspace.parameter_scope.setCurrentIndex(0)
        workspace.parameter_boxes[0].setValue(3)
        workspace.plot()
        assert requests[-1].surface_parameters == (30, 10, 0)
        workspace.finish(calculate(requests[-1]))
        assert requests[-1].surface_parameters == (20, 10, 0)
        workspace.finish(calculate(requests[-1]))
        retained = second.mesh
        workspace.analysis_toggle.setChecked(True)
        workspace.analysis_mode.setCurrentIndex(4)
        workspace.analysis_other.setCurrentIndex(1)
        assert workspace.canvas._overlay is not None
        assert "Approximate" in workspace.analysis_result.text()
        workspace.parameter_boxes[0].setValue(4)
        assert workspace.rows[0].mesh is None
        assert second.mesh is retained
        assert workspace.canvas._overlay is None
        workspace.plot()
        workspace.finish(calculate(requests[-1]))
        assert workspace.canvas._overlay is not None
        scene = workspace.capture()
        workspace.restore(scene)
        assert workspace.capture() == scene
        assert workspace.rows[1].parameters == (20, 10, 0)
        workspace._animation_settings = AnimationSettings(0, 50, 5, 200, "Once")
        workspace.animation_play.click()
        assert workspace._playing and workspace._busy
        assert requests[-1].surface_parameters == (45, 10, 0)
        workspace.finish(calculate(requests[-1]))
        workspace.finish(calculate(requests[-1]))
        assert workspace._animation_timer.isActive()
        workspace.set_active(False)
        assert not workspace._playing and not workspace._animation_timer.isActive()
    finally:
        workspace.close()


def test_surface_panels_and_symbolic_calculus_request(app):
    workspace = SurfaceWorkspace()
    workspace.resize(950, 620)
    workspace.show()
    app.processEvents()
    requests = []
    workspace.requested.connect(requests.append)
    try:
        height = workspace.rows_scroll.height()
        workspace.expression.setText("a*x^2+y^2")
        assert workspace.tool_choice.currentIndex() == 0
        assert workspace.rows_scroll.height() == height
        workspace.tool_choice.setCurrentText("Parameters")
        app.processEvents()
        assert workspace.parameter_panel.isVisible() and not workspace.rows_scroll.isVisible()
        assert workspace.plot_button.isVisible() and workspace.save_button.isVisible()
        workspace.parameter_boxes[0].setValue(2)
        workspace.tool_choice.setCurrentText("View & quality")
        assert workspace.quality.isVisible()
        workspace.plot()
        workspace.finish(calculate(requests[-1]))
        artist = workspace.canvas.artist
        workspace.tool_choice.setCurrentText("Calculus")
        workspace.calculus_x.setValue(1)
        workspace.calculus_y.setValue(2)
        workspace.calculus_run.click()
        assert workspace._busy
        assert requests[-1].operation.value == "surface_calculus"
        assert requests[-1].surface_parameters == (20, 10, 0)
        workspace.finish(calculate(requests[-1]))
        assert "Gradient: (4, 4)" in workspace.calculus_result.toPlainText()
        assert workspace.canvas.artist is artist
        assert workspace.canvas._overlay is not None
        workspace.calculus_mode.setCurrentText("Normal")
        assert workspace.canvas._overlay is not None
        workspace.calculus_x.setValue(2)
        assert workspace.canvas._overlay is None
        assert not workspace.calculus_result.toPlainText()
        workspace.focus_expression()
        assert workspace.rows_scroll.isVisible()
    finally:
        workspace.close()
