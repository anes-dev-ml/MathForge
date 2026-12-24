"""Independent, local 3D workspace using the shared calculation worker."""

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationStatus,
)
from mathforge.engine.graphing import MAX_X, MAX_Y, validate_viewport, validate_y_viewport
from mathforge.engine.surface_analysis import (
    curve_plane_crossings,
    differential_overlay,
    geometry_measure,
    probe_surface,
    surface_intersection,
    surface_section,
)
from mathforge.engine.surfaces import (
    CURVE_SIZES,
    DEFAULT_SURFACE_PARAMETERS,
    DEFAULT_VOLUME_Z,
    MAX_SURFACES,
    PARAMETRIC_SIZES,
    SURFACE_COLORS,
    SURFACE_SIZES,
    VOLUME_SIZES,
    ParametricMesh,
    SurfaceMesh,
    SurfaceScene,
    SurfaceSpec,
    VolumeMesh,
    is_implicit_surface,
    parametric_kind,
    surface_parameter_names,
)
from mathforge.ui.parameter_animation import AnimationDialog, AnimationSettings
from mathforge.ui.surface_canvas import SurfaceCanvas
from mathforge.ui.surface_renderer import SurfaceLayer, SurfaceRenderer


class SurfaceRow(QFrame):
    def __init__(self, key, expression, color_index):
        super().__init__()
        self.key = key
        self.mesh = None
        self.parameters = None
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        header = QHBoxLayout()
        self.label = QLabel()
        self.visible_surface = QCheckBox("Show")
        self.visible_surface.setChecked(True)
        self.remove = QPushButton("×")
        self.remove.setObjectName("graphSmallButton")
        header.addWidget(self.label, 1)
        header.addWidget(self.visible_surface)
        header.addWidget(self.remove)
        layout.addLayout(header)
        self.expression = QLineEdit(expression)
        self.expression.setMaxLength(512)
        self.expression.setToolTip(
            "Height z=f(x,y), implicit F(x,y,z)=0, "
            "param(x,y,z,u_min,u_max,v_min,v_max), or curve(x,y,z,t_min,t_max). "
            "Use u,v for surfaces and t for curves."
        )
        self.expression.setPlaceholderText("e.g. x^2+y^2 or x^2+y^2+z^2=4")
        layout.addWidget(self.expression)
        styles = QHBoxLayout()
        self.color = QComboBox()
        for name, value in zip(
            ("Height", "Gold", "Blue", "Rose", "Green"), SURFACE_COLORS, strict=True
        ):
            self.color.addItem(name, value)
        self.color.setCurrentIndex(color_index)
        self.color.setAccessibleName("Surface color")
        self.style = QComboBox()
        self.style.addItems(["Surface", "Wireframe"])
        self.style.setAccessibleName("Surface style")
        styles.addWidget(self.color, 1)
        styles.addWidget(self.style, 1)
        layout.addLayout(styles)
        self.opacity = QComboBox()
        for value in (100, 75, 50, 25):
            self.opacity.addItem(f"{value}% opacity", value / 100)
        self.opacity.setAccessibleName("Surface opacity")
        layout.addWidget(self.opacity)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)

    def layer(self):
        return SurfaceLayer(
            self.key,
            self.mesh,
            self.color.currentData(),
            self.style.currentIndex() == 1,
            self.visible_surface.isChecked(),
            self.opacity.currentData(),
        )


