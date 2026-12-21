"""Independent, local 3D workspace using the shared calculation worker."""

from PySide6.QtCore import Qt, Signal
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
    CalculationStatus,
)
from mathforge.engine.graphing import MAX_X, MAX_Y, validate_viewport, validate_y_viewport
from mathforge.ui.surface_canvas import SurfaceCanvas
from mathforge.ui.surface_renderer import SurfaceRenderer


class SurfaceWorkspace(QWidget):
    requested = Signal(object)
    cancel_requested = Signal()

    def __init__(self, renderer: SurfaceRenderer | None = None, *, prefer_gpu: bool = False):
        super().__init__()
        self.setObjectName("workspace")
        self._request = None
        self._busy = False
        self._cancelled = False
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        controls = QFrame()
        controls.setFixedWidth(224)
        left = QVBoxLayout(controls)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(5)
        left.addWidget(QLabel("Surface  z = f(x, y)"))
        self.expression = QLineEdit("sin(x)*cos(y)")
        self.expression.setMaxLength(512)
        self.expression.setAccessibleName("Surface expression")
        self.expression.setPlaceholderText("e.g. sin(x)*cos(y)")
        self.expression.returnPressed.connect(self.plot)
        self.expression.textChanged.connect(self._invalidate)
        left.addWidget(self.expression)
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
        fields = QGridLayout()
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
        left.addLayout(fields)
        self.plot_button = QPushButton("Plot surface")
        self.plot_button.setObjectName("primaryButton")
        self.plot_button.clicked.connect(self.plot)
        left.addWidget(self.plot_button)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.cancel_button.hide()
        left.addWidget(self.cancel_button)
        left.addStretch()
        root.addWidget(controls)
        right = QVBoxLayout()
        tools = QHBoxLayout()
        self.style = QComboBox()
        self.style.addItems(["Surface", "Wireframe"])
        self.style.setAccessibleName("Surface rendering mode")
        self.style.currentIndexChanged.connect(self._restyle)
        tools.addWidget(self.style)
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
                self._show_renderer_status(
                    "Experimental GPU renderer · normalized grid (not world-unit ticks)"
                )
                return canvas
        return SurfaceCanvas()

    def _show_renderer_status(self, message: str):
        self.renderer_status.setText(message)
        self.renderer_status.show()

    def _fallback_to_matplotlib(self, reason: str):
        if not self._gpu_active:
            return
        old = self.canvas
        mesh = old.mesh
        limits = old.get_z_limits()
        replacement = SurfaceCanvas()
        if mesh is not None:
            replacement.set_mesh(mesh, self.style.currentIndex() == 1)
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
            f"Using Matplotlib: {reason} Camera reset; surface and Z limits retained."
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

    def _invalidate(self, *_):
        self.canvas.clear_mesh()
        self.message.setText("Inputs changed; plot to sample.")
        self.plot_button.setEnabled(bool(self.expression.text().strip()) and not self._busy)

    def _restyle(self, *_):
        if self.canvas.mesh is not None:
            self.canvas.set_wireframe(self.style.currentIndex() == 1)
            self._sync_z()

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
        self.canvas.set_z_limits(self.z_min.value(), self.z_max.value())

    def _fit_z(self):
        self.canvas.fit_z()
        self._sync_z()

    def plot(self):
        if self._busy or not self.expression.text().strip():
            return
        x0, x1, y0, y1 = (box.value() for box in self.bounds)
        try:
            validate_viewport(x0, x1)
            validate_viewport(y0, y1)
        except ValueError as error:
            self.message.setText(str(error))
            return
        self._request = CalculationRequest(
            self.expression.text(),
            CalculationOperation.SURFACE,
            graph_lower=x0,
            graph_upper=x1,
            graph_y_lower=y0,
            graph_y_upper=y1,
        )
        self._cancelled = False
        self.canvas.clear_mesh()
        self._set_busy(True)
        self.message.setText("Sampling the surface locally…")
        self.requested.emit(self._request)

    def _set_busy(self, busy):
        self._busy = busy
        for widget in (self.expression, self.examples, *self.bounds, self.plot_button):
            widget.setEnabled(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)

    def mark_cancelled(self):
        self._cancelled = True
        self.cancel_button.setEnabled(False)

    def finish(self, result):
        request, self._request = self._request, None
        self._set_busy(False)
        if self._cancelled:
            self.message.setText("Calculation cancelled.")
            return
        mesh = result.surface
        if (
            request is not None
            and result.status is CalculationStatus.APPROXIMATE
            and mesh is not None
            and mesh.expression == request.expression
            and mesh.bounds
            == (
                request.graph_lower,
                request.graph_upper,
                request.graph_y_lower,
                request.graph_y_upper,
            )
        ):
            self.canvas.set_mesh(mesh, self.style.currentIndex() == 1)
            self._sync_z()
            self.message.setText(result.note)
        else:
            self.message.setText(
                result.text
                if result.status is not CalculationStatus.APPROXIMATE
                else "Invalid surface response."
            )
