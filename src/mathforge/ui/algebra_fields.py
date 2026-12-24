"""Operation-specific controls for bounded symbolic algebra."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest
from mathforge.engine.algebra import ALLOWED_SYMBOLS
from mathforge.ui.flow_layout import FlowLayout

OPERATIONS = (
    ("Simplify", Op.SIMPLIFY, "Combine like terms and common factors.", "2x+3x-2"),
    ("Expand", Op.EXPAND, "Expand products and integer powers.", "(x+2)^3"),
    ("Factor", Op.FACTOR, "Factor a polynomial over rational coefficients.", "x^2-4"),
    (
        "Rational simplify",
        Op.CANCEL_RATIONAL,
        "Cancel factors in rational expressions and retain original domain conditions.",
        "(x^2-1)/(x-1)",
    ),
    (
        "Substitute",
        Op.SUBSTITUTE,
        "Replace one variable with an exact rational value; keep other variables symbolic.",
        "x^2+2x+y",
    ),
)


class AlgebraFields(QFrame):
    operation_requested = Signal(str)
    example_requested = Signal(str)
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        choices = FlowLayout()
        choices.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for title, operation, description, _ in OPERATIONS:
            button = QPushButton(title)
            button.setObjectName("algebraOperation")
            button.setCheckable(True)
            button.setToolTip(description)
            button.clicked.connect(
                lambda _checked=False, op=operation: self.operation_requested.emit(op.value)
            )
            self.group.addButton(button)
            self.buttons[operation] = button
            choices.addWidget(button, 1)
        layout.addLayout(choices)
        self.description = QLabel()
        self.description.setObjectName("muted")
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        example_row = QHBoxLayout()
        self.example = QPushButton()
        self.example.setObjectName("mathQuickKey")
        self.example.setAccessibleName("Load operation example")
        self.example.clicked.connect(lambda: self.example_requested.emit(self._example))
        example_row.addWidget(self.example)
        example_row.addStretch()
        layout.addLayout(example_row)
        self.substitution = QWidget()
        fields = QHBoxLayout(self.substitution)
        fields.setContentsMargins(0, 0, 0, 0)
        variable_label = QLabel("Variable")
        self.variable = QComboBox()
        self.variable.addItems(sorted(ALLOWED_SYMBOLS))
        self.variable.setCurrentText("x")
        variable_label.setBuddy(self.variable)
        self.variable.setAccessibleName("Substitution variable")
        value_label = QLabel("Value")
        self.value = QLineEdit("2")
        self.value.setPlaceholderText("e.g. 1/3")
        self.value.setAccessibleName("Substitution value")
        value_label.setBuddy(self.value)
        fields.addWidget(variable_label)
        fields.addWidget(self.variable)
        fields.addWidget(value_label)
        fields.addWidget(self.value, 1)
        layout.addWidget(self.substitution)
        self.variable.currentTextChanged.connect(lambda _: self.changed.emit())
        self.value.textChanged.connect(lambda _: self.changed.emit())
        self.configure(Op.SIMPLIFY)

    def configure(self, operation: Op) -> None:
        self.buttons[operation].setChecked(True)
        _, _, description, self._example = next(item for item in OPERATIONS if item[1] == operation)
        self.description.setText(description)
        self.example.setText(f"Try: {self._example}")
        self.substitution.setVisible(operation is Op.SUBSTITUTE)

    def request(self, expression: str, operation: Op) -> CalculationRequest:
        if operation is Op.SUBSTITUTE:
            return CalculationRequest(
                expression, operation, variable=self.variable.currentText(), point=self.value.text()
            )
        return CalculationRequest(expression, operation)

    def restore(self, request: CalculationRequest) -> None:
        if request.operation is Op.SUBSTITUTE:
            self.variable.setCurrentText(request.variable)
            self.value.setText(request.point)
