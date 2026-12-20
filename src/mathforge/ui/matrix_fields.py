"""Resizable, editable matrix grids for exact arithmetic."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import CalculationOperation, CalculationRequest
from mathforge.engine.matrices import BINARY_OPERATIONS, MAX_MATRIX_SIZE, MatrixOperation


class MatrixEditor(QWidget):
    changed = Signal()

    def __init__(self, name: str) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(f"Matrix {name}"), 0, 0, 1, 2)
        self.rows = QSpinBox()
        self.columns = QSpinBox()
        for index, (title, control) in enumerate((("Rows", self.rows), ("Columns", self.columns))):
            control.setRange(1, MAX_MATRIX_SIZE)
            control.setValue(2)
            control.setAccessibleName(f"Matrix {name} {title}")
            layout.addWidget(QLabel(title), 1, index)
            layout.addWidget(control, 2, index)
            control.valueChanged.connect(self._resize)
        self.table = QTableWidget()
        self.table.setAccessibleName(f"Matrix {name} entries")
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.itemChanged.connect(lambda _item: self.changed.emit())
        layout.addWidget(self.table, 3, 0, 1, 2)
        self._resize()

    def _resize(self, *_args) -> None:
        with QSignalBlocker(self.table):
            self.table.setRowCount(self.rows.value())
            self.table.setColumnCount(self.columns.value())
            for row in range(self.table.rowCount()):
                for col in range(self.table.columnCount()):
                    if self.table.item(row, col) is None:
                        item = QTableWidgetItem("0")
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        self.table.setItem(row, col, item)
            self.table.setFixedHeight(
                self.table.horizontalHeader().height() + self.table.rowCount() * 32 + 8
            )
        self.changed.emit()

    def restore(self, values: tuple[tuple[str, ...], ...]) -> None:
        with QSignalBlocker(self.rows), QSignalBlocker(self.columns):
            self.rows.setValue(len(values))
            self.columns.setValue(len(values[0]))
        self._resize()
        with QSignalBlocker(self.table):
            for row, cells in enumerate(values):
                for col, value in enumerate(cells):
                    self.table.item(row, col).setText(value)
        self.changed.emit()

    def values(self) -> tuple[tuple[str, ...], ...]:
        return tuple(
            tuple(self.table.item(row, col).text() for col in range(self.table.columnCount()))
            for row in range(self.table.rowCount())
        )


class MatrixFields(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        help_text = QLabel("Exact rational entries, e.g. 1/3 or 0.25. Maximum 6 × 6.")
        help_text.setWordWrap(True)
        help_text.setObjectName("muted")
        layout.addWidget(help_text)
        self.a = MatrixEditor("A")
        self.b = MatrixEditor("B")
        editors = QHBoxLayout()
        editors.setAlignment(Qt.AlignmentFlag.AlignTop)
        editors.addWidget(self.a, 1)
        editors.addWidget(self.b, 1)
        layout.addLayout(editors)
        self.a.changed.connect(self.changed.emit)
        self.b.changed.connect(self.changed.emit)
        self.configure(CalculationOperation.MATRIX_ADD)

    def configure(self, operation: CalculationOperation) -> None:
        self.b.setVisible(MatrixOperation(operation) in BINARY_OPERATIONS)

    def request(self, operation: CalculationOperation) -> CalculationRequest:
        return CalculationRequest(
            "",
            operation,
            matrix_a=self.a.values(),
            matrix_b=self.b.values() if MatrixOperation(operation) in BINARY_OPERATIONS else (),
        )
