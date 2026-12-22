"""Independent, local 3D workspace using the shared calculation worker."""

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
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationStatus,
)
from mathforge.engine.graphing import MAX_X, MAX_Y, validate_viewport, validate_y_viewport
from mathforge.engine.surfaces import (
    MAX_SURFACES,
    SURFACE_COLORS,
    SURFACE_SIZES,
    SurfaceScene,
    SurfaceSpec,
)
from mathforge.ui.surface_canvas import SurfaceCanvas
from mathforge.ui.surface_renderer import SurfaceLayer, SurfaceRenderer


class SurfaceRow(QFrame):
    def __init__(self, key, expression, color_index):
        super().__init__()
        self.key = key
        self.mesh = None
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
        self.expression.setPlaceholderText("e.g. x^2+y^2")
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
        self._busy = False
        self._cancelled = False
        self._queue = []
        self._active_row = None
        self._auto_fit = True
        self.rows = []
        self._next_key = 0
        self._restoring = False
        self._active = True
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
        left.addWidget(QLabel("Surfaces  z = f(x, y)"))
        self.rows_scroll = QScrollArea()
        self.rows_scroll.setWidgetResizable(True)
        self.rows_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        row_content = QWidget()
        self.rows_layout = QVBoxLayout(row_content)
        self.rows_layout.setContentsMargins(0, 0, 4, 0)
        self.rows_layout.setSpacing(6)
        self.rows_layout.addStretch()
        self.rows_scroll.setWidget(row_content)
        left.addWidget(self.rows_scroll, 1)
        self.add_button = QPushButton("+ Surface")
        self.add_button.clicked.connect(self._add_surface)
        left.addWidget(self.add_button)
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
        ):
            self.examples.addItem(name, value)
        self.examples.activated.connect(
            lambda _: self.expression.setText(self.examples.currentData())
        )
        left.addWidget(self.examples)
        self.bounds_toggle = QPushButton("X/Y bounds")
        self.bounds_toggle.setCheckable(True)
        left.addWidget(self.bounds_toggle)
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
        left.addWidget(self.bounds_panel)
        self.bounds_panel.hide()
        self.bounds_toggle.toggled.connect(self.bounds_panel.setVisible)
        quality_row = QHBoxLayout()
        self.quality = QComboBox()
        for name, size in zip(("Standard", "Fine", "High"), SURFACE_SIZES, strict=True):
            self.quality.addItem(f"{name} · {size} × {size}", size)
        self.quality.setAccessibleName("Sampling quality")
        self.quality.setToolTip("High quality increases sampling, memory and rendering cost.")
        self.quality.currentIndexChanged.connect(self._invalidate_quality)
        quality_row.addWidget(self.quality, 1)
        self.live = QCheckBox("Live")
        self.live.toggled.connect(self._live_toggled)
        quality_row.addWidget(self.live)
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
        self.panel_toggle = QPushButton("Expressions")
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
        z_tools = QHBoxLayout()
        self.z_min = self._bound("Z min", -1, MAX_Y)
        self.z_max = self._bound("Z max", 1, MAX_Y)
        for label, widget in (("Z min", self.z_min), ("Z max", self.z_max)):
            z_tools.addWidget(QLabel(label))
            z_tools.addWidget(widget, 1)
        apply_z = QPushButton("Apply")
        apply_z.clicked.connect(self._apply_z)
        z_tools.addWidget(apply_z)
        fit_z = QPushButton("Fit Z")
        fit_z.clicked.connect(self._fit_z)
        z_tools.addWidget(fit_z)
        right.addLayout(z_tools)
        self.message = QLabel("Drag to rotate · Scroll to zoom · Plot to sample")
        self.message.setWordWrap(True)
        self.message.setObjectName("muted")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.message)
        root.addLayout(right, 1)

    def _choose_renderer(self, prefer_gpu: bool) -> SurfaceRenderer:
        if prefer_gpu:
            try:
                from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas

                canvas = GpuSurfaceCanvas()
            except (ImportError, OSError, RuntimeError) as error:
                self._show_renderer_status(f"Using Matplotlib: GPU unavailable ({error}).")
            else:
                self._gpu_active = True
                canvas.rendering_failed.connect(
                    self._fallback_to_matplotlib, Qt.ConnectionType.QueuedConnection
                )
                self._show_renderer_status("Experimental GPU renderer · world-coordinate axes")
                return canvas
        return SurfaceCanvas()

    def _show_renderer_status(self, message: str):
        self.renderer_status.setText(message)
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
        self._show_renderer_status(
            f"Using Matplotlib: {reason} Camera reset; surfaces and Z limits retained."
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
        if hasattr(self, "save_button"):
            self._update_plot_button()
            self._schedule_live()
        return row

    def remove_row(self, row):
        if self._busy or row not in self.rows or row is self.rows[0]:
            return
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self._row_buttons()
        self._restyle()
        self._update_plot_button()

    def _row_buttons(self):
        for index, row in enumerate(self.rows, 1):
            row.label.setText(f"Surface {index}")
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

    def _invalidate_row(self, row):
        row.mesh = None
        row.note.setText("Changed; plot to sample." if row.expression.text().strip() else "")
        self._render()
        self._update_plot_button()
        self._schedule_live()

    def _invalidate(self, *_):
        for row in self.rows:
            row.mesh = None
            row.note.clear()
        self._render()
        self.message.setText("Bounds changed; plot to sample.")
        self._update_plot_button()
        self._schedule_live()

    def _invalidate_quality(self):
        self._invalidate()
        self.message.setText("Quality changed; plot to sample.")

    def set_active(self, active):
        self._active = active
        if not active:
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
                )
                for row in self.rows
            ),
            tuple(box.value() for box in self.bounds),
            self.quality.currentData(),
            None if self._auto_fit else self.canvas.get_z_limits(),
        )
        return CalculationRequest("", CalculationOperation.SURFACE, surface_scene=scene)

    def restore(self, request):
        scene = request.surface_scene
        if self._busy or scene is None:
            return
        self._live_timer.stop()
        self._restoring = True
        try:
            for row in self.rows[1:]:
                self.rows_layout.removeWidget(row)
                row.hide()
                row.deleteLater()
            self.rows = self.rows[:1]
            first = self.rows[0]
            for index, spec in enumerate(scene.rows):
                row = first if index == 0 else self.add_row()
                row.mesh = None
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
        self._update_plot_button()
        self.message.setText("Scene restored; plot to sample.")

    def _restyle(self, *_):
        self._render()

    def _update_plot_button(self):
        enabled = not self._busy and any(row.expression.text().strip() for row in self.rows)
        self.plot_button.setEnabled(enabled)
        self.save_button.setEnabled(enabled)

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

    def _fit_z(self):
        self._auto_fit = True
        self.canvas.fit_z()
        self._sync_z()

    def plot(self):
        self._live_timer.stop()
        if self._busy:
            return
        x0, x1, y0, y1 = (box.value() for box in self.bounds)
        try:
            validate_viewport(x0, x1)
            validate_viewport(y0, y1)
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
        )
        row.note.setText("Sampling…")
        self.message.setText(f"Sampling {row.label.text().lower()} locally…")
        self.requested.emit(self._request)

    def _set_busy(self, busy):
        self._busy = busy
        for widget in (self.examples, self.quality, self.live, *self.bounds):
            widget.setEnabled(not busy)
        for row in self.rows:
            row.expression.setEnabled(not busy)
            row.remove.setEnabled(not busy)
        self._row_buttons()
        self._update_plot_button()
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)

    def mark_cancelled(self):
        self._cancelled = True
        self.cancel_button.setEnabled(False)

    def finish(self, result):
        request, self._request = self._request, None
        row = self._active_row
        if self._cancelled or result.status is CalculationStatus.CANCELLED:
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
            and len(mesh.values) == request.surface_size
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
            row.note.setText(
                result.text
                if result.status is not CalculationStatus.APPROXIMATE
                else "Invalid surface response."
            )
        if row is not None:
            self.message.setText(row.note.text())
        self._launch_next()
