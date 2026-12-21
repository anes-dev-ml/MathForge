"""Independent, local 3D workspace using the shared calculation worker."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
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
from mathforge.engine.surfaces import SURFACE_SIZE
from mathforge.ui.theme import COLORS


class SurfaceCanvas(FigureCanvasQTAgg):
    def __init__(self):
        figure = Figure(facecolor=COLORS["background"])
        super().__init__(figure)
        self.setMinimumSize(200, 180)
        self.setAccessibleName("3D surface; drag to rotate, scroll to zoom")
        figure.subplots_adjust(left=0.02, right=0.98, bottom=0.03, top=0.98)
        self.axes = figure.add_subplot(projection="3d")
        self.axes.set_facecolor(COLORS["background"])
        self.axes.tick_params(colors=COLORS["muted"], labelsize=8)
        for axis, label in zip(
            (self.axes.xaxis, self.axes.yaxis, self.axes.zaxis), "xyz", strict=True
        ):
            axis.set_label_text(label, color=COLORS["text"])
            axis.set_pane_color((0.10, 0.12, 0.16, 0.7))
        self.palette = LinearSegmentedColormap.from_list(
            "forge", ["#6257B8", "#A5A6FF", "#D4B16A", "#FFF0B2"]
        )
        self.mesh = None
        self.artist = None
        self._zoom = 1.0
        self._fit_z = (-1.0, 1.0)
        self.mpl_connect("scroll_event", lambda e: self.zoom(1.12 if e.step > 0 else 1 / 1.12))
        self.reset_camera()

    def reset_camera(self):
        self._zoom = 1.0
        self.axes.view_init(elev=27, azim=-55)
        self.axes.set_box_aspect((1, 1, 0.8), zoom=self._zoom)
        self.draw_idle()

    def zoom(self, factor):
        self._zoom = min(1.8, max(0.5, self._zoom * factor))
        self.axes.set_box_aspect((1, 1, 0.8), zoom=self._zoom)
        self.draw_idle()

    def clear_mesh(self):
        if self.artist is not None:
            self.artist.remove()
            self.artist = None
        self.mesh = None
        self.draw_idle()

    def set_mesh(self, mesh, wireframe=False):
        self.clear_mesh()
        self.mesh = mesh
        x0, x1, y0, y1 = mesh.bounds
        x, y = np.meshgrid(np.linspace(x0, x1, SURFACE_SIZE), np.linspace(y0, y1, SURFACE_SIZE))
        z = np.array(mesh.values, dtype=float)
        points = np.stack((x, y, z), axis=-1)
        faces = np.stack(
            (points[:-1, :-1], points[:-1, 1:], points[1:, 1:], points[1:, :-1]), axis=2
        )[np.array(mesh.cells)]
        heights = faces[:, :, 2]
        lo, hi = float(heights.min()), float(heights.max())
        if hi - lo < 0.001:
            center = (lo + hi) / 2
            lo, hi = max(-MAX_Y, center - 1), min(MAX_Y, center + 1)
        self._fit_z = (lo, hi)
        self.artist = Poly3DCollection(faces, linewidths=0.35, axlim_clip=True)
        if wireframe:
            self.artist.set_facecolor((0, 0, 0, 0))
            self.artist.set_edgecolor(COLORS["accent"])
        else:
            self.artist.set_facecolor(self.palette((heights.mean(axis=1) - lo) / (hi - lo)))
            self.artist.set_edgecolor((0.08, 0.09, 0.12, 0.35))
        self.axes.add_collection3d(self.artist)
        self.axes.set_xlim(x0, x1)
        self.axes.set_ylim(y0, y1)
        self.fit_z()

    def fit_z(self):
        self.axes.set_zlim(*self._fit_z)
        self.draw_idle()


class SurfaceWorkspace(QWidget):
    requested = Signal(object)
    cancel_requested = Signal()

    def __init__(self):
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
        self.canvas = SurfaceCanvas()
        right.addWidget(self.canvas, 1)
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
            zlim = self.canvas.axes.get_zlim()
            self.canvas.set_mesh(self.canvas.mesh, self.style.currentIndex() == 1)
            self.canvas.axes.set_zlim(*zlim)
            self._sync_z()

    def _sync_z(self):
        lo, hi = self.canvas.axes.get_zlim()
        self.z_min.setValue(lo)
        self.z_max.setValue(hi)

    def _apply_z(self):
        try:
            validate_y_viewport(self.z_min.value(), self.z_max.value())
        except ValueError as error:
            self.message.setText(str(error))
            return
        self.canvas.axes.set_zlim(self.z_min.value(), self.z_max.value())
        self.canvas.draw_idle()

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