class SurfaceWorkspace(QWidget):
    requested = Signal(object)
    cancel_requested = Signal()
    save_preset_requested = Signal()

    def __init__(self, renderer: SurfaceRenderer | None = None, *, prefer_gpu: bool = False):
        super().__init__()
        self.setObjectName("workspace")
        self._request = None
        self._differential = None
        self._calculus_row = None
        self._busy = False
        self._cancelled = False
        self._queue = []
        self._active_row = None
        self._auto_fit = True
        self.rows = []
        self._next_key = 0
        self._restoring = False
        self._active = True
        self.shared_parameters = DEFAULT_SURFACE_PARAMETERS
        self._playing = False
        self._animation_direction = 1
        self._animation_settings = AnimationSettings()
        self._animation_timer = QTimer(self)
        self._animation_timer.setSingleShot(True)
        self._animation_timer.timeout.connect(self._animation_step)
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(250)
        self._live_timer.timeout.connect(self.plot)
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        controls = QFrame()
        controls.setFixedWidth(318)
        self.controls = controls
        left = QVBoxLayout(controls)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(5)
        self.tool_choice = QComboBox()
        self.tool_choice.setAccessibleName("3D workspace panel")
        self.tool_choice.addItems(
            ["Surfaces", "Parameters", "View & quality", "Analyze", "Calculus"]
        )
        left.addWidget(self.tool_choice)
        self.tool_pages = QStackedWidget()
        left.addWidget(self.tool_pages, 1)
        surfaces_page = QWidget()
        surfaces_layout = QVBoxLayout(surfaces_page)
        surfaces_layout.setContentsMargins(0, 0, 0, 0)
        surfaces_layout.setSpacing(5)
        surfaces_layout.addWidget(QLabel("Geometry · surfaces and curves"))
        self.tool_pages.addWidget(surfaces_page)
        self.rows_scroll = QScrollArea()
        self.rows_scroll.setWidgetResizable(True)
        self.rows_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        row_content = QWidget()
        self.rows_layout = QVBoxLayout(row_content)
        self.rows_layout.setContentsMargins(0, 0, 4, 0)
        self.rows_layout.setSpacing(6)
        self.rows_layout.addStretch()
        self.rows_scroll.setWidget(row_content)
        surfaces_layout.addWidget(self.rows_scroll, 1)
        self.add_button = QPushButton("+ Geometry")
        self.add_button.clicked.connect(self._add_surface)
        surfaces_layout.addWidget(self.add_button)
        first = self.add_row("sin(x)*cos(y)")
        # The original single-surface API remains available to callers.
        self.expression = first.expression
        self.style = first.style
        self.examples = QComboBox()
        self.examples.setAccessibleName("Surface examples")
        for name, value in (
            ("Wave", "sin(x)*cos(y)"),
            ("Saddle", "x^2-y^2"),
            ("Gaussian", "exp(-(x^2+y^2))"),
            ("Hemisphere", "sqrt(9-x^2-y^2)"),
            ("Sphere", "x^2+y^2+z^2=4"),
            ("Cylinder", "x^2+y^2=4"),
            ("Torus", "(x^2+y^2+z^2+3)^2=16*(x^2+y^2)"),
            ("Parametric torus", "param((2+cos(v))*cos(u),(2+cos(v))*sin(u),sin(v),0,2*pi,0,2*pi)"),
            (
                "Möbius strip",
                "param((2+v*cos(u/2))*cos(u),(2+v*cos(u/2))*sin(u),v*sin(u/2),0,2*pi,-1,1)",
            ),
            ("Helicoid", "param(v*cos(u),v*sin(u),u/2,-2*pi,2*pi,-2,2)"),
            ("Helix", "curve(cos(t),sin(t),t/2,0,4*pi)"),
            ("Trefoil knot", "curve(sin(t)+2*sin(2*t),cos(t)-2*cos(2*t),-sin(3*t),0,2*pi)"),
        ):
            self.examples.addItem(name, value)
        self.examples.activated.connect(
            lambda _: self.expression.setText(self.examples.currentData())
        )
        surfaces_layout.addWidget(self.examples)
        parameters_layout = self._tool_page()
        self._build_parameters(parameters_layout)
        view_layout = self._tool_page()
        view_layout.addWidget(QLabel("Sampling bounds"))
        self.bounds_panel = QWidget()
        fields = QGridLayout(self.bounds_panel)
        fields.setContentsMargins(0, 0, 0, 0)
        self.bounds = []
        for i, (label, value) in enumerate(
            (("X min", -5), ("X max", 5), ("Y min", -5), ("Y max", 5))
        ):
            box = self._bound(label, value, MAX_X)
            box.valueChanged.connect(self._invalidate)
            self.bounds.append(box)
            fields.addWidget(QLabel(label), 2 * (i // 2), i % 2)
            fields.addWidget(box, 2 * (i // 2) + 1, i % 2)
        view_layout.addWidget(self.bounds_panel)
        view_layout.addWidget(QLabel("Implicit sampling Z bounds"))
        volume_row = QGridLayout()
        self.volume_z = []
        for i, (label, value) in enumerate(zip(("Z min", "Z max"), DEFAULT_VOLUME_Z, strict=True)):
            box = self._bound("Sampling " + label, value, MAX_X)
            box.valueChanged.connect(self._invalidate_volume)
            self.volume_z.append(box)
            volume_row.addWidget(QLabel(label), 0, i)
            volume_row.addWidget(box, 1, i)
        view_layout.addLayout(volume_row)
        view_layout.addWidget(QLabel("Sampling quality"))
        quality_row = QHBoxLayout()
        self.quality = QComboBox()
        for name, size in zip(("Standard", "Fine", "High"), SURFACE_SIZES, strict=True):
            self.quality.addItem(f"{name} · {size}² / {VOLUME_SIZES[size]}³", size)
        self.quality.setAccessibleName("Sampling quality")
        self.quality.setToolTip(
            "Explicit XY / implicit XYZ grid. Parametric surfaces: 65², 97², 129²; "
            "curves: 257, 513, 1025 samples. Higher quality uses more memory."
        )
        self.quality.currentIndexChanged.connect(self._invalidate_quality)
        view_layout.addWidget(self.quality)
        self.live = QCheckBox("Live")
        self.live.toggled.connect(self._live_toggled)
        quality_row.addWidget(self.live)
        quality_row.addStretch()
        left.addLayout(quality_row)
        self.plot_button = QPushButton("Plot surfaces")
        self.plot_button.setObjectName("primaryButton")
        self.plot_button.clicked.connect(self.plot)
        action_row = QHBoxLayout()
        action_row.addWidget(self.plot_button, 1)
        self.save_button = QPushButton("Save")
        self.save_button.setToolTip("Save the scene to your local library")
        self.save_button.clicked.connect(self.save_preset_requested)
        action_row.addWidget(self.save_button)
        left.addLayout(action_row)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.cancel_button.hide()
        left.addWidget(self.cancel_button)
        root.addWidget(controls)
        right = QVBoxLayout()
        tools = QHBoxLayout()
        self.panel_toggle = QPushButton("Controls")
        self.panel_toggle.setCheckable(True)
        self.panel_toggle.setChecked(True)
        self.panel_toggle.toggled.connect(controls.setVisible)
        tools.addWidget(self.panel_toggle)
        for label, fn in (
            ("+", lambda: self.canvas.zoom(1.12)),
            ("−", lambda: self.canvas.zoom(1 / 1.12)),
            ("Reset camera", lambda: self.canvas.reset_camera()),
        ):
            button = QPushButton(label)
            button.setObjectName("graphSmallButton")
            button.clicked.connect(lambda _checked=False, call=fn: call())
            tools.addWidget(button)
        self.analysis_toggle = QPushButton("Analyze")
        self.analysis_toggle.setCheckable(True)
        tools.addWidget(self.analysis_toggle)
        tools.addStretch()
        right.addLayout(tools)
        self._gpu_active = False
        self.renderer_status = QLabel()
        self.renderer_status.setWordWrap(True)
        self.renderer_status.setObjectName("muted")
        self.renderer_status.setTextFormat(Qt.TextFormat.PlainText)
        self.renderer_status.hide()
        right.addWidget(self.renderer_status)
        self._renderer_layout = right
        self.canvas: SurfaceRenderer = (
            renderer if renderer is not None else self._choose_renderer(prefer_gpu)
        )
        right.addWidget(self.canvas.widget, 1)
        view_layout.addWidget(QLabel("Displayed Z limits"))
        z_tools = QGridLayout()
        self.z_min = self._bound("Z min", -1, MAX_Y)
        self.z_max = self._bound("Z max", 1, MAX_Y)
        for index, (label, widget) in enumerate((("Z min", self.z_min), ("Z max", self.z_max))):
            z_tools.addWidget(QLabel(label), 0, index)
            z_tools.addWidget(widget, 1, index)
        apply_z = QPushButton("Apply")
        apply_z.clicked.connect(self._apply_z)
        z_tools.addWidget(apply_z, 2, 0)
        fit_z = QPushButton("Fit Z")
        fit_z.clicked.connect(self._fit_z)
        z_tools.addWidget(fit_z, 2, 1)
        view_layout.addLayout(z_tools)
        view_layout.addStretch()
        self._build_analysis(self._tool_page())
        self._build_calculus(self._tool_page())
        self.tool_choice.currentIndexChanged.connect(self._panel_changed)
        self.analysis_toggle.toggled.connect(self._analysis_opened)
        self.message = QLabel("Drag to rotate · Scroll to zoom · Plot to sample")
        self.message.setWordWrap(True)
        self.message.setObjectName("muted")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.message)
        root.addLayout(right, 1)
        self._refresh_parameter_scopes()
        self._refresh_analysis_sources()
        self._refresh_calculus_sources()

    def _tool_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(8)
        scroll.setWidget(page)
        self.tool_pages.addWidget(scroll)
        return layout

    def _panel_changed(self, index):
        self.tool_pages.setCurrentIndex(index)
        if index != 1:
            self._stop_animation()
        if index == 3:
            self.analysis_toggle.setChecked(True)
        elif index == 4:
            self.analysis_toggle.setChecked(False)
            self._refresh_differential_overlay()

    def _analysis_opened(self, checked):
        if checked:
            self.panel_toggle.setChecked(True)
            self.tool_choice.setCurrentIndex(3)
        elif self.tool_choice.currentIndex() == 3:
            self.tool_choice.setCurrentIndex(0)

    def focus_expression(self):
        self.panel_toggle.setChecked(True)
        self.tool_choice.setCurrentIndex(0)
        self.expression.setFocus()

    def _build_analysis(self, right):
        self.analysis_panel = QWidget()
        layout = QVBoxLayout(self.analysis_panel)
        layout.setContentsMargins(0, 0, 0, 0)
        controls = QGridLayout()
        self.analysis_mode = QComboBox()
        self.analysis_mode.addItems(
            ["Point probe", "X section", "Y section", "Z level", "Intersection", "Measure geometry"]
        )
        self.analysis_source = QComboBox()
        self.analysis_other = QComboBox()
        self.analysis_x = self._bound("Probe X / section coordinate", 0, MAX_Y)
        self.analysis_y = self._bound("Probe Y", 0, MAX_X)
        self.analysis_x_label = QLabel("x")
        self.analysis_y_label = QLabel("y")
        controls.addWidget(self.analysis_mode, 0, 0, 1, 2)
        controls.addWidget(self.analysis_source, 1, 0, 1, 2)
        controls.addWidget(self.analysis_other, 2, 0, 1, 2)
        controls.addWidget(self.analysis_x_label, 3, 0)
        controls.addWidget(self.analysis_x, 3, 1)
        controls.addWidget(self.analysis_y_label, 4, 0)
        controls.addWidget(self.analysis_y, 4, 1)
        layout.addLayout(controls)
        self.analysis_result = QLabel("Choose a sampled surface.")
        self.analysis_result.setWordWrap(True)
        layout.addWidget(self.analysis_result)
        right.addWidget(self.analysis_panel)
        right.addStretch()
        self.analysis_toggle.toggled.connect(self._refresh_analysis)
        for combo in (self.analysis_mode, self.analysis_source, self.analysis_other):
            combo.currentIndexChanged.connect(self._refresh_analysis)
        self.analysis_x.valueChanged.connect(self._refresh_analysis)
        self.analysis_y.valueChanged.connect(self._refresh_analysis)
        self._refresh_analysis()

    def _refresh_analysis_sources(self):
        for combo in (self.analysis_source, self.analysis_other):
            key = combo.currentData()
            with QSignalBlocker(combo):
                combo.clear()
                for i, row in enumerate(self.rows, 1):
                    combo.addItem(f"Surface {i}", row.key)
                index = combo.findData(key)
                combo.setCurrentIndex(
                    index
                    if index >= 0
                    else min(int(combo is self.analysis_other), len(self.rows) - 1)
                )
        if (
            len(self.rows) > 1
            and self.analysis_source.currentData() == self.analysis_other.currentData()
        ):
            with QSignalBlocker(self.analysis_other):
                self.analysis_other.setCurrentIndex(
                    (self.analysis_source.currentIndex() + 1) % len(self.rows)
                )
        self._refresh_analysis()

    def _refresh_analysis(self, *_):
        mode = self.analysis_mode.currentIndex()
        self.analysis_other.setVisible(mode == 4)
        self.analysis_x.setVisible(mode < 4)
        self.analysis_x_label.setVisible(mode < 4)
        self.analysis_x_label.setText(("x", "x", "y", "z", "", "")[mode])
        self.analysis_y.setVisible(mode == 0)
        self.analysis_y_label.setVisible(mode == 0)
        if not self.analysis_toggle.isChecked():
            if self._differential is not None:
                self._refresh_differential_overlay()
            elif hasattr(self.canvas, "set_overlay"):
                self.canvas.set_overlay(np.empty((0, 2, 3)))
            return
        empty = np.empty((0, 2, 3))
        self.canvas.set_overlay(empty)
        if self._busy:
            self.analysis_result.setText("Waiting for sampling…")
            return
        row = next((r for r in self.rows if r.key == self.analysis_source.currentData()), None)
        if row is None or row.mesh is None or not row.visible_surface.isChecked():
            self.analysis_result.setText("Plot and show the selected surface first.")
            return
        if mode == 5:
            name = (
                "length"
                if isinstance(row.mesh, ParametricMesh) and row.mesh.kind == "curve"
                else "area"
            )
            self.analysis_result.setText(
                f"Sampled {name} ≈ {geometry_measure(row.mesh):.8g}. "
                "Resolved geometry only; independent of displayed Z limits."
            )
            return
        if mode == 0:
            if not isinstance(row.mesh, SurfaceMesh):
                self.analysis_result.setText(
                    "Point probe requires a single-valued height surface. "
                    "Try X/Y/Z sections instead."
                )
                return
            z = probe_surface(row.mesh, self.analysis_x.value(), self.analysis_y.value())
            self.analysis_result.setText(
                "Outside resolved mesh."
                if z is None
                else f"Sampled z ≈ {z:.8g} (triangle interpolation)"
            )
            return
        if mode == 4:
            other = next((r for r in self.rows if r.key == self.analysis_other.currentData()), None)
            if (
                other is None
                or other is row
                or other.mesh is None
                or not other.visible_surface.isChecked()
            ):
                self.analysis_result.setText("Select two distinct, plotted and visible surfaces.")
                return
            if not isinstance(row.mesh, SurfaceMesh) or not isinstance(other.mesh, SurfaceMesh):
                self.analysis_result.setText(
                    "Pairwise intersections currently require two "
                    "explicit height surfaces. Try a plane section."
                )
                return
            result = surface_intersection(row.mesh, other.mesh)
        elif isinstance(row.mesh, ParametricMesh) and row.mesh.kind == "curve":
            axis = mode - 1
            points, coincident = curve_plane_crossings(
                row.mesh, "xyz"[axis], self.analysis_x.value()
            )
            # Draw small in-plane crosses rather than disconnected points joined by lines.
            if len(points):
                x0, x1, y0, y1 = row.mesh.bounds
                z0, z1 = self.canvas.get_z_limits()
                extent = min(x1 - x0, y1 - y0, z1 - z0) * 0.015
                offsets = np.eye(3)[[i for i in range(3) if i != axis]] * extent
                segments = np.stack(
                    (points[:, None, :] - offsets, points[:, None, :] + offsets), axis=2
                )
                self.canvas.set_overlay(segments.reshape(-1, 2, 3))
            text = f"{len(points)} sampled plane crossing(s)."
            if coincident:
                text += f" {coincident} coincident segment(s) omitted."
            self.analysis_result.setText(text + " Tangencies may be missed.")
            return
        else:
            result = surface_section(row.mesh, "xyz"[mode - 1], self.analysis_x.value())
        self.canvas.set_overlay(result.segments)
        text = (
            "Approximate mesh curve"
            if len(result.segments)
            else "No resolved crossing curve in sampled domain"
        )
        if result.coincident_triangles:
            text += " · coincident patches omitted"
        self.analysis_result.setText(text + ". Tangencies and fine features may be missed.")

    def _build_calculus(self, layout):
        self.calculus_source = QComboBox()
        self.calculus_source.setAccessibleName("Calculus surface")
        layout.addWidget(self.calculus_source)
        xy = QGridLayout()
        self.calculus_x = self._bound("Calculus X", 0, MAX_X)
        self.calculus_y = self._bound("Calculus Y", 0, MAX_X)
        for i, (name, box) in enumerate((("x", self.calculus_x), ("y", self.calculus_y))):
            xy.addWidget(QLabel(name), 0, i)
            xy.addWidget(box, 1, i)
            box.valueChanged.connect(self._clear_calculus)
        layout.addLayout(xy)
        self.calculus_mode = QComboBox()
        self.calculus_mode.addItems(["Tangent plane", "Gradient", "Normal", "No overlay"])
        self.calculus_mode.setAccessibleName("Calculus overlay")
        self.calculus_mode.currentIndexChanged.connect(self._refresh_differential_overlay)
        layout.addWidget(self.calculus_mode)
        self.calculus_run = QPushButton("Calculate derivatives")
        self.calculus_run.setObjectName("primaryButton")
        self.calculus_run.clicked.connect(self._start_calculus)
        layout.addWidget(self.calculus_run)
        self.calculus_result = QPlainTextEdit()
        self.calculus_result.setReadOnly(True)
        self.calculus_result.setMinimumHeight(220)
        self.calculus_result.setPlaceholderText(
            "Partials, gradient, Hessian and point classification."
        )
        layout.addWidget(self.calculus_result, 1)
        self.calculus_source.currentIndexChanged.connect(self._clear_calculus)

    def _refresh_calculus_sources(self):
        key = self.calculus_source.currentData()
        with QSignalBlocker(self.calculus_source):
            self.calculus_source.clear()
            for i, row in enumerate(self.rows, 1):
                self.calculus_source.addItem(f"Surface {i}", row.key)
            self.calculus_source.setCurrentIndex(max(0, self.calculus_source.findData(key)))
        if self._calculus_row not in self.rows:
            self._clear_calculus()

    def _clear_calculus(self, *_):
        had_result = self._differential is not None
        self._differential = None
        self._calculus_row = None
        if hasattr(self, "calculus_result"):
            self.calculus_result.clear()
        if had_result and not self.analysis_toggle.isChecked():
            self.canvas.set_overlay(np.empty((0, 2, 3)))

    def _start_calculus(self):
        if self._busy or self._playing:
            return
        row = next((r for r in self.rows if r.key == self.calculus_source.currentData()), None)
        if row is None or not row.expression.text().strip():
            self.calculus_result.setPlainText("Choose a nonempty surface.")
            return
        try:
            implicit = is_implicit_surface(row.expression.text()) or parametric_kind(
                row.expression.text()
            )
        except ValueError:
            implicit = False
        if implicit:
            self.calculus_result.setPlainText("Symbolic calculus currently requires z = f(x,y).")
            return
        self._live_timer.stop()
        self.analysis_toggle.setChecked(False)
        self._clear_calculus()
        self._calculus_row = row
        self._request = CalculationRequest(
            row.expression.text(),
            CalculationOperation.SURFACE_CALCULUS,
            surface_parameters=self._row_parameters(row),
            surface_point=(self.calculus_x.value(), self.calculus_y.value()),
        )
        self._cancelled = False
        self._set_busy(True)
        self.calculus_result.setPlainText("Computing derivatives locally…")
        self.requested.emit(self._request)

    def _finish_calculus(self, request, result):
        self._set_busy(False)
        data = result.surface_differential
        if self._cancelled or result.status is CalculationStatus.CANCELLED:
            self._clear_calculus()
            self.calculus_result.setPlainText("Calculation cancelled.")
        elif (
            result.status is CalculationStatus.EXACT
            and data is not None
            and (data.x, data.y) == request.surface_point
        ):
            self._differential = data
            self.calculus_result.setPlainText(result.text + "\n\n" + result.note)
            self._refresh_differential_overlay()
        else:
            self._clear_calculus()
            self.calculus_result.setPlainText(
                result.text
                if result.status is not CalculationStatus.EXACT
                else "Invalid calculus response."
            )
        if self.analysis_toggle.isChecked():
            self._refresh_analysis()
        self._schedule_live()

    def _refresh_differential_overlay(self, *_):
        if self.analysis_toggle.isChecked() or self._differential is None:
            return
        row = self._calculus_row
        overlay = np.empty((0, 2, 3))
        if row is not None and row.mesh is not None and row.visible_surface.isChecked():
            overlay = differential_overlay(
                self._differential,
                self.calculus_mode.currentText(),
                row.mesh.bounds,
                self.canvas.get_z_limits(),
            )
        self.canvas.set_overlay(overlay)

    def _build_parameters(self, left):
        left.addWidget(QLabel("Shared or surface-specific values"))
        self.parameter_panel = QWidget()
        grid = QGridLayout(self.parameter_panel)
        grid.setContentsMargins(0, 0, 0, 0)
        self.parameter_scope = QComboBox()
        self.parameter_scope.currentIndexChanged.connect(self._parameter_scope_changed)
        grid.addWidget(self.parameter_scope, 0, 0, 1, 3)
        self.parameter_independent = QCheckBox("Independent values")
        self.parameter_independent.toggled.connect(self._set_parameter_independent)
        grid.addWidget(self.parameter_independent, 1, 0, 1, 3)
        self.parameter_sliders = []
        self.parameter_boxes = []
        for i, name in enumerate("abc"):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(f"Parameter {name} slider")
            box = QDoubleSpinBox()
            box.setRange(-1000, 1000)
            box.setDecimals(1)
            box.setMinimumWidth(0)
            box.setMaximumWidth(105)
            box.setSingleStep(0.1)
            box.setKeyboardTracking(False)
            box.setAccessibleName(f"Parameter {name} value")
            slider.valueChanged.connect(lambda value, index=i: self._set_parameter(index, value))
            box.valueChanged.connect(
                lambda value, index=i: self._set_parameter(index, round(value * 10))
            )
            self.parameter_sliders.append(slider)
            self.parameter_boxes.append(box)
            grid.addWidget(QLabel(name), i + 2, 0)
            grid.addWidget(slider, i + 2, 1)
            grid.addWidget(box, i + 2, 2)
        self.animation_target = QComboBox()
        self.animation_target.addItems(list("abc"))
        self.animation_play = QPushButton("Play")
        self.animation_play.clicked.connect(self._toggle_animation)
        self.animation_config = QPushButton("Settings")
        self.animation_config.clicked.connect(self._configure_animation)
        grid.addWidget(self.animation_target, 5, 0)
        grid.addWidget(self.animation_play, 5, 1)
        grid.addWidget(self.animation_config, 5, 2)
        self.parameter_reset = QPushButton("Reset a, b, c")
        self.parameter_reset.clicked.connect(self._reset_parameters)
        grid.addWidget(self.parameter_reset, 6, 0, 1, 3)
        left.addWidget(self.parameter_panel)
        left.addStretch()

    def _scope_row(self):
        key = self.parameter_scope.currentData()
        return next((row for row in self.rows if row.key == key), None)

    def _row_parameters(self, row):
        return row.parameters if row.parameters is not None else self.shared_parameters

    def _scope_values(self):
        row = self._scope_row()
        return self._row_parameters(row) if row is not None else self.shared_parameters

    def _refresh_parameter_scopes(self):
        key = self.parameter_scope.currentData()
        with QSignalBlocker(self.parameter_scope):
            self.parameter_scope.clear()
            self.parameter_scope.addItem("Shared parameters", None)
            for i, row in enumerate(self.rows, 1):
                self.parameter_scope.addItem(f"Surface {i}", row.key)
            self.parameter_scope.setCurrentIndex(max(0, self.parameter_scope.findData(key)))
        self._sync_parameter_controls()

    def _parameter_scope_changed(self):
        self._stop_animation()
        self._sync_parameter_controls()

    def _sync_parameter_controls(self):
        row = self._scope_row()
        editable = (
            (row is None or row.parameters is not None) and not self._busy and not self._playing
        )
        with QSignalBlocker(self.parameter_independent):
            self.parameter_independent.setVisible(row is not None)
            self.parameter_independent.setChecked(row is not None and row.parameters is not None)
        self.parameter_scope.setEnabled(not self._busy and not self._playing)
        self.parameter_independent.setEnabled(not self._busy and not self._playing)
        self.animation_target.setEnabled(editable)
        self.animation_config.setEnabled(editable)
        self.animation_play.setEnabled(editable or self._playing)
        self.parameter_reset.setEnabled(editable)
        for value, slider, box in zip(
            self._scope_values(), self.parameter_sliders, self.parameter_boxes, strict=True
        ):
            with QSignalBlocker(slider), QSignalBlocker(box):
                slider.setRange(min(-100, value), max(100, value))
                slider.setValue(value)
                box.setValue(value / 10)
            slider.setEnabled(editable)
            box.setEnabled(editable)

    def _affected_rows(self):
        row = self._scope_row()
        if row is None:
            return [item for item in self.rows if item.parameters is None]
        return [row] if row.parameters is not None else []

    def _change_values(self, values):
        before = self._scope_values()
        row = self._scope_row()
        if row is None:
            self.shared_parameters = values
        elif row.parameters is not None:
            row.parameters = values
        else:
            return False
        changed = {name for name, old, new in zip("abc", before, values, strict=True) if old != new}
        affected = [
            r
            for r in self._affected_rows()
            if surface_parameter_names(r.expression.text()) & changed
        ]
        if self._calculus_row in affected:
            self._clear_calculus()
        for item in affected:
            item.mesh = None
            item.note.setText("Parameters changed; plot to sample.")
        self._sync_parameter_controls()
        if affected:
            self._render()
            self._schedule_live()
        return bool(affected)

    def _set_parameter(self, index, value):
        if self._busy or self._playing:
            return
        values = list(self._scope_values())
        values[index] = value
        self._change_values(tuple(values))

    def _reset_parameters(self):
        if not self._busy and not self._playing:
            self._change_values(DEFAULT_SURFACE_PARAMETERS)

    def _set_parameter_independent(self, checked):
        row = self._scope_row()
        if row is None or self._busy or self._playing:
            return
        before = self._row_parameters(row)
        row.parameters = self.shared_parameters if checked else None
        after = self._row_parameters(row)
        self._sync_parameter_controls()
        changed = {name for name, old, new in zip("abc", before, after, strict=True) if old != new}
        if surface_parameter_names(row.expression.text()) & changed:
            self._invalidate_row(row)

    def _configure_animation(self):
        dialog = AnimationDialog(
            self.animation_target.currentText(), self._animation_settings, self
        )
        if dialog.exec():
            self._animation_settings = dialog.settings

    def _toggle_animation(self):
        if self._playing:
            self._stop_animation()
            return
        if self._busy:
            return
        name = self.animation_target.currentText()
        if not any(
            name in surface_parameter_names(row.expression.text()) for row in self._affected_rows()
        ):
            self.message.setText(f"No surface uses {name} in this scope.")
            return
        self._live_timer.stop()
        self._playing = True
        self._animation_direction = 1
        self.animation_play.setText("Pause")
        self._sync_parameter_controls()
        self._update_plot_button()
        self._animation_step()

    def _stop_animation(self):
        if not self._playing:
            return
        self._playing = False
        self._animation_timer.stop()
        self.animation_play.setText("Play")
        self._sync_parameter_controls()
        self._update_plot_button()

    def _animation_step(self):
        if not self._playing or self._busy or not self._active:
            return
        index = self.animation_target.currentIndex()
        values = list(self._scope_values())
        settings = self._animation_settings
        value = values[index]
        if not settings.minimum <= value <= settings.maximum:
            result = (settings.minimum, 1)
        else:
            result = settings.advance(value, self._animation_direction)
        if result is None:
            self._stop_animation()
            return
        values[index], self._animation_direction = result
        if self._change_values(tuple(values)):
            self.plot()
            if not self._busy:
                self._stop_animation()
        else:
            self._animation_timer.start(settings.delay)

    def _choose_renderer(self, prefer_gpu: bool) -> SurfaceRenderer:
        if prefer_gpu:
            try:
                from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

                canvas = GpuSurfaceCanvas()
            # Driver/plugin imports can fail with errors other than ImportError.
            # This optional backend must never prevent the desktop from opening.
            except Exception as error:
                self._show_renderer_status(
                    "GPU unavailable · using compatibility renderer", str(error)
                )
            else:
                self._gpu_active = True
                canvas.rendering_failed.connect(
                    self._fallback_to_matplotlib, Qt.ConnectionType.QueuedConnection
                )
                self._show_renderer_status("Hardware-accelerated 3D")
                return canvas
        return SurfaceCanvas()

    def _show_renderer_status(self, message: str, detail: str = ""):
        self.renderer_status.setText(message)
        self.renderer_status.setToolTip(detail)
        self.renderer_status.show()

    def _fallback_to_matplotlib(self, reason: str):
        if not self._gpu_active:
            return
        old = self.canvas
        limits = old.get_z_limits()
        replacement = SurfaceCanvas()
        replacement.set_scene(self._layers())
        replacement.set_z_limits(*limits)
        self._gpu_active = False
        self.canvas = replacement
        was_visible = old.widget.isVisible()
        self._renderer_layout.replaceWidget(old.widget, replacement.widget)
        old.widget.hide()
        if was_visible:
            replacement.widget.show()
        old.widget.deleteLater()
        self._sync_z()
        if self.analysis_toggle.isChecked():
            self._refresh_analysis()
        else:
            self._refresh_differential_overlay()
        self._show_renderer_status(
            "GPU rendering unavailable · camera reset; surfaces and Z limits retained.", reason
        )

    @staticmethod
    def _bound(name, value, limit):
        box = QDoubleSpinBox()
        box.setRange(-limit, limit)
        box.setDecimals(3)
        box.setKeyboardTracking(False)
        box.setValue(value)
        box.setAccessibleName(name)
        box.setMinimumWidth(0)
        return box

    def _add_surface(self):
        row = self.add_row()
        if row is not None:
            row.expression.setFocus()
            QTimer.singleShot(0, self._scroll_to_last)

    def _scroll_to_last(self):
        if self.rows:
            self.rows_scroll.ensureWidgetVisible(self.rows[-1])

    def add_row(self, expression=""):
        self._stop_animation()
        if len(self.rows) >= MAX_SURFACES or self._busy:
            return None
        row = SurfaceRow(self._next_key, expression, (0, 2, 3, 4)[len(self.rows)])
        self._next_key += 1
        self.rows.append(row)
        self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
        row.expression.returnPressed.connect(self.plot)
        row.expression.textChanged.connect(lambda _text, r=row: self._invalidate_row(r))
        row.remove.clicked.connect(lambda _checked=False, r=row: self.remove_row(r))
        for control in (row.color, row.style, row.opacity):
            control.currentIndexChanged.connect(self._restyle)
        row.visible_surface.toggled.connect(self._restyle)
        self._row_buttons()
        if hasattr(self, "parameter_scope"):
            self._refresh_parameter_scopes()
        if hasattr(self, "analysis_source"):
            self._refresh_analysis_sources()
        if hasattr(self, "calculus_source"):
            self._refresh_calculus_sources()
        if hasattr(self, "save_button"):
            self._update_plot_button()
            self._schedule_live()
        return row

    def remove_row(self, row):
        if self._busy or row not in self.rows or row is self.rows[0]:
            return
        self._stop_animation()
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self._row_buttons()
        self._refresh_parameter_scopes()
        self._refresh_analysis_sources()
        self._refresh_calculus_sources()
        self._restyle()
        self._update_plot_button()

    def _row_buttons(self):
        for index, row in enumerate(self.rows, 1):
            names = ", ".join(sorted(surface_parameter_names(row.expression.text())))
            try:
                param = parametric_kind(row.expression.text())
                kind = (
                    (" · Curve" if param == "curve" else " · Parametric")
                    if param
                    else (" · Implicit" if is_implicit_surface(row.expression.text()) else "")
                )
            except ValueError:
                kind = ""
            row.label.setText(f"Surface {index}" + kind + (f" · {names}" if names else ""))
            row.style.setEnabled(parametric_kind(row.expression.text()) != "curve")
            row.style.setToolTip(
                "Spatial curves render as lines." if not row.style.isEnabled() else ""
            )
            row.expression.setAccessibleName(f"Surface {index} expression")
            row.remove.setAccessibleName(f"Remove surface {index}")
            row.remove.setVisible(index != 1)
        self.add_button.setEnabled(not self._busy and len(self.rows) < MAX_SURFACES)

    def _layers(self):
        return tuple(row.layer() for row in self.rows if row.mesh is not None)

    def _render(self, *, fit=False):
        if not self._restoring:
            self.canvas.set_scene(self._layers(), fit=fit)
            self._sync_z()
            if self.analysis_toggle.isChecked():
                self._refresh_analysis()
            elif self._differential is not None:
                self._refresh_differential_overlay()

    def _invalidate_row(self, row):
        self._stop_animation()
        if row is self._calculus_row:
            self._clear_calculus()
        row.mesh = None
        self._row_buttons()
        row.note.setText("Changed; plot to sample." if row.expression.text().strip() else "")
        self._render()
        self._update_plot_button()
        self._schedule_live()

    def _invalidate(self, *_):
        self._stop_animation()
        self._clear_calculus()
        for row in self.rows:
            row.mesh = None
            row.note.clear()
        self._render()
        self.message.setText("Bounds changed; plot to sample.")
        self._update_plot_button()
        self._schedule_live()

    def _invalidate_volume(self, *_):
        self._stop_animation()
        for row in self.rows:
            if isinstance(row.mesh, VolumeMesh):
                row.mesh = None
                row.note.setText("Volume bounds changed; plot to sample.")
        self._render()
        self._update_plot_button()
        self._schedule_live()

    def _invalidate_quality(self):
        self._invalidate()
        self.message.setText("Quality changed; plot to sample.")

    def set_active(self, active):
        self._active = active
        if not active:
            self._stop_animation()
            self._live_timer.stop()
        else:
            self._schedule_live()

    def _live_toggled(self, checked):
        if checked:
            self._schedule_live()
        else:
            self._live_timer.stop()

    def _schedule_live(self):
        if (
            self._active
            and not self._restoring
            and not self._busy
            and not self._playing
            and self.live.isChecked()
            and any(row.mesh is None and row.expression.text().strip() for row in self.rows)
        ):
            self._live_timer.start()

    def capture(self):
        scene = SurfaceScene(
            tuple(
                SurfaceSpec(
                    row.expression.text(),
                    row.color.currentData(),
                    row.style.currentIndex() == 1,
                    row.visible_surface.isChecked(),
                    row.opacity.currentData(),
                    row.parameters,
                )
                for row in self.rows
            ),
            tuple(box.value() for box in self.bounds),
            self.quality.currentData(),
            None if self._auto_fit else self.canvas.get_z_limits(),
            self.shared_parameters,
            tuple(box.value() for box in self.volume_z),
        )
        return CalculationRequest("", CalculationOperation.SURFACE, surface_scene=scene)

    def restore(self, request):
        scene = request.surface_scene
        if self._busy or scene is None:
            return
        self._stop_animation()
        self._live_timer.stop()
        self._clear_calculus()
        self.analysis_toggle.setChecked(False)
        self._restoring = True
        try:
            for row in self.rows[1:]:
                self.rows_layout.removeWidget(row)
                row.hide()
                row.deleteLater()
            self.rows = self.rows[:1]
            first = self.rows[0]
            self.shared_parameters = scene.shared_parameters
            for index, spec in enumerate(scene.rows):
                row = first if index == 0 else self.add_row()
                row.mesh = None
                row.parameters = spec.parameters
                row.note.clear()
                for widget in (
                    row.expression,
                    row.color,
                    row.style,
                    row.visible_surface,
                    row.opacity,
                ):
                    widget.blockSignals(True)
                try:
                    row.expression.setText(spec.expression)
                    row.color.setCurrentIndex(row.color.findData(spec.color))
                    row.style.setCurrentIndex(int(spec.wireframe))
                    row.visible_surface.setChecked(spec.visible)
                    row.opacity.setCurrentIndex(row.opacity.findData(spec.opacity))
                finally:
                    for widget in (
                        row.expression,
                        row.color,
                        row.style,
                        row.visible_surface,
                        row.opacity,
                    ):
                        widget.blockSignals(False)
            for control, value in zip(self.bounds, scene.bounds, strict=True):
                with QSignalBlocker(control):
                    control.setValue(value)
            for control, value in zip(self.volume_z, scene.volume_z, strict=True):
                with QSignalBlocker(control):
                    control.setValue(value)
            with QSignalBlocker(self.quality):
                self.quality.setCurrentIndex(self.quality.findData(scene.size))
            with QSignalBlocker(self.live):
                self.live.setChecked(False)
            self._auto_fit = scene.z_limits is None
            if scene.z_limits:
                self.canvas.set_z_limits(*scene.z_limits)
        finally:
            self._restoring = False
        self._render()
        self._row_buttons()
        self._refresh_parameter_scopes()
        self.tool_choice.setCurrentIndex(0)
        self._refresh_analysis_sources()
        self._refresh_calculus_sources()
        self._update_plot_button()
        self.message.setText("Scene restored; plot to sample.")

    def _restyle(self, *_):
        self._render()

    def _update_plot_button(self):
        enabled = (
            not self._busy
            and not self._playing
            and any(row.expression.text().strip() for row in self.rows)
        )
        self.plot_button.setEnabled(enabled)
        self.save_button.setEnabled(enabled)
        if hasattr(self, "calculus_run"):
            self.calculus_run.setEnabled(not self._busy and not self._playing)

    def _sync_z(self):
        lo, hi = self.canvas.get_z_limits()
        self.z_min.setValue(lo)
        self.z_max.setValue(hi)

    def _apply_z(self):
        try:
            validate_y_viewport(self.z_min.value(), self.z_max.value())
        except ValueError as error:
            self.message.setText(str(error))
            return
        self._auto_fit = False
        self.canvas.set_z_limits(self.z_min.value(), self.z_max.value())
        self._refresh_differential_overlay()

    def _fit_z(self):
        self._auto_fit = True
        self.canvas.fit_z()
        self._sync_z()
        self._refresh_differential_overlay()

    def plot(self):
        self._live_timer.stop()
        if self._busy:
            return
        x0, x1, y0, y1 = (box.value() for box in self.bounds)
        try:
            validate_viewport(x0, x1)
            validate_viewport(y0, y1)
            validate_viewport(*(box.value() for box in self.volume_z))
        except ValueError as error:
            self.message.setText(str(error))
            return
        self._queue = [
            row for row in self.rows if row.expression.text().strip() and row.mesh is None
        ]
        if not self._queue:
            self.message.setText("Surfaces are up to date.")
            return
        self._cancelled = False
        self._set_busy(True)
        self._launch_next()

    def _launch_next(self):
        if self._cancelled or not self._queue:
            self._active_row = None
            self._queue.clear()
            self._set_busy(False)
            if self.analysis_toggle.isChecked():
                self._refresh_analysis()
            if self._playing:
                self._animation_timer.start(self._animation_settings.delay)
            if self._cancelled:
                self.message.setText("Calculation cancelled.")
            elif len(self.rows) > 1:
                count = sum(row.mesh is not None for row in self.rows)
                self.message.setText(f"{count} of {len(self.rows)} surfaces sampled.")
            return
        row = self._queue.pop(0)
        self._active_row = row
        x0, x1, y0, y1 = (box.value() for box in self.bounds)
        self._request = CalculationRequest(
            row.expression.text(),
            CalculationOperation.SURFACE,
            graph_lower=x0,
            graph_upper=x1,
            graph_y_lower=y0,
            graph_y_upper=y1,
            surface_size=self.quality.currentData(),
            surface_parameters=self._row_parameters(row),
            volume_z=tuple(box.value() for box in self.volume_z),
        )
        row.note.setText("Sampling…")
        self.message.setText(f"Sampling {row.label.text().lower()} locally…")
        self.requested.emit(self._request)

    def _set_busy(self, busy):
        self._busy = busy
        self.calculus_run.setEnabled(not busy and not self._playing)
        for widget in (self.calculus_source, self.calculus_x, self.calculus_y):
            widget.setEnabled(not busy)
        if busy and self.analysis_toggle.isChecked():
            self._refresh_analysis()
        self._sync_parameter_controls()
        for widget in (self.examples, self.quality, self.live, *self.bounds, *self.volume_z):
            widget.setEnabled(not busy)
        for row in self.rows:
            row.expression.setEnabled(not busy)
            row.remove.setEnabled(not busy)
        self._row_buttons()
        self._update_plot_button()
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)

    def mark_cancelled(self):
        self._stop_animation()
        self._cancelled = True
        self.cancel_button.setEnabled(False)

    @staticmethod
    def _matches_geometry(mesh, request):
        kind = parametric_kind(request.expression)
        if kind:
            sizes = CURVE_SIZES if kind == "curve" else PARAMETRIC_SIZES
            return (
                isinstance(mesh, ParametricMesh)
                and mesh.kind == kind
                and mesh.resolution == sizes[request.surface_size]
            )
        try:
            implicit = is_implicit_surface(request.expression)
        except ValueError:
            return False
        if implicit:
            return (
                isinstance(mesh, VolumeMesh)
                and mesh.resolution == VOLUME_SIZES[request.surface_size]
                and mesh.z_bounds == request.volume_z
            )
        return isinstance(mesh, SurfaceMesh) and len(mesh.values) == request.surface_size

    def finish(self, result):
        request, self._request = self._request, None
        if request is not None and request.operation is CalculationOperation.SURFACE_CALCULUS:
            self._finish_calculus(request, result)
            return
        row = self._active_row
        if self._cancelled or result.status is CalculationStatus.CANCELLED:
            self._stop_animation()
            self._cancelled = True
            if row is not None:
                row.note.setText("Cancelled.")
            self._launch_next()
            return
        mesh = result.surface
        if (
            row is not None
            and request is not None
            and result.status is CalculationStatus.APPROXIMATE
            and mesh is not None
            and mesh.expression == request.expression
            and self._matches_geometry(mesh, request)
            and mesh.bounds
            == (
                request.graph_lower,
                request.graph_upper,
                request.graph_y_lower,
                request.graph_y_upper,
            )
        ):
            row.mesh = mesh
            self._render(fit=self._auto_fit)
            row.note.setText(result.note)
        elif row is not None:
            self._stop_animation()
            row.note.setText(
                result.text
                if result.status is not CalculationStatus.APPROXIMATE
                else "Invalid surface response."
            )
        if row is not None:
            self.message.setText(row.note.text())
        self._launch_next()
