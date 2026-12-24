"""Canvas-first workspace, bounded dynamic rows and coalesced graph requests."""

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import count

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
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)
from mathforge.engine.graph_relations import (
    explicit_expression,
    is_relation,
    normalize_graph_side,
    split_relation,
)
from mathforge.engine.graphing import (
    MAX_GRAPH_FUNCTIONS,
    MAX_X,
    MAX_Y,
    is_parameter_path,
    is_parametric,
    is_polar,
    normalize_parametric,
    normalize_polar,
    validate_viewport,
)
from mathforge.engine.parsing import CalculationLimit, InvalidExpression
from mathforge.engine.piecewise import is_piecewise, normalize_piecewise
from mathforge.ui.graph_analysis_panel import GraphAnalysisPanel
from mathforge.ui.graph_calculus_panel import CALCULUS_OPERATIONS, GraphCalculusPanel
from mathforge.ui.graph_canvas import GraphCanvas
from mathforge.ui.graph_geometry import covers_view, padded_bounds
from mathforge.ui.parameter_animation import AnimationDialog, ParameterState
from mathforge.ui.theme import COLORS

CURVE_COLORS = (
    ("Lavender", "#A5A6FF"),
    ("Mint", "#6ED6A0"),
    ("Gold", "#F5BE76"),
    ("Pink", "#F19DBE"),
    ("Sky", "#75C9F0"),
    ("Coral", "#FF818B"),
    ("Teal", "#55D9CF"),
    ("Orange", "#FFAB70"),
    ("Lime", "#C4E778"),
    ("Violet", "#C79CFF"),
)


class GraphRow(QFrame):
    changed = Signal(int)
    recolored = Signal(int)
    removed = Signal(int)
    submitted = Signal()

    def __init__(self, key, index, text=""):
        super().__init__()
        self.key = key
        self.parameter_state: ParameterState | None = None
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        header = QHBoxLayout()
        self.visible_curve = QCheckBox("Show")
        self.visible_curve.setChecked(True)
        self.visible_curve.setAccessibleName("Show curve")
        self.color = QComboBox()
        for name, value in CURVE_COLORS:
            self.color.addItem(name, value)
        self.color.setCurrentIndex(index % len(CURVE_COLORS))
        self.color.setAccessibleName("Curve color")
        self._style_color()
        self.remove_button = QPushButton("×")
        self.remove_button.setObjectName("graphSmallButton")
        self.remove_button.setAccessibleName("Remove function")
        self.remove_button.setToolTip("Remove function")
        self.row_label = QLabel(f"f{index + 1}")
        header.addWidget(self.row_label)
        header.addWidget(self.visible_curve)
        header.addWidget(self.color, 1)
        header.addWidget(self.remove_button)
        layout.addLayout(header)
        self.expression = QLineEdit(text)
        self.expression.setObjectName("graphFunctionInput")
        self.expression.setPlaceholderText("e.g. x^2, x^2+y^2=25")
        self.expression.setToolTip(
            "Function, relation, param(x(t), y(t), t_min, t_max) "
            "or polar(r(theta), theta_min, theta_max)"
        )
        self.expression.setMaxLength(512)
        layout.addWidget(self.expression)
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.hide()
        layout.addWidget(self.note)
        self.expression.textChanged.connect(lambda _: self.changed.emit(self.key))
        self.expression.returnPressed.connect(self.submitted)
        self.visible_curve.toggled.connect(lambda _: self.changed.emit(self.key))
        self.color.currentIndexChanged.connect(self._on_color_changed)
        self.remove_button.clicked.connect(lambda: self.removed.emit(self.key))

    def _style_color(self):
        self.color.setStyleSheet(f"QComboBox {{ color: {self.color.currentData()}; }}")

    def _on_color_changed(self, _index):
        self._style_color()
        self.recolored.emit(self.key)

    def set_note(self, text, *, error=False):
        self.note.setText(text)
        self.note.setStyleSheet(f"color: {COLORS['error' if error else 'warning']};")
        self.note.setVisible(bool(text))


@dataclass(frozen=True, slots=True)
class GraphJob:
    revision: int
    keys: tuple[int, ...]
    request: CalculationRequest
    colors: tuple[str, ...]
    record: bool
    animation: bool = False
    visible_request: CalculationRequest | None = None
    needs_y: bool = False


