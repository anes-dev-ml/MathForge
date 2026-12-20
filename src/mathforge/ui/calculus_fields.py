"""Operation-specific inputs for real single-variable calculus."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QSpinBox, QWidget

from mathforge.application.calculator import CalculationOperation, CalculationRequest
from mathforge.engine.functions import VARIABLES


class CalculusFields(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(6)
        self.variable = QComboBox()
        self.variable.addItems(VARIABLES)
        self.order = QSpinBox()
        self.order.setRange(1, 10)
        self.lower = QLineEdit("0")
        self.upper = QLineEdit("1")
        self.point = QLineEdit("0")
        self.point.setPlaceholderText("e.g. 0, pi/2, oo")
        self.direction = QComboBox()
        for title, value in (("Both sides", "both"), ("Left", "left"), ("Right", "right")):
            self.direction.addItem(title, value)

        self._labels = {}
        for widget, title, row, column in (
            (self.variable, "Variable (real)", 0, 0),
            (self.order, "Derivative order", 0, 1),
            (self.lower, "Lower bound", 0, 1),
            (self.upper, "Upper bound", 0, 2),
            (self.point, "Approach point", 0, 1),
            (self.direction, "Direction", 0, 2),
        ):
            label = QLabel(title)
            label.setBuddy(widget)
            widget.setAccessibleName(title)
            self._labels[widget] = label
            layout.addWidget(label, row * 2, column)
            layout.addWidget(widget, row * 2 + 1, column)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 1)
        self.variable.currentIndexChanged.connect(lambda _value: self.changed.emit())
        self.order.valueChanged.connect(lambda _value: self.changed.emit())
        self.lower.textChanged.connect(lambda _value: self.changed.emit())
        self.upper.textChanged.connect(lambda _value: self.changed.emit())
        self.point.textChanged.connect(lambda _value: self.changed.emit())
        self.direction.currentIndexChanged.connect(lambda _value: self.changed.emit())
        self.configure(CalculationOperation.DERIVATIVE)

    def configure(self, operation: CalculationOperation) -> None:
        visible = {self.variable}
        if operation is CalculationOperation.DERIVATIVE:
            visible.add(self.order)
        elif operation is CalculationOperation.DEFINITE_INTEGRAL:
            visible.update((self.lower, self.upper))
        elif operation in (CalculationOperation.LIMIT, CalculationOperation.LIMIT_LHOPITAL):
            visible.update((self.point, self.direction))
        for widget, label in self._labels.items():
            widget.setVisible(widget in visible)
            label.setVisible(widget in visible)

    def request(self, expression: str, operation: CalculationOperation) -> CalculationRequest:
        return CalculationRequest(
            expression,
            operation,
            variable=self.variable.currentText(),
            order=self.order.value(),
            lower=self.lower.text() if operation is CalculationOperation.DEFINITE_INTEGRAL else "",
            upper=self.upper.text() if operation is CalculationOperation.DEFINITE_INTEGRAL else "",
            point=self.point.text()
            if operation in (CalculationOperation.LIMIT, CalculationOperation.LIMIT_LHOPITAL)
            else "",
            direction=self.direction.currentData()
            if operation in (CalculationOperation.LIMIT, CalculationOperation.LIMIT_LHOPITAL)
            else "both",
        )
