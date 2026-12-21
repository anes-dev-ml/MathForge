"""Operation-specific controls for real single-variable calculus."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest
from mathforge.engine.functions import VARIABLES

OPERATIONS = (
    ("Derivative", Op.DERIVATIVE, "Differentiate symbolically, up to order 10.", "x*exp(x^2)"),
    (
        "At a point",
        Op.DERIVATIVE_AT,
        "Evaluate the ordinary first derivative using both difference-quotient limits.",
        "x^3",
    ),
    (
        "Indefinite integral",
        Op.ANTIDERIVATIVE,
        "Find a real antiderivative, including C.",
        "sin(x)",
    ),
    (
        "Definite integral",
        Op.DEFINITE_INTEGRAL,
        "Integrate symbolically on a verified continuous finite interval.",
        "x^2",
    ),
    (
        "Numerical integral",
        Op.NUMERIC_DEFINITE_INTEGRAL,
        "Approximate a definite integral on a verified continuous finite interval.",
        "exp(-x^2)",
    ),
    ("Limit", Op.LIMIT, "Evaluate one-sided or two-sided real limits.", "sin(x)/x"),
    (
        "Limit (L’Hôpital)",
        Op.LIMIT_LHOPITAL,
        "Apply L’Hôpital only when the indeterminate form and conditions can be verified.",
        "(exp(x)-1)/x",
    ),
)
INTEGRALS = frozenset((Op.DEFINITE_INTEGRAL, Op.NUMERIC_DEFINITE_INTEGRAL))
LIMITS = frozenset((Op.LIMIT, Op.LIMIT_LHOPITAL))
POINT_OPERATIONS = LIMITS | {Op.DERIVATIVE_AT}


class CalculusFields(QFrame):
    changed = Signal()
    operation_requested = Signal(str)
    example_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(9)
        choices = QGridLayout()
        choices.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for i, (label, operation, description, _) in enumerate(OPERATIONS):
            button = QPushButton(label)
            button.setObjectName("algebraOperation")
            button.setCheckable(True)
            button.setToolTip(description)
            button.clicked.connect(
                lambda _checked=False, op=operation: self.operation_requested.emit(op.value)
            )
            self.group.addButton(button)
            self.buttons[operation] = button
            choices.addWidget(button, i // 4, i % 4)
            choices.setColumnStretch(i % 4, 1)
        outer.addLayout(choices)
        self.description = QLabel()
        self.description.setObjectName("muted")
        self.description.setWordWrap(True)
        outer.addWidget(self.description)
        example_row = QHBoxLayout()
        self.example = QPushButton()
        self.example.setObjectName("mathQuickKey")
        self.example.setAccessibleName("Load calculus operation example")
        self.example.clicked.connect(lambda: self.example_requested.emit(self._example))
        example_row.addWidget(self.example)
        example_row.addStretch()
        outer.addLayout(example_row)

        layout = QGridLayout()
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(6)
        outer.addLayout(layout)
        self.variable = QComboBox()
        self.variable.addItems(VARIABLES)
        self.order = QSpinBox()
        self.order.setRange(1, 10)
        self.lower = QLineEdit("0")
        self.upper = QLineEdit("1")
        self.point = QLineEdit("0")
        self.direction = QComboBox()
        for title, value in (("Both sides", "both"), ("Left", "left"), ("Right", "right")):
            self.direction.addItem(title, value)

        self._labels = {}
        for widget, title, column in (
            (self.variable, "Variable (real)", 0),
            (self.order, "Derivative order", 1),
            (self.lower, "Lower bound", 1),
            (self.upper, "Upper bound", 2),
            (self.point, "Approach point", 1),
            (self.direction, "Direction", 2),
        ):
            label = QLabel(title)
            label.setBuddy(widget)
            widget.setAccessibleName(title)
            self._labels[widget] = label
            layout.addWidget(label, 0, column)
            layout.addWidget(widget, 1, column)
        for column in range(3):
            layout.setColumnStretch(column, 1)
        self.variable.currentIndexChanged.connect(lambda _value: self.changed.emit())
        self.order.valueChanged.connect(lambda _value: self.changed.emit())
        self.lower.textChanged.connect(lambda _value: self.changed.emit())
        self.upper.textChanged.connect(lambda _value: self.changed.emit())
        self.point.textChanged.connect(lambda _value: self.changed.emit())
        self.direction.currentIndexChanged.connect(lambda _value: self.changed.emit())
        self.configure(Op.DERIVATIVE)

    def _infinite_point(self) -> bool:
        return self.point.text().strip().replace("∞", "oo").replace("−", "-") in (
            "oo",
            "+oo",
            "-oo",
        )

    def configure(self, operation: Op) -> None:
        self.buttons[operation].setChecked(True)
        _, _, description, expression = next(item for item in OPERATIONS if item[1] == operation)
        self.description.setText(description)
        self.example.setText(f"Try: {expression}")
        self._example = CalculationRequest(
            expression,
            operation,
            point="2" if operation is Op.DERIVATIVE_AT else "0",
            lower="0",
            upper="1",
        )
        visible = {self.variable}
        if operation is Op.DERIVATIVE:
            visible.add(self.order)
        elif operation in INTEGRALS:
            visible.update((self.lower, self.upper))
        elif operation in POINT_OPERATIONS:
            visible.add(self.point)
            if operation in LIMITS and not self._infinite_point():
                visible.add(self.direction)
        title = "Evaluation point" if operation is Op.DERIVATIVE_AT else "Approach point"
        self._labels[self.point].setText(title)
        self.point.setAccessibleName(title)
        self.point.setPlaceholderText(
            "e.g. 0, pi/2" if operation is Op.DERIVATIVE_AT else "e.g. 0, pi/2, oo"
        )
        for widget, label in self._labels.items():
            widget.setVisible(widget in visible)
            label.setVisible(widget in visible)

    def has_required_inputs(self, operation: Op) -> bool:
        if operation in INTEGRALS:
            return bool(self.lower.text().strip() and self.upper.text().strip())
        if operation in POINT_OPERATIONS:
            return bool(self.point.text().strip())
        return True

    def request(self, expression: str, operation: Op) -> CalculationRequest:
        return CalculationRequest(
            expression,
            operation,
            variable=self.variable.currentText(),
            order=self.order.value() if operation is Op.DERIVATIVE else 1,
            lower=self.lower.text() if operation in INTEGRALS else "",
            upper=self.upper.text() if operation in INTEGRALS else "",
            point=self.point.text() if operation in POINT_OPERATIONS else "",
            direction=self.direction.currentData()
            if operation in LIMITS and not self._infinite_point()
            else "both",
        )

    def restore(self, request: CalculationRequest) -> None:
        self.variable.setCurrentText(request.variable)
        if request.operation is Op.DERIVATIVE:
            self.order.setValue(request.order)
        if request.operation in INTEGRALS:
            self.lower.setText(request.lower)
            self.upper.setText(request.upper)
        if request.operation in POINT_OPERATIONS:
            self.point.setText(request.point)
        if request.operation in LIMITS:
            self.direction.setCurrentIndex(self.direction.findData(request.direction))
