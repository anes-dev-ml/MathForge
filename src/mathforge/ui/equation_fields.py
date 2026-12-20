"""Equation-specific controls, independent of the calculation implementation."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QPlainTextEdit, QWidget

from mathforge.application.calculator import CalculationOperation, CalculationRequest


class EquationFields(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.variables = QLineEdit("x")
        self.variables.setAccessibleName("Equation variables")
        self.domain = QComboBox()
        self.domain.addItem("Real numbers", "real")
        self.domain.addItem("Complex numbers", "complex")
        self.domain.setAccessibleName("Solution domain")
        self.equations = QPlainTextEdit()
        self.equations.setAccessibleName("System equations")
        self.equations.setPlaceholderText("x + y = 5\n2*x - y = 1")
        self.equations.setFixedHeight(112)
        self.system_label = QLabel("Equations — one per line")
        self.system_label.setBuddy(self.equations)
        layout.addWidget(QLabel("Variables (comma separated)"), 0, 0)
        layout.addWidget(QLabel("Domain"), 0, 1)
        layout.addWidget(self.variables, 1, 0)
        layout.addWidget(self.domain, 1, 1)
        layout.addWidget(self.system_label, 2, 0, 1, 2)
        layout.addWidget(self.equations, 3, 0, 1, 2)
        self.variables.textChanged.connect(lambda _text: self.changed.emit())
        self.domain.currentIndexChanged.connect(lambda _index: self.changed.emit())
        self.equations.textChanged.connect(self.changed.emit)
        self.configure(CalculationOperation.SOLVE)

    def configure(self, operation: CalculationOperation) -> None:
        system = operation is CalculationOperation.LINEAR_SYSTEM
        self.equations.setVisible(system)
        self.system_label.setVisible(system)

    def request(self, expression: str, operation: CalculationOperation) -> CalculationRequest:
        if operation is CalculationOperation.LINEAR_SYSTEM:
            expression = self.equations.toPlainText()
        return CalculationRequest(
            expression, operation, variables=self.variables.text(), domain=self.domain.currentData()
        )
