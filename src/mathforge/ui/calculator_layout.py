"""Responsive calculator composition and a read-only view of local history."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import CalculationOperation
from mathforge.storage.local_store import Entry, LocalStore, StorageError

CALCULATOR_MAX_WIDTH = 1120
CALCULATOR_SPLIT_WIDTH = 820
RECENT_LIMIT = 6


class CalculatorHistory(QFrame):
    """Restore inputs from the existing Library without recording a new calculation."""

    restore_requested = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        title = QLabel("Recent calculations")
        title.setObjectName("calculatorSectionTitle")
        layout.addWidget(title)
        self.message = QLabel()
        self.message.setObjectName("muted")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        self.entries = QListWidget()
        self.entries.setObjectName("calculatorHistory")
        self.entries.setAccessibleName("Recent calculator history")
        self.entries.setUniformItemSizes(True)
        self.entries.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.entries.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.entries.setMinimumWidth(0)
        layout.addWidget(self.entries)
        self.restore_button = QPushButton("Use expression")
        self.restore_button.setEnabled(False)
        self.restore_button.clicked.connect(self._restore)
        self.entries.currentItemChanged.connect(
            lambda item, _: self.restore_button.setEnabled(item is not None)
        )
        self.entries.itemActivated.connect(lambda _: self._restore())
        layout.addWidget(self.restore_button)

    def refresh(self, store: LocalStore, recording: bool) -> None:
        self.entries.clear()
        try:
            recent = store.entries(
                "history",
                operations=frozenset(
                    (
                        CalculationOperation.ARITHMETIC,
                        CalculationOperation.SCIENTIFIC,
                        CalculationOperation.CALCULATOR_COMPLEX,
                        CalculationOperation.PROGRAMMER,
                    )
                ),
                max_entries=RECENT_LIMIT,
            )
        except StorageError:
            self.message.setText("Recent calculations unavailable. Check the Library.")
            recent = []
        else:
            self.message.setText(
                "History recording is off."
                if not recording
                else ""
                if recent
                else "Your completed calculations will appear here."
            )
        self.message.setVisible(bool(self.message.text()))
        for entry in recent:
            expression = " ".join(entry.request.expression.split())
            if entry.request.operation is CalculationOperation.SCIENTIFIC:
                expression += f"  ·  {entry.request.angle_mode.upper()}"
            elif entry.request.operation is CalculationOperation.CALCULATOR_COMPLEX:
                expression += "  ·  Complex"
            elif entry.request.operation is CalculationOperation.PROGRAMMER:
                expression += (
                    f"  ·  {entry.request.word_size}-bit {'S' if entry.request.signed else 'U'}"
                )
            result = " ".join(entry.result.split())
            item = QListWidgetItem(f"{expression}\n{result}")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setSizeHint(QSize(0, 52))
            item.setToolTip(f"{expression[:300]}\n{result[:300]}")
            self.entries.addItem(item)
        self.entries.setVisible(bool(recent))
        self.entries.setFixedHeight(min(len(recent), 5) * 52 + 4)
        self.restore_button.setVisible(bool(recent))
        self.restore_button.setEnabled(False)

    def _restore(self):
        item = self.entries.currentItem()
        if item is not None:
            entry = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(entry, Entry):
                self.restore_requested.emit(entry)


class CalculatorBody(QWidget):
    """Keep the existing shared workbench intact outside Calculator."""

    def __init__(self, history: CalculatorHistory):
        super().__init__()
        self.history = history
        self.calculator_mode = False
        self.columns = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(16)
        self.workbench = QWidget()
        self.workbench_layout = QVBoxLayout(self.workbench)
        self.workbench_layout.setContentsMargins(0, 0, 0, 0)
        self.workbench_layout.setSpacing(14)
        self.columns.addWidget(self.workbench, 1)
        self.columns.addWidget(history, 0, Qt.AlignmentFlag.AlignTop)
        history.hide()

    def set_calculator_mode(self, active: bool) -> None:
        self.calculator_mode = active
        self.history.setVisible(active)
        self._reflow()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self) -> None:
        split = self.calculator_mode and self.width() >= CALCULATOR_SPLIT_WIDTH
        direction = QBoxLayout.Direction.LeftToRight if split else QBoxLayout.Direction.TopToBottom
        if self.columns.direction() != direction:
            # While split, the combined minimum hints must not prevent the
            # body itself from shrinking far enough to enter stacked mode.
            self.workbench.setSizePolicy(
                QSizePolicy.Policy.Ignored if split else QSizePolicy.Policy.Preferred,
                QSizePolicy.Policy.Preferred,
            )
            self.columns.setDirection(direction)
        if split:
            self.history.setMaximumWidth(280)
        else:
            self.history.setMaximumWidth(16777215)
