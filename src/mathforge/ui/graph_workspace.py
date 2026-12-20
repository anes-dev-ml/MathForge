"""Interactive graph presentation. The worker owns all mathematical sampling."""

from contextlib import ExitStack

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)
from mathforge.engine.graphing import MAX_GRAPH_FUNCTIONS, MAX_X, MIN_WIDTH, validate_viewport
from mathforge.ui.theme import COLORS

CURVE_COLORS = (
    ("Lavender", "#A5A6FF"),
    ("Mint", "#6ED6A0"),
    ("Gold", "#F5BE76"),
    ("Pink", "#F19DBE"),
    ("Sky", "#75C9F0"),
    ("Coral", "#FF818B"),
)


class GraphToolbar(NavigationToolbar2QT):
    """Only navigation actions; the graph remains entirely local."""

    toolitems = tuple(
        item
        for item in NavigationToolbar2QT.toolitems
        if item[0] in ("Home", "Back", "Forward", "Pan", "Zoom")
    )


class GraphWorkspace(QWidget):
    requested = Signal(object)
    cancel_requested = Signal()
    save_preset_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("workspace")
        self._busy = False
        self._result: CalculationResult | None = None
        self._request: CalculationRequest | None = None
        self._active_slots: tuple[int, ...] = ()
        self._rendering = False
        self._preserve_y: tuple[float, float] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 16, 36, 16)
        layout.setSpacing(10)
        title = QLabel("Graphing")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.controls = QFrame()
        self.controls.setObjectName("card")
        fields = QGridLayout(self.controls)
        fields.setContentsMargins(16, 12, 16, 12)
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(8)
        self.inputs = []
        self.colors = []
        for index in range(MAX_GRAPH_FUNCTIONS):
            expression = QLineEdit()
            expression.setAccessibleName(f"Function {index + 1}")
            expression.setObjectName("graphFunctionInput")
            expression.setPlaceholderText(("sin(x)", "cos(x)", "x^2", "1/x")[index])
            expression.setMaxLength(512)
            color = QComboBox()
            color.setAccessibleName(f"Color for function {index + 1}")
            for name, value in CURVE_COLORS:
                color.addItem(name, value)
            color.setCurrentIndex(index)
            label = QLabel(f"f{index + 1}(x)")
            label.setBuddy(expression)
            row, col = divmod(index, 2)
            fields.addWidget(label, row * 2, col * 2, 1, 2)
            fields.addWidget(expression, row * 2 + 1, col * 2)
            fields.addWidget(color, row * 2 + 1, col * 2 + 1)
            fields.setColumnStretch(col * 2, 1)
            expression.textChanged.connect(self._invalidate)
            expression.returnPressed.connect(self.plot)
            color.currentIndexChanged.connect(self._recolor)
            self.inputs.append(expression)
            self.colors.append(color)

        self.lower = self._bound(-10.0, "Minimum x")
        self.upper = self._bound(10.0, "Maximum x")
        for col, (name, widget) in enumerate(
            (("Minimum x", self.lower), ("Maximum x", self.upper))
        ):
            label = QLabel(name)
            label.setBuddy(widget)
            fields.addWidget(label, 4, col * 2, 1, 2)
            fields.addWidget(widget, 5, col * 2, 1, 2)
            widget.valueChanged.connect(self._invalidate)
        self.plot_button = QPushButton("Plot functions")
        self.plot_button.setObjectName("primaryButton")
        self.plot_button.clicked.connect(self.plot)
        fields.addWidget(self.plot_button, 6, 0, 1, 3)
        self.save_button = QPushButton("Save preset")
        self.save_button.clicked.connect(self.save_preset_requested.emit)
        fields.addWidget(self.save_button, 6, 3)
        layout.addWidget(self.controls)

        self.message = QLabel()
        self.message.setObjectName("muted")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        self.figure = Figure(figsize=(8, 3.0), facecolor=COLORS["panel"], layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setAccessibleName("Interactive graph")
        self.canvas.setMinimumHeight(300)
        self.axes = self.figure.add_subplot()
        self.toolbar = GraphToolbar(self.canvas, self, coordinates=False)
        tools = QHBoxLayout()
        tools.addWidget(self.toolbar, 1)
        self.resample_button = QPushButton("Resample view")
        self.resample_button.clicked.connect(self.resample)
        tools.addWidget(self.resample_button)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_requested.emit)
        self.cancel_button.hide()
        tools.addWidget(self.cancel_button)
        layout.addLayout(tools)
        layout.addWidget(self.canvas, 1)

        self.cursor = QLabel("Move the pointer over the graph to inspect coordinates.")
        self.cursor.setObjectName("muted")
        self.cursor.setWordWrap(True)
        layout.addWidget(self.cursor)
        self.canvas.mpl_connect("motion_notify_event", self._inspect)
        self.inputs[0].setText("sin(x)")
        self._invalidate()

    @staticmethod
    def _bound(value: float, name: str) -> QDoubleSpinBox:
        widget = QDoubleSpinBox()
        widget.setRange(-MAX_X, MAX_X)
        widget.setDecimals(3)
        widget.setValue(value)
        widget.setAccessibleName(name)
        return widget

    def _invalidate(self, *_args) -> None:
        if self._busy:
            return
        self._result = None
        self._request = None
        self._active_slots = ()
        self._draw()
        self.message.setStyleSheet("")
        self.message.setText("Enter up to four real functions of x. Use explicit multiplication.")
        self.plot_button.setEnabled(any(field.text().strip() for field in self.inputs))
        self.save_button.setEnabled(self.plot_button.isEnabled())
        self.resample_button.setEnabled(False)
        self.toolbar.setEnabled(False)

    def _recolor(self, *_args) -> None:
        if self._result is not None and not self._busy:
            self._draw(view=(self.axes.get_xlim(), self.axes.get_ylim()))
            self._view_changed(self.axes)

    def capture(self) -> tuple[CalculationRequest, tuple[str, ...]]:
        slots = tuple(i for i, field in enumerate(self.inputs) if field.text().strip())
        request = CalculationRequest(
            "",
            CalculationOperation.GRAPH,
            graph_functions=tuple(self.inputs[i].text().strip() for i in slots),
            graph_lower=self.lower.value(),
            graph_upper=self.upper.value(),
        )
        return request, tuple(self.colors[i].currentData() for i in slots)

    def restore(self, request: CalculationRequest, colors: tuple[str, ...]) -> None:
        # Restore the draft only; the graph must be explicitly recalculated.
        with ExitStack() as stack:
            for widget in (*self.inputs, *self.colors, self.lower, self.upper):
                stack.enter_context(QSignalBlocker(widget))
            for i, field in enumerate(self.inputs):
                field.setText(
                    request.graph_functions[i] if i < len(request.graph_functions) else ""
                )
                index = self.colors[i].findData(colors[i]) if i < len(colors) else -1
                self.colors[i].setCurrentIndex(index if index >= 0 else i)
            self.lower.setValue(request.graph_lower)
            self.upper.setValue(request.graph_upper)
        self._invalidate()

    def plot(self) -> None:
        self._start(self.lower.value(), self.upper.value())

    def resample(self) -> None:
        if self._result is None or self._busy:
            return
        lower, upper = self.axes.get_xlim()
        # Match the three-decimal controls and reject out-of-range instead of clamping silently.
        lower, upper = round(float(lower), 3), round(float(upper), 3)
        try:
            validate_viewport(lower, upper)
        except ValueError as error:
            self.message.setText(str(error))
            return
        with QSignalBlocker(self.lower), QSignalBlocker(self.upper):
            self.lower.setValue(lower)
            self.upper.setValue(upper)
        self._start(lower, upper, preserve_y=self.axes.get_ylim())

    def _start(self, lower: float, upper: float, preserve_y=None) -> None:
        if self._busy:
            return
        slots = tuple(index for index, field in enumerate(self.inputs) if field.text().strip())
        if not slots:
            return
        try:
            validate_viewport(lower, upper)
        except ValueError as error:
            self.message.setText(str(error))
            return
        self._active_slots = slots
        self._request = CalculationRequest(
            "",
            CalculationOperation.GRAPH,
            graph_functions=tuple(self.inputs[index].text().strip() for index in slots),
            graph_lower=lower,
            graph_upper=upper,
        )
        self._preserve_y = preserve_y
        self._result = None
        self._busy = True
        self.controls.setEnabled(False)
        self.toolbar.setEnabled(False)
        self.resample_button.setEnabled(False)
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        self._draw()
        self.message.setStyleSheet("")
        self.message.setText("Sampling functions locally…")
        self.requested.emit(self._request)

    def finish(self, result: CalculationResult) -> None:
        self._busy = False
        self.controls.setEnabled(True)
        self.cancel_button.hide()
        self.plot_button.setEnabled(any(field.text().strip() for field in self.inputs))
        self.save_button.setEnabled(self.plot_button.isEnabled())
        expected = self._request.graph_functions if self._request else ()
        if (
            result.status is CalculationStatus.APPROXIMATE
            and tuple(series.expression for series in result.graph_series) == expected
        ):
            self._result = result
            self._draw(preserve_y=self._preserve_y)
            self.toolbar.setEnabled(True)
            if any(series.underresolved for series in result.graph_series):
                self.message.setStyleSheet(f"color: {COLORS['warning']};")
            self.message.setText(self._result_message())
        else:
            self._result = None
            self._draw()
            self.message.setText(
                "Unexpected graph response."
                if result.status is CalculationStatus.APPROXIMATE
                else result.text
            )
        self._preserve_y = None

    def _result_message(self) -> str:
        if self._result is None:
            return ""
        notes = [self._result.note, "Initial y fit may crop extreme values."]
        for slot, series in zip(self._active_slots, self._result.graph_series, strict=True):
            if series.note:
                notes.append(f"f{slot + 1}: {series.note}")
        return " ".join(notes)

    def _draw(self, *, view=None, preserve_y=None) -> None:
        self._rendering = True
        try:
            ax = self.axes
            ax.clear()
            ax.set_facecolor(COLORS["input"])
            ax.tick_params(colors=COLORS["muted"], labelsize=9)
            for spine in ax.spines.values():
                spine.set_color(COLORS["border"])
            ax.grid(color=COLORS["border"], linewidth=0.65)
            ax.axhline(0, color=COLORS["muted"], linewidth=0.8, alpha=0.7)
            ax.axvline(0, color=COLORS["muted"], linewidth=0.8, alpha=0.7)
            ax.set_xlabel("x", color=COLORS["muted"])
            ax.set_ylabel("y", color=COLORS["muted"])
            xlim = (-10.0, 10.0)
            ylim = (-10.0, 10.0)
            if self._request:
                xlim = (self._request.graph_lower, self._request.graph_upper)
            values = []
            if self._result:
                for slot, series in zip(self._active_slots, self._result.graph_series, strict=True):
                    for index, segment in enumerate(series.segments):
                        xs, ys = zip(*segment, strict=True)
                        values.extend(ys)
                        ax.plot(
                            xs,
                            ys,
                            color=self.colors[slot].currentData(),
                            linewidth=1.8,
                            marker="o" if len(segment) == 1 else None,
                            label=f"f{slot + 1}" if index == 0 else "_nolegend_",
                        )
                if values:
                    legend = ax.legend(
                        loc="upper right",
                        facecolor=COLORS["panel"],
                        edgecolor=COLORS["border"],
                        labelcolor=COLORS["text"],
                    )
                    legend.set_draggable(False)
                    # Robust initial fit: a few near-pole samples should not flatten the graph.
                    ordered = sorted(values)
                    lo = ordered[int((len(ordered) - 1) * 0.02)]
                    hi = ordered[int((len(ordered) - 1) * 0.98)]
                    pad = max((hi - lo) * 0.1, 0.5)
                    ylim = (lo - pad, hi + pad)
            if view is not None:
                xlim, ylim = view
            elif preserve_y is not None:
                ylim = preserve_y
            ax.set_xlim(*xlim)
            ax.set_ylim(*ylim)
            ax.callbacks.connect("xlim_changed", self._view_changed)
            self.toolbar.update()
            self.canvas.draw_idle()
        finally:
            self._rendering = False

    def _view_changed(self, _axes) -> None:
        if self._rendering or self._result is None or self._request is None:
            return
        lower, upper = self.axes.get_xlim()
        changed = (
            abs(lower - self._request.graph_lower) >= MIN_WIDTH / 2
            or abs(upper - self._request.graph_upper) >= MIN_WIDTH / 2
        )
        self.resample_button.setEnabled(changed and not self._busy)
        self.message.setText(
            "Viewport changed; resample view for fresh points. " + self._result_message()
            if changed
            else self._result_message()
        )

    def _inspect(self, event) -> None:
        if event.inaxes is self.axes and event.xdata is not None and event.ydata is not None:
            self.cursor.setText(f"Cursor: x = {event.xdata:.6g}    y = {event.ydata:.6g}")
        else:
            self.cursor.setText("Move the pointer over the graph to inspect coordinates.")
