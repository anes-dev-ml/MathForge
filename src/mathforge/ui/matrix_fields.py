"""Linear algebra operation workspace, matrix editors and clipboard utilities."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest
from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.matrices import (
    BINARY_OPERATIONS,
    MAX_CELL_LENGTH,
    MAX_EIGEN_SIZE,
    MAX_ENTRY_BITS,
    MAX_MATRIX_SIZE,
    SQUARE_OPERATIONS,
    MatrixOperation,
)
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression

# The first label is also the stable backing combo label.
OPERATIONS = (
    (
        "Arithmetic",
        (
            ("A + B", "A + B", Op.MATRIX_ADD, "Add corresponding entries."),
            ("A − B", "A − B", Op.MATRIX_SUBTRACT, "Subtract corresponding entries."),
            (
                "A × B",
                "A × B",
                Op.MATRIX_MULTIPLY,
                "Multiply matrices: columns of A must match rows of B.",
            ),
            ("Transpose", "Transpose", Op.TRANSPOSE, "Exchange rows and columns."),
            (
                "Power",
                "Power",
                Op.MATRIX_POWER,
                "Raise a square matrix to a positive integer power (1–10).",
            ),
        ),
    ),
    (
        "Properties",
        (
            (
                "Determinant",
                "Determinant",
                Op.DETERMINANT,
                "Find the exact determinant of a square matrix.",
            ),
            (
                "Inverse",
                "Inverse",
                Op.INVERSE,
                "Find the exact inverse of a nonsingular square matrix.",
            ),
            ("Rank", "Rank", Op.RANK, "Count independent rows or columns."),
            ("Trace", "Trace", Op.MATRIX_TRACE, "Sum the diagonal of a square matrix."),
            (
                "Reduced row echelon form",
                "RREF",
                Op.RREF,
                "Reduce to row echelon form and identify pivots.",
            ),
        ),
    ),
    (
        "Spaces / spectrum",
        (
            ("Null space", "Null space", Op.MATRIX_NULLSPACE, "Find a basis for the kernel of A."),
            (
                "Column space",
                "Column space",
                Op.MATRIX_COLUMNSPACE,
                "Find independent columns spanning the image of A.",
            ),
            ("Row space", "Row space", Op.MATRIX_ROWSPACE, "Find a basis for the row space of A."),
            (
                "Eigenvalues",
                "Eigenvalues",
                Op.EIGENVALUES,
                "Exact eigenvalues and algebraic multiplicities (up to 4 × 4).",
            ),
            (
                "Eigenvectors",
                "Eigenvectors",
                Op.EIGENVECTORS,
                "Exact eigenspace bases (up to 4 × 4).",
            ),
            (
                "Characteristic polynomial",
                "Char. polynomial",
                Op.MATRIX_CHARACTERISTIC,
                "Compute det(λI − A).",
            ),
        ),
    ),
    (
        "Solve / factor",
        (
            (
                "Solve AX = B",
                "Solve AX = B",
                Op.MATRIX_SOLVE,
                "Solve a rectangular or square system with one or more right-hand sides.",
            ),
            (
                "LU decomposition",
                "LU decomposition",
                Op.MATRIX_LU,
                "Compute a pivoted factorization PA = LU of a square matrix.",
            ),
        ),
    ),
)
OPERATION_CHOICES = tuple((label, op) for _, choices in OPERATIONS for label, _, op, _ in choices)


def matrix_tsv(values) -> str:
    return "\n".join("\t".join(row) for row in values)


def parse_matrix_clipboard(text: str) -> tuple[tuple[str, ...], ...]:
    """Accept rectangular TSV, CSV or whitespace-separated exact arithmetic cells."""
    if len(text) > MAX_MATRIX_SIZE**2 * (MAX_CELL_LENGTH + 2):
        raise CalculationLimit("Clipboard matrix exceeds the input budget.")
    lines = text.strip("\r\n").splitlines()
    rows = []
    for line in lines:
        cells = (
            line.split("\t") if "\t" in line else line.split(",") if "," in line else line.split()
        )
        rows.append(tuple(cell.strip() for cell in cells))
    if not rows or not rows[0] or len(rows) > MAX_MATRIX_SIZE or len(rows[0]) > MAX_MATRIX_SIZE:
        raise InvalidExpression("Paste a nonempty matrix of at most 6 × 6.")
    if any(len(row) != len(rows[0]) for row in rows):
        raise InvalidExpression("Clipboard rows must have the same number of columns.")
    for row in rows:
        for cell in row:
            if not cell or len(cell) > MAX_CELL_LENGTH:
                raise InvalidExpression(
                    "Each pasted entry must be nonempty and at most 96 characters."
                )
            value = evaluate_arithmetic(cell)
            if max(abs(int(value.p)).bit_length(), int(value.q).bit_length()) > MAX_ENTRY_BITS:
                raise CalculationLimit("A pasted entry exceeds the exact rational size limit.")
    return tuple(rows)


class MatrixOperationPicker(QFrame):
    operation_requested = Signal(str)
    example_requested = Signal()
    changed = Signal()

    def __init__(self):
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
        self._wide = False
        self.operation_group = QButtonGroup(self)
        for category, operations in OPERATIONS:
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
            for i, (_, label, operation, description) in enumerate(operations):
                action = QPushButton(label)
                action.setObjectName("algebraOperation")
                action.setCheckable(True)
                action.setToolTip(description)
                self.operation_group.addButton(action)
                self.buttons[operation] = action
                action.clicked.connect(
                    lambda _checked=False, op=operation: self.operation_requested.emit(op.value)
                )
                grid.addWidget(action, i // 3, i % 3)
                grid.setColumnStretch(i % 3, 1)
            self.groups.append(panel)
        layout.addLayout(categories)
        for panel in self.groups:
            layout.addWidget(panel)
        self.description = QLabel()
        self.description.setObjectName("muted")
        self.description.setWordWrap(True)
        row = QHBoxLayout()
        self.example = QPushButton("Load example")
        self.example.setObjectName("mathQuickKey")
        self.example.clicked.connect(self.example_requested.emit)
        row.addWidget(self.example)
        self.power_label = QLabel("Exponent")
        self.power = QSpinBox()
        self.power.setRange(1, 10)
        self.power.setValue(2)
        self.power.setAccessibleName("Matrix power exponent")
        self.power.valueChanged.connect(lambda _value: self.changed.emit())
        self.power_label.setBuddy(self.power)
        row.addWidget(self.power_label)
        row.addWidget(self.power)
        row.addWidget(self.description, 1)
        layout.addLayout(row)
        self.configure(Op.MATRIX_ADD)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = event.size().width() >= 930
        if wide == self._wide:
            return
        self._wide = wide
        for panel, (_, operations) in zip(self.groups, OPERATIONS, strict=True):
            grid = panel.layout()
            for col in range(6):
                grid.setColumnStretch(col, 0)
            columns = len(operations) if wide else 3
            for i, (_, _, operation, _) in enumerate(operations):
                button = self.buttons[operation]
                grid.removeWidget(button)
                grid.addWidget(button, i // columns, i % columns)
                grid.setColumnStretch(i % columns, 1)

    def configure(self, operation: Op):
        for i, (_, operations) in enumerate(OPERATIONS):
            matching = next((item for item in operations if item[2] is operation), None)
            self.groups[i].setVisible(matching is not None)
            if matching:
                self.category_buttons[i].setChecked(True)
                self.buttons[operation].setChecked(True)
                self.description.setText(matching[3])
        self.power.setVisible(operation is Op.MATRIX_POWER)
        self.power_label.setVisible(operation is Op.MATRIX_POWER)


class MatrixCellDelegate(QStyledItemDelegate):
    """A cell editor with its own compact style, not the large expression-field padding."""

    def createEditor(self, parent, option, index):
        editor = QLineEdit(parent)
        editor.setObjectName("matrixCellEditor")
        editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        editor.setFont(option.font)
        editor.setAccessibleName(f"Matrix cell {index.row() + 1}, {index.column() + 1}")
        return editor

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect.adjusted(1, 1, -1, -1))


class MatrixEditor(QFrame):
    changed = Signal()

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName("matrixEditor")
        self.name = name
        layout = QGridLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        title = QLabel(f"Matrix {name}")
        title.setObjectName("fieldLabel")
        self.shape = QLabel()
        self.shape.setObjectName("muted")
        layout.addWidget(title, 0, 0)
        layout.addWidget(self.shape, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
        self.rows = QSpinBox()
        self.columns = QSpinBox()
        dimensions = QHBoxLayout()
        for title, control in (("Rows", self.rows), ("Columns", self.columns)):
            control.setRange(1, MAX_MATRIX_SIZE)
            control.setValue(2)
            control.setAccessibleName(f"Matrix {name} {title}")
            label = QLabel(title)
            label.setBuddy(control)
            dimensions.addWidget(label)
            control.setMaximumWidth(90)
            dimensions.addWidget(control)
            control.valueChanged.connect(self._resize)
        dimensions.addStretch()
        layout.addLayout(dimensions, 1, 0, 1, 2)
        self.table = QTableWidget()
        self.table.setObjectName("matrixInput")
        self.table.setAccessibleName(f"Matrix {name} entries")
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.table.horizontalHeader().setMinimumSectionSize(58)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setItemDelegate(MatrixCellDelegate(self.table))
        self.table.itemChanged.connect(lambda _item: self.changed.emit())
        layout.addWidget(self.table, 3, 0, 1, 2)
        self.actions = QGridLayout()
        self.actions.setSpacing(5)
        self.action_buttons = []
        self._wide = False
        for i, (label, action) in enumerate(
            (
                ("Copy", self.copy),
                ("Paste", self.paste),
                ("Identity", self.identity),
                ("Zeros", self.zeros),
                ("Transpose", self.transpose),
            )
        ):
            button = QPushButton(label)
            button.setObjectName("mathQuickKey")
            button.setAccessibleName(f"{label} matrix {name}")
            button.clicked.connect(action)
            self.actions.addWidget(button, i // 3, i % 3)
            self.action_buttons.append(button)
            if label == "Identity":
                self.identity_button = button
        layout.addLayout(self.actions, 4, 0, 1, 2)
        self.message = QLabel()
        self.message.setObjectName("muted")
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message, 5, 0, 1, 2)
        self._resize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = event.size().width() >= 460
        if wide != self._wide:
            self._wide = wide
            columns = 5 if wide else 3
            for i, button in enumerate(self.action_buttons):
                self.actions.removeWidget(button)
                self.actions.addWidget(button, i // columns, i % columns)

    def _resize(self, *_args) -> None:
        with QSignalBlocker(self.table):
            self.table.setRowCount(self.rows.value())
            self.table.setColumnCount(self.columns.value())
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            for row in range(self.table.rowCount()):
                for col in range(self.table.columnCount()):
                    if self.table.item(row, col) is None:
                        item = QTableWidgetItem("0")
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        self.table.setItem(row, col, item)
            self.table.setFixedHeight(
                self.table.horizontalHeader().height()
                + self.table.rowCount() * self.table.verticalHeader().defaultSectionSize()
                + 20
            )
        self.shape.setText(f"{self.rows.value()} × {self.columns.value()}")
        self.identity_button.setEnabled(self.rows.value() == self.columns.value())
        self.changed.emit()

    def restore(self, values: tuple[tuple[str, ...], ...]) -> None:
        with QSignalBlocker(self.rows), QSignalBlocker(self.columns), QSignalBlocker(self):
            self.rows.setValue(len(values))
            self.columns.setValue(len(values[0]))
            self._resize()
            with QSignalBlocker(self.table):
                for row, cells in enumerate(values):
                    for col, value in enumerate(cells):
                        self.table.item(row, col).setText(value)
        self.message.hide()
        self.changed.emit()

    def values(self) -> tuple[tuple[str, ...], ...]:
        return tuple(
            tuple(self.table.item(row, col).text() for col in range(self.table.columnCount()))
            for row in range(self.table.rowCount())
        )

    def copy(self):
        QApplication.clipboard().setText(matrix_tsv(self.values()))
        self.message.setText("Matrix cells copied.")
        self.message.show()

    def paste(self):
        try:
            values = parse_matrix_clipboard(QApplication.clipboard().text())
        except (InvalidExpression, UndefinedExpression, CalculationLimit) as error:
            self.message.setText(str(error))
            self.message.show()
            return
        self.restore(values)

    def zeros(self):
        self.restore(
            tuple(tuple("0" for _ in range(self.columns.value())) for _ in range(self.rows.value()))
        )

    def identity(self):
        if self.rows.value() == self.columns.value():
            size = self.rows.value()
            self.restore(
                tuple(tuple("1" if i == j else "0" for j in range(size)) for i in range(size))
            )

    def transpose(self):
        self.restore(tuple(zip(*self.values(), strict=True)))


class MatrixFields(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.help = QLabel(
            "Exact rational arithmetic. Enter fractions, decimals or arithmetic; up to 6 × 6."
        )
        self.help.setWordWrap(True)
        self.help.setObjectName("muted")
        layout.addWidget(self.help)
        self.a = MatrixEditor("A")
        self.b = MatrixEditor("B")
        self.editors = QHBoxLayout()
        self.editors.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.editors.addWidget(self.a, 1)
        self.editors.addWidget(self.b, 1)
        layout.addLayout(self.editors)
        footer = QHBoxLayout()
        self.compatibility = QLabel()
        self.compatibility.setWordWrap(True)
        self.compatibility.setObjectName("matrixCompatibility")
        footer.addWidget(self.compatibility, 1)
        self.swap = QPushButton("Swap A / B")
        self.swap.clicked.connect(self.swap_matrices)
        footer.addWidget(self.swap)
        layout.addLayout(footer)
        self.a.changed.connect(self.changed.emit)
        self.b.changed.connect(self.changed.emit)
        self.configure(Op.MATRIX_ADD)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.editors.setDirection(
            QBoxLayout.Direction.TopToBottom
            if event.size().width() < 790
            else QBoxLayout.Direction.LeftToRight
        )

    def configure(self, operation: Op) -> None:
        self.operation = MatrixOperation(operation)
        binary = self.operation in BINARY_OPERATIONS
        self.b.setVisible(binary)
        self.swap.setVisible(binary)
        compatible, text = self.dimension_state()
        self.compatibility.setText(text)
        if self.compatibility.property("compatible") != compatible:
            self.compatibility.setProperty("compatible", compatible)
            self.compatibility.style().unpolish(self.compatibility)
            self.compatibility.style().polish(self.compatibility)

    def dimension_state(self) -> tuple[bool, str]:
        ar, ac, br, bc = (
            self.a.rows.value(),
            self.a.columns.value(),
            self.b.rows.value(),
            self.b.columns.value(),
        )
        op = self.operation
        if op in (MatrixOperation.MATRIX_ADD, MatrixOperation.MATRIX_SUBTRACT):
            return (
                (True, f"Result: {ar} × {ac}")
                if (ar, ac) == (br, bc)
                else (False, "A and B must have identical dimensions.")
            )
        if op is MatrixOperation.MATRIX_MULTIPLY:
            return (
                (True, f"Result: {ar} × {bc}")
                if ac == br
                else (False, "Columns of A must equal rows of B.")
            )
        if op is MatrixOperation.SOLVE:
            return (
                (True, f"Solution X: {ac} × {bc}, if consistent.")
                if ar == br
                else (False, "A and B must have the same number of rows.")
            )
        if op in SQUARE_OPERATIONS and ar != ac:
            return False, "A must be square for this operation."
        if (
            op in (MatrixOperation.EIGENVALUES, MatrixOperation.EIGENVECTORS)
            and ar > MAX_EIGEN_SIZE
        ):
            return False, "Eigenvalue and eigenvector operations are limited to 4 × 4."
        if op is MatrixOperation.TRANSPOSE:
            return True, f"Result: {ac} × {ar}"
        return True, f"A: {ar} × {ac}"

    def swap_matrices(self):
        a, b = self.a.values(), self.b.values()
        with QSignalBlocker(self):
            self.a.restore(b)
            self.b.restore(a)
        self.changed.emit()

    def load_example(self, operation: Op):
        a = (("1", "2"), ("3", "4"))
        b = (("2", "1"), ("0", "3"))
        if operation in (Op.MATRIX_NULLSPACE, Op.MATRIX_COLUMNSPACE, Op.MATRIX_ROWSPACE, Op.RREF):
            a = (("1", "2", "3"), ("2", "4", "6"))
        elif operation is Op.MATRIX_SOLVE:
            b = (("5",), ("11",))
        with QSignalBlocker(self):
            self.a.restore(a)
            if MatrixOperation(operation) in BINARY_OPERATIONS:
                self.b.restore(b)
        self.changed.emit()

    def request(self, operation: Op, order=1) -> CalculationRequest:
        return CalculationRequest(
            "",
            operation,
            order=order,
            matrix_a=self.a.values(),
            matrix_b=self.b.values() if MatrixOperation(operation) in BINARY_OPERATIONS else (),
        )


class MatrixResultTable(QTableWidget):
    """Read-only exact cells from the typed worker result."""

    def __init__(self):
        super().__init__()
        self.setObjectName("matrixResult")
        self.setAccessibleName("Exact matrix result cells")
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setMinimumSectionSize(96)
        self.verticalHeader().setDefaultSectionSize(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_values(self, values):
        self.setRowCount(len(values))
        self.setColumnCount(len(values[0]) if values else 0)
        for i, row in enumerate(values):
            for j, value in enumerate(row):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.setItem(i, j, item)
        self.resizeColumnsToContents()
        self.setMaximumWidth(
            max(
                180,
                self.verticalHeader().width()
                + sum(self.columnWidth(i) for i in range(self.columnCount()))
                + 7,
            )
        )
