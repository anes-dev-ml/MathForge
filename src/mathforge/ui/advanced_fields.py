"""Grouped advanced mathematical tools and operation-specific inputs."""

from PySide6.QtCore import QSignalBlocker, Signal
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
    QWidget,
)

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest
from mathforge.engine.advanced import PARAMETER_OPERATIONS
from mathforge.engine.functions import VARIABLES

# Stable combo labels retain compatibility with saved operation identifiers and tests.
GROUPS = (
    (
        "Series",
        (
            (
                "Taylor / Maclaurin polynomial",
                "Taylor",
                Op.TAYLOR,
                "exp(x)",
                "Taylor polynomial at a finite center, through degree 10.",
            ),
            (
                "Finite sequence",
                "Sequence",
                Op.SEQUENCE,
                "x^2",
                "List up to 50 exact terms over an integer index range.",
            ),
            (
                "Finite summation",
                "Summation",
                Op.SUMMATION,
                "x^2",
                "Sum up to 200 exact terms over an integer index range.",
            ),
        ),
    ),
    (
        "Numerical",
        (
            (
                "Numerical definite integral",
                "Quadrature",
                Op.NUMERIC_INTEGRAL,
                "exp(-x^2)",
                "Approximate a real continuous integral on finite bounds.",
            ),
            (
                "Numerical root (bisection)",
                "Bisection",
                Op.NUMERIC_ROOT,
                "cos(x)-x",
                "Find a root in a continuous bracket with opposite endpoint signs.",
            ),
            (
                "Polynomial interpolation",
                "Interpolation",
                Op.POLYNOMIAL_INTERPOLATION,
                "0,1,2;1,2,5",
                "Exact polynomial through up to 10 distinct rational x values.",
            ),
        ),
    ),
    (
        "Vectors",
        (
            (
                "Vector dot product",
                "Dot product",
                Op.VECTOR_DOT,
                "1,2,3;4,5,6",
                "Compute the exact dot product of equal-length vectors.",
            ),
            (
                "Vector cross product",
                "Cross product",
                Op.VECTOR_CROSS,
                "1,0,0;0,1,0",
                "Cross product of two three-dimensional vectors.",
            ),
            ("Vector norm", "Norm", Op.VECTOR_NORM, "3,4", "Compute the Euclidean length."),
            ("Unit vector", "Unit vector", Op.VECTOR_UNIT, "3,4", "Normalize a nonzero vector."),
            (
                "Vector projection",
                "Projection",
                Op.VECTOR_PROJECT,
                "3,4;1,0",
                "Orthogonally project A onto nonzero B.",
            ),
            (
                "Vector angle",
                "Angle",
                Op.VECTOR_ANGLE,
                "1,0;0,1",
                "Angle between nonzero vectors in radians.",
            ),
        ),
    ),
    (
        "Complex",
        (
            (
                "Complex arithmetic",
                "Arithmetic",
                Op.COMPLEX,
                "(1+2*i)/(3-i)",
                "Exact Gaussian rational arithmetic using i and integer powers.",
            ),
            (
                "Complex conjugate",
                "Conjugate",
                Op.COMPLEX_CONJUGATE,
                "3+4*i",
                "Reverse the sign of the imaginary part.",
            ),
            (
                "Complex polar form",
                "Polar form",
                Op.COMPLEX_POLAR,
                "-1+i",
                "Magnitude and principal argument of a nonzero complex number.",
            ),
        ),
    ),
    (
        "Statistics",
        (
            (
                "Descriptive statistics",
                "Population stats",
                Op.STATISTICS,
                "1,2,3,4,5",
                "Count, center and spread using population variance (divide by n).",
            ),
            (
                "Sample statistics",
                "Sample stats",
                Op.SAMPLE_STATISTICS,
                "1,2,3,4,5",
                "Descriptive statistics with sample variance (divide by n−1).",
            ),
            (
                "Linear regression",
                "Regression",
                Op.LINEAR_REGRESSION,
                "1,2,3;3,5,7",
                "Exact least-squares line and R² for paired data.",
            ),
            (
                "Combinations (n choose r)",
                "Combinations",
                Op.COMBINATIONS,
                "10,3",
                "Count selections without order; 0 ≤ r ≤ n ≤ 200.",
            ),
            (
                "Permutations (nPr)",
                "Permutations",
                Op.PERMUTATIONS,
                "10,3",
                "Count selections with order; 0 ≤ r ≤ n ≤ 200.",
            ),
            (
                "Binomial probability",
                "Binomial PMF",
                Op.BINOMIAL_PMF,
                "10,3,1/2",
                "Calculate P(X = k) for n independent trials with probability p.",
            ),
            (
                "Cumulative binomial probability",
                "Binomial CDF",
                Op.BINOMIAL_CDF,
                "10,3,1/2",
                "Calculate P(X ≤ k) for the binomial distribution.",
            ),
        ),
    ),
)
OPERATIONS = tuple(
    (name, op, f"e.g. {example}") for _, group in GROUPS for name, _, op, example, _ in group
)
PLACEHOLDERS = {op: placeholder for _, op, placeholder in OPERATIONS}
PAIRED = frozenset(
    (
        Op.VECTOR_DOT,
        Op.VECTOR_CROSS,
        Op.VECTOR_PROJECT,
        Op.VECTOR_ANGLE,
        Op.LINEAR_REGRESSION,
        Op.POLYNOMIAL_INTERPOLATION,
    )
)
PAIRED_DATA = frozenset((Op.LINEAR_REGRESSION, Op.POLYNOMIAL_INTERPOLATION))
FUNCTION_INPUTS = frozenset(Op(item.value) for item in PARAMETER_OPERATIONS)
NAMED_OUTPUTS = frozenset(
    (Op.STATISTICS, Op.SAMPLE_STATISTICS, Op.LINEAR_REGRESSION, Op.COMPLEX_POLAR)
)


