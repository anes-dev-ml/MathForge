"""Operation-specific inputs for advanced mathematical tools."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QSpinBox, QWidget

from mathforge.application.calculator import CalculationOperation, CalculationRequest
from mathforge.engine.advanced import PARAMETER_OPERATIONS, AdvancedOperation
from mathforge.engine.functions import VARIABLES

OPERATIONS = (
    ("Taylor / Maclaurin polynomial", CalculationOperation.TAYLOR, "e.g. exp(x)"),
    ("Finite sequence", CalculationOperation.SEQUENCE, "e.g. x^2"),
    ("Finite summation", CalculationOperation.SUMMATION, "e.g. x^2"),
    ("Vector dot product", CalculationOperation.VECTOR_DOT, "e.g. 1,2,3 ; 4,5,6"),
    ("Vector cross product", CalculationOperation.VECTOR_CROSS, "e.g. 1,0,0 ; 0,1,0"),
    ("Vector norm", CalculationOperation.VECTOR_NORM, "e.g. 3,4"),
    ("Complex arithmetic", CalculationOperation.COMPLEX, "e.g. (1+2*i)/(3-i)"),
    ("Combinations (n choose r)", CalculationOperation.COMBINATIONS, "e.g. 10,3"),
    ("Permutations (nPr)", CalculationOperation.PERMUTATIONS, "e.g. 10,3"),
    ("Descriptive statistics", CalculationOperation.STATISTICS, "e.g. 1,2,3,4,5"),
    ("Numerical definite integral", CalculationOperation.NUMERIC_INTEGRAL, "e.g. exp(-x^2)"),
    ("Numerical root (bisection)", CalculationOperation.NUMERIC_ROOT, "e.g. cos(x)-x"),
)
PLACEHOLDERS = {operation: placeholder for _, operation, placeholder in OPERATIONS}


class AdvancedFields(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.variable = QComboBox()
        self.variable.addItems(VARIABLES)
        self.order = QSpinBox()
        self.order.setRange(1, 10)
        self.order.setValue(5)
        self.point = QLineEdit("0")
        self.lower = QLineEdit("0")
        self.upper = QLineEdit("1")
        self.labels = {}
        for col, widget, name in (
            (0, self.variable, "Variable"),
            (1, self.order, "Degree"),
            (2, self.point, "Center"),
            (1, self.lower, "Start"),
            (2, self.upper, "End"),
        ):
            label = QLabel(name)
            label.setBuddy(widget)
            widget.setAccessibleName(name)
            layout.addWidget(label, 0, col)
            layout.addWidget(widget, 1, col)
            layout.setColumnStretch(col, 1)
            self.labels[widget] = label
        self.variable.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.order.valueChanged.connect(lambda _: self.changed.emit())
        for field in (self.point, self.lower, self.upper):
            field.textChanged.connect(lambda _: self.changed.emit())
        self.configure(CalculationOperation.TAYLOR)

    def configure(self, operation: CalculationOperation) -> None:
        visible = set()
        if AdvancedOperation(operation) in PARAMETER_OPERATIONS:
            visible.add(self.variable)
            if operation is CalculationOperation.TAYLOR:
                visible.update((self.order, self.point))
            else:
                visible.update((self.lower, self.upper))
        for widget, label in self.labels.items():
            widget.setVisible(widget in visible)
            label.setVisible(widget in visible)

    def request(self, expression, operation):
        return CalculationRequest(
            expression,
            operation,
            variable=self.variable.currentText(),
            order=self.order.value(),
            point=self.point.text(),
            lower=self.lower.text(),
            upper=self.upper.text(),
        )

    def restore(self, request: CalculationRequest) -> None:
        self.variable.setCurrentText(request.variable)
        self.order.setValue(request.order)
        self.point.setText(request.point)
        self.lower.setText(request.lower)
        self.upper.setText(request.upper)