class GraphWorkspace(QWidget):
    requested = Signal(object)
    cancel_requested = Signal()
    superseded = Signal()
    save_preset_requested = Signal()

    def __init__(self, *, prefer_fast=False):
        super().__init__()
        self.setObjectName("workspace")
        self._busy = False
        self._active = False
        self._suppress = False
        self._revision = 0
        self._job: GraphJob | None = None
        self._request: CalculationRequest | None = None
        self._result: CalculationResult | None = None
        self._coverage: GraphJob | None = None
        self._buffer_navigation = False
        self._queued_manual = False
        self._superseding = False
        self._analysis_cache = None
        self._analysis_keys = ()
        self._analysis_note = ""
        self._analysis_error = ""
        self._analysis_pending = False
        self._analysis_view_only = False
        self._analysis_inputs_valid = False
        self._displayed_landmarks = ()
        self._calculus_keys = []
        self._calculus_plan: GraphJob | None = None
        self._calculus_coverage = None
        self._calculus_pending = False
        self._calculus_sources = ()
        self._cancelled = False
        self._keys = count()
        self.rows = []
        self._last_x = (-10.0, 10.0)
        self._last_y = (-10.0, 10.0)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(280)
        self.timer.timeout.connect(self._launch_live)
        self._playing = False
        self._animation_advancing = False
        self._animation_direction = 1
        self._shared_parameters = ParameterState()
        self.animation_timer = QTimer(self)
        self.animation_timer.setSingleShot(True)
        self.animation_timer.timeout.connect(self._advance_animation)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(6)
        top = QHBoxLayout()
        self.panel_toggle = QPushButton("Expressions")
        self.panel_toggle.setCheckable(True)
        self.panel_toggle.setChecked(True)
        top.addWidget(self.panel_toggle)
        self.live = QCheckBox("Live")
        self.live.setChecked(True)
        self.live.toggled.connect(self._live_toggled)
        top.addWidget(self.live)
        self.analyze_button = QPushButton("Analyze")
        self.analyze_button.setCheckable(True)
        self.analyze_button.setToolTip(
            "Find roots, intersections and interior extrema of all visible plotted functions"
        )
        self.analyze_button.clicked.connect(self.analyze)
        top.addWidget(self.analyze_button)
        self.trace = QCheckBox("Trace")
        self.trace.setToolTip("Drag along a curve to trace sampled coordinates")
        self.trace.toggled.connect(self._trace_toggled)
        top.addWidget(self.trace)
        self.calculus_toggle = QPushButton("Calculus")
        self.calculus_toggle.setCheckable(True)
        self.calculus_toggle.setToolTip(
            "Visual derivatives, tangents, integrals and area between curves"
        )
        top.addWidget(self.calculus_toggle)
        top.addStretch()
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self.cancel_requested)
        top.addWidget(self.cancel_button)
        root.addLayout(top)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

        self.controls = QFrame()
        self.controls.setMinimumWidth(220)
        left = QVBoxLayout(self.controls)
        left.setContentsMargins(0, 0, 4, 0)
        left.setSpacing(6)
        actions = QHBoxLayout()
        self.add_button = QPushButton("+ Expression")
        self.add_button.setObjectName("primaryButton")
        self.add_button.clicked.connect(lambda: self.add_row())
        self.save_button = QPushButton("Save")
        self.save_button.setToolTip("Save visible functions as a preset")
        self.save_button.clicked.connect(self.save_preset_requested)
        actions.addWidget(self.add_button, 1)
        actions.addWidget(self.save_button)
        left.addLayout(actions)
        self.parametric_button = QPushButton("+ Parametric")
        self.parametric_button.setToolTip(
            "Insert an editable parametric curve: param(x(t), y(t), t_min, t_max)"
        )
        self.parametric_button.clicked.connect(
            lambda: self.add_row("param(cos(t), sin(t), 0, 2*pi)")
        )
        self.polar_button = QPushButton("+ Polar")
        self.polar_button.setToolTip(
            "Insert a polar curve: polar(r(theta), theta_min, theta_max), in radians"
        )
        self.polar_button.clicked.connect(lambda: self.add_row("polar(3*cos(5*theta), 0, 2*pi)"))
        path_actions = QHBoxLayout()
        path_actions.addWidget(self.parametric_button, 1)
        path_actions.addWidget(self.polar_button, 1)
        self.piecewise_button = QPushButton("+ Piecewise")
        self.piecewise_button.setToolTip(
            "Insert piece(expression, condition; expression, condition)"
        )
        self.piecewise_button.clicked.connect(lambda: self.add_row("piece(x^2,x<0;x+1,x>=0)"))
        path_actions.addWidget(self.piecewise_button, 1)
        left.addLayout(path_actions)
        self.rows_scroll = QScrollArea()
        self.rows_scroll.setWidgetResizable(True)
        self.rows_scroll.setObjectName("workspaceScroll")
        rows_widget = QWidget()
        self.row_layout = QVBoxLayout(rows_widget)
        self.row_layout.setContentsMargins(0, 0, 0, 0)
        self.row_layout.setSpacing(6)
        self.row_layout.addStretch()
        self.rows_scroll.setWidget(rows_widget)
        left.addWidget(self.rows_scroll, 1)

        self.parameter_toggle = QPushButton("Parameters  a, b, c")
        self.parameter_toggle.setCheckable(True)
        self.parameter_toggle.setToolTip(
            "Default values: a=1, b=1, c=0; choose shared or independent scope"
        )
        left.addWidget(self.parameter_toggle)
        self.parameter_panel = QFrame()
        self.parameter_panel.hide()
        parameter_layout = QGridLayout(self.parameter_panel)
        parameter_layout.setContentsMargins(2, 2, 2, 2)
        self.parameter_scope = QComboBox()
        self.parameter_scope.addItem("Shared parameters", None)
        self.parameter_scope.setAccessibleName("Parameter scope")
        self.parameter_scope.currentIndexChanged.connect(self._parameter_scope_changed)
        parameter_layout.addWidget(self.parameter_scope, 0, 0, 1, 3)
        self.parameter_independent = QCheckBox("Independent values")
        self.parameter_independent.setToolTip("Give this expression its own a, b and c")
        self.parameter_independent.toggled.connect(self._set_parameter_independent)
        self.parameter_independent.hide()
        parameter_layout.addWidget(self.parameter_independent, 1, 0, 1, 3)
        self.parameters = {}
        self.parameter_values = {}
        for index, (name, value) in enumerate((("a", 1), ("b", 1), ("c", 0)), 2):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(-100, 100)
            slider.setValue(value * 10)
            slider.setAccessibleName(f"Parameter {name}")
            value_box = QDoubleSpinBox()
            value_box.setDecimals(1)
            value_box.setRange(-10, 10)
            value_box.setSingleStep(0.1)
            value_box.setValue(value)
            value_box.setKeyboardTracking(False)
            value_box.setAccessibleName(f"Parameter {name} value")
            parameter_layout.addWidget(QLabel(name), index, 0)
            parameter_layout.addWidget(slider, index, 1)
            parameter_layout.addWidget(value_box, index, 2)
            slider.valueChanged.connect(lambda v, n=name: self._parameter_changed(n, v))
            value_box.valueChanged.connect(
                lambda v, control=slider: control.setValue(round(v * 10))
            )
            self.parameters[name] = slider
            self.parameter_values[name] = value_box
        self.parameter_reset = QPushButton("Reset a, b, c")
        self.parameter_reset.setToolTip("Restore a=1, b=1, c=0 and default ranges and playback")
        self.parameter_reset.clicked.connect(self._reset_parameters)
        parameter_layout.addWidget(self.parameter_reset, 5, 0, 1, 3)
        playback = QHBoxLayout()
        self.animation_target = QComboBox()
        self.animation_target.addItems(list("abc"))
        self.animation_target.setAccessibleName("Animated parameter")
        self.animation_target.currentTextChanged.connect(self._stop_animation)
        self.animation_config = QPushButton("Settings")
        self.animation_config.setToolTip("Set range, frame step, delay and playback mode")
        self.animation_config.clicked.connect(self._configure_animation)
        self.animation_play = QPushButton("Play")
        self.animation_play.setToolTip("Animate the selected parameter without recording history")
        self.animation_play.clicked.connect(self._toggle_animation)
        playback.addWidget(self.animation_target)
        playback.addWidget(self.animation_config, 1)
        playback.addWidget(self.animation_play, 1)
        parameter_layout.addLayout(playback, 6, 0, 1, 3)
        self.parameter_toggle.toggled.connect(self.parameter_panel.setVisible)
        self.parameter_toggle.toggled.connect(self._pause_if_hidden)
        left.addWidget(self.parameter_panel)

        self.plot_button = QPushButton("Plot now")
        self.plot_button.clicked.connect(self.plot)
        left.addWidget(self.plot_button)
        self.splitter.addWidget(self.controls)

        right = QWidget()
        canvas_layout = QVBoxLayout(right)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.setSpacing(5)
        renderer_message = ""
        renderer_detail = ""
        if prefer_fast:
            try:
                from mathforge.ui.pyqtgraph_graph_preview import PyQtGraphPreview

                self.canvas = PyQtGraphPreview(fast=True)
                self._buffer_navigation = True
                renderer_message = "Fast 2D rendering"
            except (ImportError, OSError, RuntimeError) as error:
                self.canvas = GraphCanvas()
                renderer_message = "Fast renderer unavailable · using compatibility renderer"
                renderer_detail = str(error)
        else:
            self.canvas = GraphCanvas()
            renderer_message = "2D compatibility rendering"
        # Legacy Matplotlib inspection attributes; workspace logic uses get_view.
        self.axes = getattr(self.canvas, "axes", None)
        self.figure = getattr(self.canvas, "figure", None)
        self.canvas.viewport_changed.connect(self._view_changed)
        # Lightweight native controls, no Matplotlib mode toolbar.
        self.toolbar = QWidget()
        tools = QHBoxLayout(self.toolbar)
        tools.setContentsMargins(0, 0, 0, 0)
        for label, callback, tip in (
            ("+", lambda: self.canvas.zoom(0.8), "Zoom in"),
            ("−", lambda: self.canvas.zoom(1.25), "Zoom out"),
            ("Reset", self.canvas.reset, "Reset view"),
            ("Fit Y", self.canvas.fit_y, "Fit visible curve values"),
            ("1:1", self.canvas.square_units, "Equal x and y unit scale"),
        ):
            button = QPushButton(label)
            button.setObjectName("graphSmallButton")
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            # clicked(bool) must not be forwarded as a mathematical argument.
            button.clicked.connect(lambda _checked=False, fn=callback: fn())
            tools.addWidget(button)
        tools.addStretch()
        self.view_toggle = QPushButton("Bounds")
        self.view_toggle.setCheckable(True)
        tools.addWidget(self.view_toggle)
        self.resample_button = QPushButton("Refresh")
        self.resample_button.clicked.connect(self.resample)
        tools.addWidget(self.resample_button)
        canvas_layout.addWidget(self.toolbar)
        self.renderer_status = QLabel(renderer_message)
        self.renderer_status.setObjectName("muted")
        self.renderer_status.setTextFormat(Qt.TextFormat.PlainText)
        self.renderer_status.setWordWrap(True)
        self.renderer_status.setToolTip(renderer_detail)
        self.renderer_status.setVisible(bool(renderer_message))
        canvas_layout.addWidget(self.renderer_status)

        self.view_panel = QFrame()
        self.view_panel.hide()
        fields = QGridLayout(self.view_panel)
        fields.setContentsMargins(0, 0, 0, 0)
        self.lower, self.upper = self._bound(-10, "X min", MAX_X), self._bound(10, "X max", MAX_X)
        self.y_lower, self.y_upper = self._bound(-10, "Y min", 1e12), self._bound(10, "Y max", 1e12)
        for i, control in enumerate((self.lower, self.upper, self.y_lower, self.y_upper)):
            fields.addWidget(QLabel(control.accessibleName()), 0, i)
            fields.addWidget(control, 1, i)
            control.valueChanged.connect(self._bounds_changed)
        self.view_toggle.toggled.connect(self.view_panel.setVisible)
        canvas_layout.addWidget(self.view_panel)
        self.calculus_panel = GraphCalculusPanel()
        self.calculus_panel.hide()
        self.calculus_toggle.toggled.connect(self._toggle_calculus)
        self.calculus_panel.changed.connect(self._calculus_controls_changed)
        self.calculus_panel.requested.connect(self.run_calculus)
        self.canvas.point_pinned.connect(self._calculus_point)
        canvas_layout.addWidget(self.calculus_panel)
        canvas_layout.addWidget(self.canvas, 1)
        self.analysis_panel = GraphAnalysisPanel()
        self.landmark_list = self.analysis_panel.landmarks
        self.analysis_panel.filters_changed.connect(self._refresh_analysis_display)
        self.analysis_panel.selected.connect(self._select_landmark)
        self.canvas.landmark_pinned.connect(self._landmark_clicked)
        self.analysis_panel.hide()
        canvas_layout.addWidget(self.analysis_panel)
        self.message = QLabel("Drag to pan · Scroll to zoom · Click a curve to pin a point")
        self.message.setObjectName("muted")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        canvas_layout.addWidget(self.message)
        self.splitter.addWidget(right)
        self.splitter.setSizes([300, 800])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.panel_toggle.toggled.connect(self.controls.setVisible)
        self.panel_toggle.toggled.connect(self._pause_if_hidden)
        self._suppress = True
        self.add_row("sin(x)")
        self._suppress = False
        self._buttons()

    @property
    def inputs(self):
        return [row.expression for row in self.rows]

    @property
    def colors(self):
        return [row.color for row in self.rows]

    @property
    def job_colors(self):
        return self._job.colors if self._job else ()

    @property
    def job_history_request(self):
        if self._job:
            return self._job.visible_request or self._job.request
        return None

    def set_active(self, active):
        self._active = active
        if not active:
            self._stop_animation()
            self.timer.stop()
        else:
            self._schedule()

    def add_row(self, text=""):
        if len(self.rows) >= MAX_GRAPH_FUNCTIONS:
            return None
        row = GraphRow(next(self._keys), len(self.rows), text)
        row.changed.connect(self._invalidate_row)
        row.recolored.connect(self._recolor)
        row.removed.connect(self.remove_row)
        row.submitted.connect(self.plot)
        self.rows.append(row)
        self._refresh_parameter_scopes()
        self.row_layout.insertWidget(len(self.rows) - 1, row)
        self._buttons()
        if not self._suppress:
            row.expression.setFocus()
            self.rows_scroll.ensureWidgetVisible(row)
            self._changed()
        return row

    def remove_row(self, key):
        row = self._row(key)
        if row is None:
            return
        self.canvas.remove_curve(key)
        self.rows.remove(row)
        self._refresh_parameter_scopes()
        self.row_layout.removeWidget(row)
        row.deleteLater()
        if not self.rows:
            self._suppress = True
            self.add_row()
            self._suppress = False
        self._buttons()
        self._changed()

    def _row(self, key):
        return next((row for row in self.rows if row.key == key), None)

    def _buttons(self):
        self.add_button.setEnabled(len(self.rows) < MAX_GRAPH_FUNCTIONS)
        self.parametric_button.setEnabled(len(self.rows) < MAX_GRAPH_FUNCTIONS)
        self.polar_button.setEnabled(len(self.rows) < MAX_GRAPH_FUNCTIONS)
        self.piecewise_button.setEnabled(len(self.rows) < MAX_GRAPH_FUNCTIONS)
        for index, row in enumerate(self.rows, 1):
            row.row_label.setText(f"f{index}*" if row.parameter_state is not None else f"f{index}")
            row.row_label.setToolTip(
                "Independent a, b, c" if row.parameter_state is not None else "Shared a, b, c"
            )
            row.expression.setAccessibleName(f"Expression {index}")
        has_input = any(
            row.visible_curve.isChecked() and row.expression.text().strip() for row in self.rows
        )
        editable = self._parameter_editable()
        self.animation_play.setEnabled(self._playing or (editable and has_input and not self._busy))
        self.animation_config.setEnabled(editable and not self._busy and not self._playing)
        self.parameter_scope.setEnabled(not self._playing)
        self.parameter_independent.setEnabled(not self._playing)
        self.animation_target.setEnabled(not self._playing)
        self.plot_button.setEnabled(has_input)
        self.save_button.setEnabled(has_input)
        self.resample_button.setEnabled(has_input)
        self.analyze_button.setEnabled(
            self.analyze_button.isChecked()
            or (has_input and not self._busy and self._analysis_inputs_valid)
        )
        sources = [
            (row.key, f"f{index}: {row.expression.text()[:16]}")
            for index, row in enumerate(self.rows, 1)
            if row.key in self._calculus_sources
            and row.visible_curve.isChecked()
            and row.expression.text().strip()
        ]
        self.calculus_panel.set_sources(
            sources, enabled=not self._busy and self._analysis_inputs_valid and bool(sources)
        )

    @staticmethod
    def _bound(value, name, limit):
        box = QDoubleSpinBox()
        box.setRange(-limit, limit)
        box.setDecimals(4)
        box.setValue(value)
        box.setAccessibleName(name)
        box.setKeyboardTracking(False)
        return box

    @staticmethod
    @lru_cache(maxsize=128)
    def _normalized_expression(text):
        if is_piecewise(text):
            return normalize_piecewise(text, parameters=True)
        if is_polar(text):
            return normalize_polar(text, parameters=True)
        if is_parametric(text):
            return normalize_parametric(text, parameters=True)
        relation = split_relation(text)
        if relation is None:
            return normalize_graph_side(text, parameters=True)
        return (
            normalize_graph_side(relation[0], parameters=True)
            + relation[1]
            + normalize_graph_side(relation[2], parameters=True)
        )

    def _expression(self, text, row=None):
        try:
            normalized = self._normalized_expression(text)
        except (CalculationLimit, InvalidExpression):
            return text  # Worker supplies authoritative errors for invalid rows.
        state = (
            row.parameter_state
            if row is not None and row.parameter_state
            else self._shared_parameters
        )
        substituted = re.sub(r"\b[abc]\b", lambda m: f"({state.values[m[0]] / 10:g})", normalized)
        return substituted if len(substituted) <= 512 else text

    def _capture(self):
        active = [
            row
            for row in self.rows
            if row.visible_curve.isChecked() and row.expression.text().strip()
        ]
        xl, yl = self.canvas.get_view()
        request = CalculationRequest(
            "",
            CalculationOperation.GRAPH,
            graph_functions=tuple(
                self._expression(row.expression.text().strip(), row) for row in active
            ),
            graph_lower=float(xl[0]),
            graph_upper=float(xl[1]),
            graph_y_lower=float(yl[0]),
            graph_y_upper=float(yl[1]),
        )
        return (
            tuple(row.key for row in active),
            request,
            tuple(row.color.currentData() for row in active),
        )

    def capture(self):
        _, request, colors = self._capture()
        return request, colors

    def restore(self, request, colors):
        self._stop_animation()
        self._suppress = True
        self.timer.stop()
        try:
            self._disable_analysis()
            self._disable_calculus()
            self._calculus_sources = ()
            self.canvas.clear_curves()
            for row in self.rows:
                self.row_layout.removeWidget(row)
                row.deleteLater()
            self.rows.clear()
            self._refresh_parameter_scopes()
            for expression, color in zip(request.graph_functions, colors, strict=True):
                row = self.add_row(expression)
                index = row.color.findData(color)
                if index >= 0:
                    row.color.setCurrentIndex(index)
            if not self.rows:
                self.add_row()
            self.canvas.set_view(
                (request.graph_lower, request.graph_upper),
                (request.graph_y_lower, request.graph_y_upper),
                notify=False,
            )
            self._sync_bounds()
            self._last_x = self.canvas.get_view()[0]
            self._last_y = self.canvas.get_view()[1]
            self._result = self._request = None
            self._coverage = None
            self._analysis_inputs_valid = False
            self.message.setText("Preset restored. Select Plot now to calculate.")
        finally:
            self._suppress = False
            self._buttons()

    def _recolor(self, key):
        row = self._row(key)
        if row:
            self.canvas.recolor(key, row.color.currentData())

    def _invalidate_row(self, key):
        if self._suppress:
            return
        row = self._row(key)
        if row:
            row.set_note("")
        self.canvas.remove_curve(key)
        self._changed()

    def _scope_row(self):
        return self._row(self.parameter_scope.currentData())

    def _parameter_state(self):
        row = self._scope_row()
        return (
            row.parameter_state
            if row is not None and row.parameter_state
            else self._shared_parameters
        )

    def _parameter_editable(self):
        row = self._scope_row()
        return row is None or row.parameter_state is not None

    def _refresh_parameter_scopes(self):
        key = self.parameter_scope.currentData()
        with QSignalBlocker(self.parameter_scope):
            self.parameter_scope.clear()
            self.parameter_scope.addItem("Shared parameters", None)
            for index, row in enumerate(self.rows, 1):
                self.parameter_scope.addItem(f"f{index} parameters", row.key)
            index = self.parameter_scope.findData(key)
            self.parameter_scope.setCurrentIndex(max(index, 0))
        self._refresh_parameter_controls()

    def _parameter_scope_changed(self, _index):
        self._stop_animation()
        self._refresh_parameter_controls()
        self._buttons()

    def _refresh_parameter_controls(self):
        row = self._scope_row()
        state = self._parameter_state()
        editable = self._parameter_editable()
        with QSignalBlocker(self.parameter_independent):
            self.parameter_independent.setVisible(row is not None)
            self.parameter_independent.setChecked(
                row is not None and row.parameter_state is not None
            )
        for name, slider in self.parameters.items():
            box = self.parameter_values[name]
            settings = state.settings[name]
            with QSignalBlocker(slider), QSignalBlocker(box):
                slider.setRange(settings.minimum, settings.maximum)
                slider.setValue(state.values[name])
                box.setRange(settings.minimum / 10, settings.maximum / 10)
                box.setValue(state.values[name] / 10)
            slider.setEnabled(editable)
            box.setEnabled(editable)
        self.parameter_reset.setEnabled(editable)

    def _set_parameter_independent(self, checked):
        row = self._scope_row()
        if row is None or checked == (row.parameter_state is not None):
            return
        self._stop_animation()
        before = self._expression(row.expression.text(), row)
        row.parameter_state = self._shared_parameters.copy() if checked else None
        self._refresh_parameter_controls()
        if before != self._expression(row.expression.text(), row):
            self._invalidate_row(row.key)
        self._buttons()

    def _parameter_rows(self):
        row = self._scope_row()
        if row is not None:
            return [row] if row.parameter_state is not None else []
        return [row for row in self.rows if row.parameter_state is None]

    def _uses_parameter(self, row, names):
        try:
            normalized = self._normalized_expression(row.expression.text().strip())
        except (CalculationLimit, InvalidExpression):
            return False
        return any(re.search(rf"\b{name}\b", normalized) for name in names)

    def _parameters_updated(self, names):
        affected = [
            row
            for row in self._parameter_rows()
            if row.visible_curve.isChecked() and self._uses_parameter(row, names)
        ]
        if affected:
            if not self._animation_advancing:
                for row in affected:
                    self.canvas.remove_curve(row.key)
            self._changed()

    def _parameter_changed(self, name, value):
        if not self._parameter_editable():
            return
        state = self._parameter_state()
        if state.values[name] == value:
            return
        state.values[name] = value
        with QSignalBlocker(self.parameter_values[name]):
            self.parameter_values[name].setValue(value / 10)
        self._parameters_updated((name,))

    def _reset_parameters(self):
        if not self._parameter_editable():
            return
        self._stop_animation()
        state = self._parameter_state()
        defaults = ParameterState()
        changed = [name for name in state.values if state.values[name] != defaults.values[name]]
        state.values.update(defaults.values)
        state.settings.update(defaults.settings)
        self._refresh_parameter_controls()
        if changed:
            self._parameters_updated(changed)

    def _pause_if_hidden(self, shown):
        if not shown:
            self._stop_animation()

    def _configure_animation(self):
        self._stop_animation()
        name = self.animation_target.currentText()
        dialog = AnimationDialog(name, self._parameter_state().settings[name], self)
        if dialog.exec():
            self._apply_animation_settings(name, dialog.settings)

    def _apply_animation_settings(self, name, settings):
        self._stop_animation()
        state = self._parameter_state()
        state.settings[name] = settings
        previous = state.values[name]
        state.values[name] = max(settings.minimum, min(settings.maximum, previous))
        self._refresh_parameter_controls()
        if state.values[name] != previous:
            self._parameters_updated((name,))

    def _stop_animation(self, *_):
        self.animation_timer.stop()
        if self._playing:
            self._playing = False
            self.animation_play.setText("Play")
            self._buttons()
            if self._can_refresh_analysis() or self._can_refresh_calculus():
                self._schedule()

    def _toggle_animation(self):
        if self._playing:
            self._stop_animation()
            return
        if (
            not self._active
            or self._busy
            or not self.plot_button.isEnabled()
            or not self._parameter_editable()
        ):
            return
        name = self.animation_target.currentText()
        for row in self._parameter_rows():
            if row.visible_curve.isChecked() and self._uses_parameter(row, (name,)):
                break
        else:
            self.message.setText(f"Use parameter {name} in a visible expression before playing.")
            return
        self.timer.stop()
        self._playing = True
        self._animation_direction = 1
        self.animation_play.setText("Pause")
        self._start(False)

    def _advance_animation(self):
        if not self._playing or not self._active or self._busy:
            return
        name = self.animation_target.currentText()
        slider = self.parameters[name]
        next_frame = (
            self._parameter_state()
            .settings[name]
            .advance(slider.value(), self._animation_direction)
        )
        if next_frame is None:
            self._stop_animation()
            return
        value, self._animation_direction = next_frame
        self._animation_advancing = True
        try:
            slider.setValue(value)
        finally:
            self._animation_advancing = False
        self._start(False)

    def _changed(self, *, viewport=False):
        if self._suppress:
            return
        if not self._animation_advancing:
            self._stop_animation()
        if viewport:
            self._update_analysis_view()
        else:
            self._coverage = None
            self._analysis_cache = None
            self._analysis_pending = self.analyze_button.isChecked()
            self._analysis_view_only = False
            self._analysis_inputs_valid = False
            self._clear_landmarks()
            self._refresh_analysis_display()
        if viewport:
            self._update_calculus_view()
        else:
            self._invalidate_calculus_inputs()
        self._revision += 1
        self._result = None
        self._cancelled = False
        self.message.setStyleSheet("")
        self.message.setText(
            "Updating graph…"
            if self.live.isChecked()
            else "Viewport changed; plot to refresh samples."
            if viewport
            else "Inputs changed; plot when ready."
        )
        self._buttons()
        if self._busy and not self._superseding:
            self._superseding = True
            self.superseded.emit()
        self._schedule()

    def _schedule(self, *, navigation=False):
        if (
            self._active
            and (
                (self.live.isChecked() and self._result is None)
                or self._can_refresh_analysis()
                or self._can_refresh_calculus()
            )
            and not self._suppress
            and not self._busy
            and not self._playing
        ):
            if navigation:
                # Do not postpone an already scheduled refill on every mouse event.
                if not self.timer.isActive() or self.timer.remainingTime() > 90:
                    self.timer.start(90)
            else:
                self.timer.start(280)

    def _live_toggled(self, checked):
        self._stop_animation()
        self.timer.stop()
        self._schedule()

    def _can_refresh_analysis(self):
        return (
            self.analyze_button.isChecked()
            and self._analysis_pending
            and (self._result is not None or self._analysis_view_only)
        )

    def _launch_live(self):
        if not self._active or self._playing or self._busy:
            return
        if self.live.isChecked() and self._result is None:
            self._start(False)
        elif self._can_refresh_calculus():
            self._start_calculus()
        elif self._can_refresh_analysis():
            self._start_analysis()

    def _sync_bounds(self):
        xl, yl = self.canvas.get_view()
        bounds = (*xl, *yl)
        for box, value in zip(
            (self.lower, self.upper, self.y_lower, self.y_upper), bounds, strict=True
        ):
            if box.value() != round(value, box.decimals()):
                with QSignalBlocker(box):
                    box.setValue(value)

    def _bounds_changed(self):
        if self._suppress:
            return
        try:
            validate_viewport(self.lower.value(), self.upper.value())
        except ValueError as error:
            self.message.setText(str(error))
            return
        if self.y_lower.value() >= self.y_upper.value():
            self.message.setText("Y bounds must be increasing.")
            return
        self.canvas.set_view(
            (self.lower.value(), self.upper.value()), (self.y_lower.value(), self.y_upper.value())
        )

    def _view_changed(self):
        self._sync_bounds()
        new_x, new_y = self.canvas.get_view()
        if (new_x, new_y) == (self._last_x, self._last_y):
            return
        relations = []
        for row in self.rows:
            source = row.expression.text()
            if not row.visible_curve.isChecked() or not is_relation(source) or is_piecewise(source):
                continue
            try:
                if explicit_expression(source) is None:
                    relations.append(row)
            except InvalidExpression:
                # An unfinished relation has no valid geometry to preserve.
                continue
        viewport_dependent = any(
            row.visible_curve.isChecked()
            and row.expression.text().strip()
            and not is_parameter_path(row.expression.text())
            for row in self.rows
        )
        changed = (viewport_dependent and new_x != self._last_x) or (
            relations and new_y != self._last_y
        )
        self._last_x, self._last_y = new_x, new_y
        if changed:
            if self._buffer_navigation and self.live.isChecked() and not self._playing:
                self._buffered_view_changed()
                return
            self._coverage = None
            for row in relations:
                self.canvas.remove_curve(row.key)
            self._changed(viewport=True)
        else:
            self._restore_selected_landmark()

    def _covers(self, job, *, headroom=False):
        xl, yl = self.canvas.get_view()
        request = job.request
        return covers_view(
            (request.graph_lower, request.graph_upper), xl, MAX_X, headroom=headroom
        ) and (
            not job.needs_y
            or covers_view(
                (request.graph_y_lower, request.graph_y_upper), yl, MAX_Y, headroom=headroom
            )
        )

    def _buffered_view_changed(self):
        self._update_analysis_view()
        self._update_calculus_view()
        covered = self._coverage is not None and self._covers(self._coverage, headroom=True)
        if not covered:
            self._result = None
            self.message.setText("Updating graph… showing available samples.")
        self._cancelled = False
        # Existing graph jobs may finish during a gesture. Their input revision
        # remains valid; finish() checks coverage against the latest viewport.
        # Analysis depends on x coverage and source inputs, not the camera.
        # Let it finish and crop its results to the latest view; otherwise
        # every gesture kills the warm calculation process.
        if (
            self._job
            and self._job.visible_request is None
            and self._job.request.operation is not CalculationOperation.GRAPH_ANALYSIS
        ):
            self._revision += 1
            if not self._superseding:
                self._superseding = True
                self.superseded.emit()
        self._buttons()
        self._schedule(navigation=self._result is None or self._can_refresh_calculus())

    def _trace_toggled(self, checked):
        self.canvas.trace_enabled = checked
        self.message.setText(
            "Drag along a curve to trace its sampled coordinates."
            if checked
            else "Drag to pan · Scroll to zoom · Click a curve to pin a point"
        )

    def _clear_landmarks(self):
        self._analysis_keys = ()
        self._analysis_note = ""
        self._analysis_error = ""
        self._displayed_landmarks = ()
        self.canvas.set_landmarks(())
        self.analysis_panel.replace_points((), -1)
        self.analysis_panel.show_status(0, 0, pending=self.analyze_button.isChecked())

    def _select_landmark(self, index):
        self.analysis_panel.show_details(index)
        if index > 0:
            self.canvas.pin_landmark(index - 1, reveal=True)
            self._view_changed()
        else:
            self.canvas.clear_pin()
            if self.axes is not None:
                self.canvas.draw_idle()

    def _landmark_clicked(self, index):
        # A click already pinned the point. Synchronize the inspection controls
        # without triggering another pin or changing the camera.
        with QSignalBlocker(self.landmark_list):
            self.landmark_list.setCurrentIndex(index + 1 if self.landmark_list.count() else -1)
        self.analysis_panel.show_details(index + 1)

    def _restore_selected_landmark(self):
        index = self.landmark_list.currentIndex() - 1
        if not 0 <= index < len(self._displayed_landmarks):
            return
        point, _ = self._displayed_landmarks[index]
        xl, yl = self.canvas.get_view()
        if xl[0] <= point.x <= xl[1] and yl[0] <= point.y <= yl[1]:
            self.canvas.pin_landmark(index)

    def _toggle_calculus(self, shown):
        self.calculus_panel.setVisible(shown)
        if not shown:
            self._disable_calculus()
            if self._job and self._job.request.operation in CALCULUS_OPERATIONS:
                self.cancel_requested.emit()

    def _disable_calculus(self):
        self._calculus_plan = None
        self._calculus_pending = False
        self._calculus_coverage = None
        self._clear_calculus()

    def _calculus_controls_changed(self, *_):
        self._disable_calculus()
        if (
            self._job
            and self._job.request.operation in CALCULUS_OPERATIONS
            and not self._superseding
        ):
            self._superseding = True
            self.superseded.emit()

    def _clear_calculus(self):
        for key in self._calculus_keys:
            self.canvas.remove_curve(key)
        self._calculus_keys.clear()
        self.calculus_panel.show_result("")

    def _plan_sources(self, keys):
        rows = tuple(self._row(key) for key in keys)
        if any(
            row is None or not row.visible_curve.isChecked() or not row.expression.text().strip()
            for row in rows
        ):
            return None
        return tuple(self._expression(row.expression.text(), row) for row in rows)

    def _invalidate_calculus_inputs(self):
        plan = self._calculus_plan
        if plan is None:
            return
        sources = self._plan_sources(plan.keys)
        if sources is None:
            self._disable_calculus()
            return
        if sources != (plan.request.expression, *plan.request.graph_functions):
            self._calculus_pending = True
            self._calculus_coverage = None
            self._clear_calculus()

    def _update_calculus_view(self):
        if self._calculus_plan is None:
            return
        lo, hi = self.canvas.get_view()[0]
        if self._calculus_coverage is None:
            self._calculus_pending = True
        else:
            covered_lo, covered_hi, partial = self._calculus_coverage
            # Fast live derivatives and tangents use the same bounded
            # headroom/scale policy as source curves. Integrals/area stay exact-view.
            if self._buffer_calculus() and not partial:
                self._calculus_pending = not covers_view(
                    (covered_lo, covered_hi), (lo, hi), MAX_X, headroom=True
                )
                return
            # A tangent is a straight line: a covered subrange remains exact.
            # Curved overlays need finer samples when zooming in.
            self._calculus_pending = (
                (lo, hi) != (covered_lo, covered_hi)
                if partial
                or self._calculus_plan.request.operation is not CalculationOperation.GRAPH_TANGENT
                else not (covered_lo <= lo and hi <= covered_hi)
            )

    def _buffer_calculus(self):
        return (
            self._buffer_navigation
            and self.live.isChecked()
            and self._calculus_plan is not None
            and self._calculus_plan.request.operation
            in (CalculationOperation.GRAPH_DERIVATIVE, CalculationOperation.GRAPH_TANGENT)
        )

    def _can_refresh_calculus(self):
        return (
            self.calculus_toggle.isChecked()
            and self._calculus_plan is not None
            and self._calculus_pending
            and self._analysis_inputs_valid
        )

    def _calculus_point(self, key, x, _y):
        panel = self.calculus_panel
        if (
            not self.calculus_toggle.isChecked()
            or self._busy
            or panel.operation is not CalculationOperation.GRAPH_TANGENT
        ):
            return
        index = panel.source.findData(key)
        if index >= 0:
            panel.source.setCurrentIndex(index)
            panel.point.setText(f"{x:.10f}".rstrip("0").rstrip(".") or "0")

    def run_calculus(self):
        panel = self.calculus_panel
        if (
            not self._active
            or self._busy
            or not self._analysis_inputs_valid
            or not self.calculus_toggle.isChecked()
            or not panel.run.isEnabled()
        ):
            return
        row = self._row(panel.source.currentData())
        if row is None:
            return
        second = None
        if panel.operation is CalculationOperation.GRAPH_AREA:
            second = self._row(panel.second.currentData())
            if second is None or second.key == row.key:
                return
        self._stop_animation()
        self.timer.stop()
        self._disable_calculus()
        _, request, _ = self._capture()
        request = replace(
            request,
            operation=panel.operation,
            expression=self._expression(row.expression.text(), row),
            graph_functions=(self._expression(second.expression.text(), second),) if second else (),
            order=panel.order.value(),
            point=panel.point.text(),
            lower=panel.lower.text(),
            upper=panel.upper.text(),
        )
        keys = (row.key, second.key) if second else (row.key,)
        self._calculus_plan = GraphJob(self._revision, keys, request, (), False)
        self._calculus_pending = True
        self._start_calculus()

    def _start_calculus(self, *, exact_view=False):
        if not self._active or self._busy or not self._can_refresh_calculus():
            return
        plan = self._calculus_plan
        sources = self._plan_sources(plan.keys)
        if sources is None or any(key not in self._calculus_sources for key in plan.keys):
            self._disable_calculus()
            return
        self._stop_animation()
        self.timer.stop()
        lo, hi = self.canvas.get_view()[0]
        ylo, yhi = self.canvas.get_view()[1]
        request = replace(
            plan.request,
            expression=sources[0],
            graph_functions=sources[1:],
            graph_lower=float(lo),
            graph_upper=float(hi),
            graph_y_lower=float(ylo),
            graph_y_upper=float(yhi),
        )
        visible_request = request if self._buffer_calculus() else None
        if visible_request is not None and not exact_view:
            bounds = padded_bounds((lo, hi), MAX_X)
            request = replace(request, graph_lower=bounds[0], graph_upper=bounds[1])
        self._job = GraphJob(
            self._revision, plan.keys, request, (), False, visible_request=visible_request
        )
        self._calculus_plan = self._job
        self._busy = True
        self._cancelled = False
        self._buttons()
        self.cancel_button.show()
        self.cancel_button.setEnabled(True)
        self.message.setText("Calculating local visual calculus overlay…")
        self.requested.emit(request)

    def _retry_calculus(self, job):
        if self._calculus_plan is job and not self._cancelled:
            self._calculus_pending = True
            self._start_calculus(exact_view=True)

    def _finish_calculus(self, job, result):
        if self._calculus_plan is not job or not self.calculus_toggle.isChecked():
            return
        self._calculus_pending = False
        panel = self.calculus_panel
        self.message.setText(result.note or result.text)
        if result.status is not CalculationStatus.APPROXIMATE or result.graph_landmarks:
            if self._calculus_coverage is None:
                panel.show_result(result.text)
            # A failed viewport refresh must not remove previously valid geometry.
            return
        styles = {
            "Derivative": ("#6ED6A0", "--"),
            "Tangent": ("#75C9F0", "--"),
            "Tangent point": ("#75C9F0", "none"),
            "Positive integrand": ("#F5BE76", "-"),
            "Negative integrand": ("#F19DBE", "-"),
            "Between curves": ("#F5BE76", "-"),
        }
        if len(result.graph_series) > 2 or any(
            curve.expression not in styles or curve.error for curve in result.graph_series
        ):
            panel.show_result("Invalid visual calculus response.")
            return
        self._clear_calculus()
        panel.show_result(result.text)
        self._calculus_coverage = (
            job.request.graph_lower,
            job.request.graph_upper,
            any(curve.underresolved for curve in result.graph_series)
            or "Shading omitted" in result.note,
        )
        for index, curve in enumerate(result.graph_series, 1):
            key = -index
            color, style = styles[curve.expression]
            self.canvas.set_curve(
                key,
                curve.segments,
                color,
                relation=curve.relation,
                regions=curve.regions,
                style=style,
            )
            self._calculus_keys.append(key)

    def _disable_analysis(self):
        with QSignalBlocker(self.analyze_button):
            self.analyze_button.setChecked(False)
        self.analyze_button.setText("Analyze")
        self._analysis_cache = None
        self._analysis_pending = False
        self._analysis_view_only = False
        self._clear_landmarks()
        self.analysis_panel.reset_filters()
        self.analysis_panel.hide()

    def analyze(self, checked=True):
        if not checked:
            self._disable_analysis()
            if self._job and self._job.request.operation is CalculationOperation.GRAPH_ANALYSIS:
                self.cancel_requested.emit()
            self._buttons()
            return
        if not self._active or self._busy or not self._analysis_inputs_valid:
            self._disable_analysis()
            return
        with QSignalBlocker(self.analyze_button):
            self.analyze_button.setChecked(True)
        self.analyze_button.setText("Analyze on")
        self.analysis_panel.show()
        self._analysis_pending = True
        self._start_analysis()

    def _start_analysis(self):
        if not self._active or self._busy or not self.analyze_button.isChecked():
            return
        self._stop_animation()
        self.timer.stop()
        keys, request, colors = self._capture()
        if not keys:
            return
        request = replace(request, operation=CalculationOperation.GRAPH_ANALYSIS)
        self._job = GraphJob(self._revision, keys, request, colors, False)
        self._busy = True
        self._cancelled = False
        self._buttons()
        self.cancel_button.show()
        self.cancel_button.setEnabled(True)
        self.message.setText("Solving for graph landmarks locally…")
        self._analysis_error = ""
        self._refresh_analysis_display()
        self.requested.emit(request)

    def _show_analysis_points(self, points):
        points = tuple(points)
        if points == self._displayed_landmarks:
            return
        index = self.landmark_list.currentIndex() - 1
        selected = (
            self._displayed_landmarks[index]
            if 0 <= index < len(self._displayed_landmarks)
            else None
        )
        self._displayed_landmarks = points
        self.canvas.set_landmarks(points)
        index = points.index(selected) if selected in points else -1
        self.analysis_panel.replace_points(points, index)
        if index >= 0:
            self._restore_selected_landmark()

    def _refresh_analysis_display(self):
        if not self.analyze_button.isChecked():
            return
        # Source filters refer to stable row keys, never the temporary worker index.
        self.analysis_panel.set_sources(
            (row.key, n, row.expression.text())
            for n, row in enumerate(self.rows, 1)
            if row.visible_curve.isChecked() and row.expression.text().strip()
        )
        if self._analysis_cache is None:
            self._show_analysis_points(())
            self.analysis_panel.show_status(
                0, 0, pending=self._analysis_pending, error=self._analysis_error
            )
            return
        _, _, points, partial = self._analysis_cache
        lo, hi = self.canvas.get_view()[0]
        visible = tuple(
            (point, label)
            for point, label in points
            if (lo < point.x < hi if point.kind in ("minimum", "maximum") else lo <= point.x <= hi)
        )
        filtered = self.analysis_panel.filtered(visible, self._analysis_keys)
        self._show_analysis_points(filtered)
        self.analysis_panel.show_status(
            len(filtered),
            len(visible),
            partial=partial,
            pending=self._analysis_pending,
            note=self._analysis_note,
            error=self._analysis_error,
        )

    def _update_analysis_view(self):
        if not self.analyze_button.isChecked():
            return
        lo, hi = self.canvas.get_view()[0]
        if self._analysis_cache is not None:
            cached_lo, cached_hi, _, partial = self._analysis_cache
            self._analysis_pending = (
                (lo, hi) != (cached_lo, cached_hi)
                if partial
                else not (cached_lo <= lo and hi <= cached_hi)
            )
        else:
            self._analysis_pending = True
        self._analysis_view_only = self._analysis_inputs_valid
        self._refresh_analysis_display()
        self._restore_selected_landmark()

    def _finish_analysis(self, job, result):
        if not self.analyze_button.isChecked():
            return
        self._analysis_pending = False
        self._analysis_view_only = False
        if result.status is not CalculationStatus.APPROXIMATE or result.graph_series:
            self.message.setText(result.text)
            self._analysis_error = result.text
            self._refresh_analysis_display()
            return
        if any(
            row >= len(job.keys)
            or not job.request.graph_lower <= point.x <= job.request.graph_upper
            for point in result.graph_landmarks
            for row in point.rows
        ):
            self.message.setText("Invalid graph analysis response.")
            self._analysis_error = "Invalid graph analysis response."
            self._refresh_analysis_display()
            return
        points = []
        for point in result.graph_landmarks:
            numbers = ", ".join(
                str(self.rows.index(self._row(job.keys[i])) + 1) for i in point.rows
            )
            prefix = "≈ " if point.approximate else ""
            label = f"{point.kind.title()} · f{numbers}: {prefix}({point.exact_x}, {point.exact_y})"
            points.append((point, label))
        self._analysis_cache = (
            job.request.graph_lower,
            job.request.graph_upper,
            tuple(points),
            "Partial analysis" in result.note,
        )
        self._analysis_keys = job.keys
        self._analysis_note = result.note
        self._update_analysis_view()
        self.message.setText(f"{result.text}. {result.note}")

    def plot(self):
        self._stop_animation()
        self.timer.stop()
        self._start(True)

    def resample(self):
        self._stop_animation()
        self.timer.stop()
        self._start(False)

    def _start(self, record, *, exact_view=False):
        if not self._active:
            return
        if self._busy:
            if record:
                self._queued_manual = True
            return
        keys, request, colors = self._capture()
        if not keys:
            self.message.setText("Add or show a function to plot.")
            return
        self._result = None
        visible_request = None
        needs_y = False
        if self._buffer_navigation and self.live.isChecked() and not self._playing:
            visible_request = request
            for expression in request.graph_functions:
                try:
                    if not is_piecewise(expression) and not is_parameter_path(expression):
                        needs_y |= explicit_expression(expression) is None
                except InvalidExpression:
                    pass
            if not exact_view:
                xl = padded_bounds((request.graph_lower, request.graph_upper), MAX_X)
                yl = padded_bounds((request.graph_y_lower, request.graph_y_upper), MAX_Y)
                request = replace(
                    request,
                    graph_lower=xl[0],
                    graph_upper=xl[1],
                    graph_y_lower=yl[0] if needs_y else request.graph_y_lower,
                    graph_y_upper=yl[1] if needs_y else request.graph_y_upper,
                )
        self._job = GraphJob(
            self._revision, keys, request, colors, record, self._playing, visible_request, needs_y
        )
        self._request = visible_request or request
        self._busy = True
        self._cancelled = False
        self._buttons()
        self.cancel_button.show()
        self.cancel_button.setEnabled(True)
        self.message.setText(
            "Sampling next animation frame… showing last completed curve."
            if self._playing
            else "Sampling functions locally…"
        )
        self.requested.emit(request)

    def mark_cancelled(self):
        if self._job and self._job.request.operation is CalculationOperation.GRAPH_ANALYSIS:
            self._disable_analysis()
        elif self._job and self._job.request.operation in CALCULUS_OPERATIONS:
            self._disable_calculus()
        self._stop_animation()
        self.timer.stop()
        self._queued_manual = False
        self._cancelled = True
        self.cancel_button.setEnabled(False)

    def finish(self, result: CalculationResult) -> bool:
        job, self._job = self._job, None
        self._busy = False
        self._superseding = False
        self.cancel_button.hide()
        self._buttons()
        if job is None:
            return False
        stale = job.revision != self._revision
        if job.visible_request is not None:
            stale |= not self._covers(job)
        accepted = not stale and not self._cancelled
        if (
            accepted
            and job.request.operation is CalculationOperation.GRAPH
            and job.visible_request is not None
            and job.request != job.visible_request
            and result.status is not CalculationStatus.CANCELLED
            and (
                result.status is not CalculationStatus.APPROXIMATE
                or tuple(curve.expression for curve in result.graph_series)
                != job.request.graph_functions
                or any(curve.error or curve.underresolved for curve in result.graph_series)
            )
        ):
            # A wider domain can exhaust the existing mathematical budgets.
            # Retry only once with the latest exact viewport, retaining old geometry.
            revision = self._revision

            def retry():
                if (
                    self._active
                    and not self._busy
                    and revision == self._revision
                    and not self._cancelled
                ):
                    self._start(job.record, exact_view=True)

            QTimer.singleShot(0, retry)
            return False
        if accepted and job.request.operation in CALCULUS_OPERATIONS:
            if (
                self._calculus_plan is job
                and job.visible_request is not None
                and job.request != job.visible_request
                and result.status is not CalculationStatus.CANCELLED
                and (
                    result.status is not CalculationStatus.APPROXIMATE
                    or any(curve.underresolved or curve.error for curve in result.graph_series)
                )
            ):
                # A derivative may exceed sampling limits on the padded range.
                # Retry exact viewport, without replacing the last valid overlay.
                QTimer.singleShot(0, lambda: self._retry_calculus(job))
                return False
            self._finish_calculus(job, result)
            if job.visible_request is not None and self.canvas.get_view()[0] != (
                job.visible_request.graph_lower,
                job.visible_request.graph_upper,
            ):
                self._update_calculus_view()
        elif accepted and job.request.operation is CalculationOperation.GRAPH_ANALYSIS:
            self._finish_analysis(job, result)
        elif (
            accepted
            and result.status is CalculationStatus.APPROXIMATE
            and tuple(series.expression for series in result.graph_series)
            == job.request.graph_functions
        ):
            self._result = result
            self._coverage = (
                job
                if job.visible_request is not None
                and not any(curve.error or curve.underresolved for curve in result.graph_series)
                else None
            )
            self._analysis_inputs_valid = True
            self._calculus_sources = tuple(
                key
                for key, curve in zip(job.keys, result.graph_series, strict=True)
                if curve.relation == "function" and not curve.error
            )
            if self._calculus_plan and any(
                key not in self._calculus_sources for key in self._calculus_plan.keys
            ):
                self._disable_calculus()
            for key, curve in zip(job.keys, result.graph_series, strict=True):
                row = self._row(key)
                if row is not None:
                    self.canvas.set_curve(
                        key,
                        curve.segments,
                        row.color.currentData(),
                        relation=curve.relation,
                        regions=curve.regions,
                        endpoints=curve.endpoints,
                    )
                    row.set_note(curve.error or curve.note, error=bool(curve.error))
            self._restore_selected_landmark()
            self.message.setStyleSheet(
                f"color: {COLORS['warning']};"
                if any(s.underresolved or s.error for s in result.graph_series)
                else ""
            )
            self.message.setText(
                " ".join(
                    dict.fromkeys(
                        filter(
                            None, (result.note, *(s.error or s.note for s in result.graph_series))
                        )
                    )
                )
            )
        elif accepted:
            self._result = None
            self.message.setText(result.text)
        if job.animation:
            if not accepted or self._result is None:
                # A failed/stale frame must not leave the previous curve presented
                # as the current parameter value.
                self.canvas.clear_curves()
                self._coverage = None
                self._stop_animation()
            elif any(series.error for series in result.graph_series):
                self._stop_animation()
            elif self._playing:
                self.animation_timer.start(
                    self._parameter_state().settings[self.animation_target.currentText()].delay
                )
        if self._cancelled:
            self.message.setText("Calculation cancelled.")
        elif self._queued_manual:
            self._queued_manual = False
            QTimer.singleShot(0, self.plot)
        else:
            # A valid but older analysis may finish while source samples need a refill.
            needs_plot = (
                job.request.operation is CalculationOperation.GRAPH_ANALYSIS
                and self.live.isChecked()
                and self._result is None
            )
            if stale or (
                accepted
                and (needs_plot or self._can_refresh_analysis() or self._can_refresh_calculus())
            ):
                self._schedule(navigation=self._buffer_navigation and (stale or needs_plot))
        self._buttons()
        return accepted and job.record
