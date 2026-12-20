"""Compact graph calculus controls; no mathematical evaluation in the UI."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from mathforge.application.calculator import CalculationOperation as Op

CALCULUS_OPERATIONS = (Op.GRAPH_DERIVATIVE, Op.GRAPH_TANGENT, Op.GRAPH_INTEGRAL)


class GraphCalculusPanel(QFrame):
    requested = Signal()
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("graphCalculusPanel")
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.source = QComboBox()
        self.source.setAccessibleName("Calculus source expression")
        self.source.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.source.setMinimumContentsLength(3)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Visual calculus operation")
        for label, op in zip(
            ("Derivative", "Tangent", "Integral"), CALCULUS_OPERATIONS, strict=True
        ):
            self.mode.addItem(label, op.value)
        self.run = QPushButton("Apply")
        self.run.setObjectName("primaryButton")
        self.run.clicked.connect(self.requested)
        layout.addWidget(self.source, 0, 0)
        layout.addWidget(self.mode, 0, 1)
        layout.addWidget(self.run, 0, 2)
        self.order = QSpinBox()
        self.order.setRange(1, 3)
        self.order.setPrefix("Order ")
        self.order.setAccessibleName("Derivative order")
        self.point = self._field("x = ", "0", "Tangent x point")
        self.lower = self._field("From", "-1", "Integral lower bound")
        self.upper = self._field("To", "1", "Integral upper bound")
        layout.addWidget(self.order, 1, 0, 1, 3)
        self.point_fields = QWidget()
        point_layout = QHBoxLayout(self.point_fields)
        point_layout.setContentsMargins(0, 0, 0, 0)
        point_layout.addWidget(QLabel("x ="))
        point_layout.addWidget(self.point, 1)
        self.integral_fields = QWidget()
        bounds = QHBoxLayout(self.integral_fields)
        bounds.setContentsMargins(0, 0, 0, 0)
        bounds.addWidget(QLabel("From"))
        bounds.addWidget(self.lower, 1)
        bounds.addWidget(QLabel("To"))
        bounds.addWidget(self.upper, 1)
        layout.addWidget(self.point_fields, 1, 0, 1, 3)
        layout.addWidget(self.integral_fields, 1, 0, 1, 3)
        self.output = QLineEdit()
        self.output.setReadOnly(True)
        self.output.setAccessibleName("Visual calculus result")
        self.output.setPlaceholderText("Select an explicit function and apply")
        layout.addWidget(self.output, 2, 0, 1, 3)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.source.currentIndexChanged.connect(self.changed)
        self.order.valueChanged.connect(self.changed)
        for field in (self.point, self.lower, self.upper):
            field.textChanged.connect(self.changed)
            field.returnPressed.connect(self.requested)
        self._mode_changed()

    @staticmethod
    def _field(hint, value, name):
        field = QLineEdit(value)
        field.setPlaceholderText(hint)
        field.setAccessibleName(name)
        field.setToolTip(name)
        field.setMaxLength(128)
        return field

    @property
    def operation(self):
        return Op(self.mode.currentData())

    def _mode_changed(self, *_):
        op = self.operation
        self.order.setVisible(op is Op.GRAPH_DERIVATIVE)
        self.point_fields.setVisible(op is Op.GRAPH_TANGENT)
        self.integral_fields.setVisible(op is Op.GRAPH_INTEGRAL)
        self.changed.emit()

    def set_sources(self, sources, *, enabled):
        previous = self.source.currentData()
        if tuple(self.source.itemData(i) for i in range(self.source.count())) != tuple(
            key for key, _ in sources
        ) or tuple(self.source.itemText(i) for i in range(self.source.count())) != tuple(
            label for _, label in sources
        ):
            with QSignalBlocker(self.source):
                self.source.clear()
                for key, label in sources:
                    self.source.addItem(label, key)
                index = self.source.findData(previous)
                if index >= 0:
                    self.source.setCurrentIndex(index)
        self.setEnabled(enabled)
        self.run.setEnabled(enabled and bool(sources))

    def show_result(self, text):
        self.output.setText(text)
        self.output.setToolTip(text)
        self.output.setCursorPosition(0)
