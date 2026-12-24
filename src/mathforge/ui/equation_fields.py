"""Dedicated equation controls and multiline system editor."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest
from mathforge.engine.algebra import ALLOWED_SYMBOLS
from mathforge.ui.flow_layout import FlowLayout

OPERATIONS = (
    (
        "Solve polynomial equation",
        "Polynomial",
        Op.SOLVE,
        "Exact polynomial roots over the selected domain (degree up to 12).",
        "x^2 - 4 = 0",
        "x",
    ),
    (
        "Solve rational equation",
        "Rational",
        Op.SOLVE_RATIONAL,
        "Solve with variable denominators; excluded values are removed from the solution set.",
        "(x^2-1)/(x-1) = 0",
        "x",
    ),
    (
        "Solve linear system",
        "Linear system",
        Op.LINEAR_SYSTEM,
        "Solve up to six linear equations in one to three variables, including free variables.",
        "x+y=5\n2*x-y=1",
        "x,y",
    ),
)


class EquationFields(QFrame):
    changed = Signal()
    operation_requested = Signal(str)
    example_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        choices = FlowLayout()
        choices.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for _, title, operation, description, _, _ in OPERATIONS:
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
        row = QHBoxLayout()
        self.example = QPushButton("Load example")
        self.example.setObjectName("mathQuickKey")
        self.example.clicked.connect(lambda: self.example_requested.emit(self._example))
        row.addWidget(self.example)
        row.addStretch()
        layout.addLayout(row)
        fields = QGridLayout()
        fields.setHorizontalSpacing(12)
        self.variables = QLineEdit("x")
        self.variables.setAccessibleName("Equation variables")
        self.variables_label = QLabel("Variable")
        self.variables_label.setBuddy(self.variables)
        self.domain = QComboBox()
        self.domain.addItem("Real numbers", "real")
        self.domain.addItem("Complex numbers", "complex")
        self.domain.setAccessibleName("Solution domain")
        domain_label = QLabel("Solution domain")
        domain_label.setBuddy(self.domain)
        fields.addWidget(self.variables_label, 0, 0)
        fields.addWidget(domain_label, 0, 1)
        fields.addWidget(self.variables, 1, 0)
        fields.addWidget(self.domain, 1, 1)
        fields.setColumnStretch(0, 1)
        fields.setColumnStretch(1, 1)
        layout.addLayout(fields)
        self.validation = QLabel()
        self.validation.setObjectName("muted")
        self.validation.setWordWrap(True)
        layout.addWidget(self.validation)

        self.system_editor = QWidget()
        editor_layout = QVBoxLayout(self.system_editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        self.equations = QPlainTextEdit()
        self.equations.setObjectName("systemInput")
        self.equations.setAccessibleName("System equations")
        self.equations.setPlaceholderText("x + y = 5\n2*x - y = 1")
        self.equations.setFixedHeight(132)
        self.system_label = QLabel("Equations — one per line")
        self.system_label.setBuddy(self.equations)
        self.count = QLabel()
        self.count.setObjectName("muted")
        clear = QPushButton("Clear")
        clear.clicked.connect(self.equations.clear)
        header.addWidget(self.system_label)
        header.addStretch()
        header.addWidget(self.count)
        header.addWidget(clear)
        editor_layout.addLayout(header)
        editor_layout.addWidget(self.equations)

        self._system = False
        self._single_variables = "x"
        self._system_variables = "x,y"
        self.variables.textChanged.connect(lambda _text: self.changed.emit())
        self.domain.currentIndexChanged.connect(lambda _index: self.changed.emit())
        self.equations.textChanged.connect(self._system_changed)
        self.configure(Op.SOLVE)
        self._system_changed()

    def _system_changed(self):
        count = len([line for line in self.equations.toPlainText().splitlines() if line.strip()])
        self.count.setText(f"{count}/6 equations")
        self.changed.emit()

    def configure(self, operation: Op) -> None:
        system = operation is Op.LINEAR_SYSTEM
        if system != self._system:
            if system:
                self._single_variables = self.variables.text()
            else:
                self._system_variables = self.variables.text()
            self._system = system
            with QSignalBlocker(self.variables):
                self.variables.setText(self._system_variables if system else self._single_variables)
        self.buttons[operation].setChecked(True)
        _, _, _, description, expression, variables = next(
            item for item in OPERATIONS if item[2] is operation
        )
        self.description.setText(description)
        self.example.setToolTip(expression)
        self._example = CalculationRequest(expression, operation, variables=variables)
        self.variables_label.setText("Variables (comma separated)" if system else "Variable")
        self.variables.setPlaceholderText("e.g. x,y,z" if system else "e.g. x")
        self.system_editor.setVisible(system)
        valid = self.valid_variables()
        self.validation.setVisible(not valid)
        self.validation.setText(
            "Enter one to three distinct variables from a, b, c, t, x, y, z."
            if system
            else "Enter one variable from a, b, c, t, x, y, z."
        )

    def valid_variables(self) -> bool:
        names = [name.strip() for name in self.variables.text().split(",")]
        return (
            1 <= len(names) <= (3 if self._system else 1)
            and len(set(names)) == len(names)
            and all(name in ALLOWED_SYMBOLS for name in names)
        )

    def has_required_inputs(self) -> bool:
        if not self.valid_variables():
            return False
        if self._system:
            return bool(self.equations.toPlainText().strip())
        return True

    def request(self, expression: str, operation: Op) -> CalculationRequest:
        if operation is Op.LINEAR_SYSTEM:
            expression = self.equations.toPlainText()
        return CalculationRequest(
            expression, operation, variables=self.variables.text(), domain=self.domain.currentData()
        )

    def restore(self, request: CalculationRequest) -> None:
        self.variables.setText(request.variables)
        self.domain.setCurrentIndex(self.domain.findData(request.domain))
        if request.operation is Op.LINEAR_SYSTEM:
            self.equations.setPlainText(request.expression)