class AdvancedFields(QFrame):
    changed = Signal()
    operation_requested = Signal(str)
    example_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        categories = QHBoxLayout()
        self.categories = QButtonGroup(self)
        self.category_buttons = []
        self.buttons = {}
        self.groups = []
        self.operation_group = QButtonGroup(self)
        self._wide = False
        self._operation = Op.TAYLOR
        self._secondary_drafts = {}
        for category, operations in GROUPS:
            button = QPushButton(category)
            button.setObjectName("algebraOperation")
            button.setCheckable(True)
            self.categories.addButton(button)
            self.category_buttons.append(button)
            categories.addWidget(button, 1)
            button.clicked.connect(
                lambda _checked=False, op=operations[0][2]: self.operation_requested.emit(op.value)
            )
            panel = QWidget()
            grid = QGridLayout(panel)
            grid.setContentsMargins(0, 0, 0, 0)
            for i, (_, label, op, _, description) in enumerate(operations):
                action = QPushButton(label)
                action.setObjectName("algebraOperation")
                action.setCheckable(True)
                action.setToolTip(description)
                self.operation_group.addButton(action)
                self.buttons[op] = action
                action.clicked.connect(
                    lambda _checked=False, operation=op: self.operation_requested.emit(
                        operation.value
                    )
                )
                grid.addWidget(action, i // 3, i % 3)
                grid.setColumnStretch(i % 3, 1)
            self.groups.append(panel)
        layout.addLayout(categories)
        for panel in self.groups:
            layout.addWidget(panel)
        row = QHBoxLayout()
        self.example = QPushButton("Load example")
        self.example.setObjectName("mathQuickKey")
        self.example.clicked.connect(lambda: self.example_requested.emit(self._example))
        row.addWidget(self.example)
        self.description = QLabel()
        self.description.setObjectName("muted")
        self.description.setWordWrap(True)
        row.addWidget(self.description, 1)
        layout.addLayout(row)
        controls = QGridLayout()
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
            controls.addWidget(label, 0, col)
            controls.addWidget(widget, 1, col)
            controls.setColumnStretch(col, 1)
            self.labels[widget] = label
        layout.addLayout(controls)
        self.secondary_panel = QWidget()
        secondary_layout = QVBoxLayout(self.secondary_panel)
        secondary_layout.setContentsMargins(0, 0, 0, 0)
        secondary_layout.setSpacing(6)
        self.secondary_label = QLabel()
        self.secondary = QLineEdit()
        self.secondary.setObjectName("expressionInput")
        self.secondary.setMinimumHeight(48)
        self.secondary_label.setBuddy(self.secondary)
        secondary_layout.addWidget(self.secondary_label)
        secondary_layout.addWidget(self.secondary)
        self.secondary.textChanged.connect(lambda _: self.changed.emit())
        self.variable.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.order.valueChanged.connect(lambda _: self.changed.emit())
        for field in (self.point, self.lower, self.upper):
            field.textChanged.connect(lambda _: self.changed.emit())
        self.configure(Op.TAYLOR)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = event.size().width() >= 950
        if wide == self._wide:
            return
        self._wide = wide
        for panel, (_, operations) in zip(self.groups, GROUPS, strict=True):
            grid = panel.layout()
            for col in range(4):
                grid.setColumnStretch(col, 0)
            columns = 4 if wide else 3
            for i, (_, _, op, _, _) in enumerate(operations):
                action = self.buttons[op]
                grid.removeWidget(action)
                grid.addWidget(action, i // columns, i % columns)
                grid.setColumnStretch(i % columns, 1)

    def configure(self, operation: Op) -> None:
        if operation != self._operation:
            self._secondary_drafts[self._operation] = self.secondary.text()
            with QSignalBlocker(self.secondary):
                self.secondary.setText(self._secondary_drafts.get(operation, ""))
            self._operation = operation
        for i, (_, operations) in enumerate(GROUPS):
            matching = next((item for item in operations if item[2] is operation), None)
            self.groups[i].setVisible(matching is not None)
            if matching:
                self.category_buttons[i].setChecked(True)
                self.buttons[operation].setChecked(True)
                self.description.setText(matching[4])
                example = matching[3]
        self._example = CalculationRequest(
            example,
            operation,
            variable="x",
            order=5,
            point="0",
            lower="1" if operation in (Op.SEQUENCE, Op.SUMMATION) else "0",
            upper="5" if operation in (Op.SEQUENCE, Op.SUMMATION) else "1",
        )
        visible = set()
        if operation in FUNCTION_INPUTS:
            visible.add(self.variable)
            if operation is Op.TAYLOR:
                visible.update((self.order, self.point))
            else:
                visible.update((self.lower, self.upper))
        for widget, label in self.labels.items():
            widget.setVisible(widget in visible)
            label.setVisible(widget in visible)
        self.secondary_label.setText(
            "Y values (comma separated)"
            if operation in PAIRED_DATA
            else "Vector B (comma separated)"
        )
        self.secondary.setAccessibleName(self.secondary_label.text())
        self.secondary.setPlaceholderText("e.g. 1,2,3")

    def input_label(self, operation):
        if operation in PAIRED_DATA:
            return "X values (comma separated)"
        if operation in PAIRED:
            return "Vector A (comma separated)"
        if operation in (Op.VECTOR_UNIT, Op.VECTOR_NORM):
            return "Vector (comma separated)"
        if operation in (Op.STATISTICS, Op.SAMPLE_STATISTICS):
            return "Data values (comma separated)"
        if operation in (Op.COMBINATIONS, Op.PERMUTATIONS):
            return "n, r"
        if operation in (Op.BINOMIAL_PMF, Op.BINOMIAL_CDF):
            return "n, k, p (trials, successes, probability)"
        if operation in (Op.COMPLEX, Op.COMPLEX_CONJUGATE, Op.COMPLEX_POLAR):
            return "Complex expression (use i)"
        return "Expression"

    def primary_placeholder(self, operation):
        return PLACEHOLDERS[operation].split(";")[0]

    def has_required_inputs(self, expression, operation):
        if not expression.strip():
            return False
        if operation in PAIRED and not self.secondary.text().strip():
            return False
        if operation is Op.TAYLOR:
            return bool(self.point.text().strip())
        if operation in FUNCTION_INPUTS:
            return bool(self.lower.text().strip() and self.upper.text().strip())
        return True

    def request(self, expression, operation):
        if operation in PAIRED:
            expression = f"{expression};{self.secondary.text()}"
        return CalculationRequest(
            expression,
            operation,
            variable=self.variable.currentText(),
            order=self.order.value() if operation is Op.TAYLOR else 1,
            point=self.point.text() if operation is Op.TAYLOR else "",
            lower=self.lower.text()
            if operation in FUNCTION_INPUTS and operation is not Op.TAYLOR
            else "",
            upper=self.upper.text()
            if operation in FUNCTION_INPUTS and operation is not Op.TAYLOR
            else "",
        )

    def restore(self, request):
        self.variable.setCurrentText(request.variable)
        if request.operation is Op.TAYLOR:
            self.order.setValue(request.order)
            self.point.setText(request.point)
        elif request.operation in FUNCTION_INPUTS:
            self.lower.setText(request.lower)
            self.upper.setText(request.upper)
        if request.operation in PAIRED:
            first, _, second = request.expression.partition(";")
            self.secondary.setText(second)
            return first
        return request.expression
