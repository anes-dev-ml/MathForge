"""Calculator workspace and presentation of application results."""

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate


class MainWindow(QMainWindow):
    """Own the main layout and coordinate the arithmetic use case."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MathForge")
        self.resize(1280, 800)
        self.setMinimumSize(760, 480)

        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_sidebar())
        root_layout.addWidget(self._build_workspace(), 1)
        self.setCentralWidget(root)

        self.statusBar().showMessage("Ready")
        self.statusBar().addPermanentWidget(QLabel("Offline"))
        self._focus_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._focus_shortcut.activated.connect(self.expression_input.setFocus)
        self._calculate_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        self._calculate_shortcut.activated.connect(self._calculate)
        self.expression_input.setFocus()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(210)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 24, 18, 24)
        layout.setSpacing(20)

        brand = QLabel("MathForge")
        brand.setObjectName("brand")
        layout.addWidget(brand)

        current_page = QLabel("Calculator")
        current_page.setObjectName("navigationCurrent")
        layout.addWidget(current_page)
        layout.addStretch()
        return sidebar

    def _build_workspace(self) -> QWidget:
        workspace = QWidget()
        workspace.setObjectName("workspace")
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(36, 20, 36, 20)
        layout.setSpacing(14)

        title = QLabel("Calculator")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 14, 20, 14)
        card_layout.setSpacing(10)

        label = QLabel("&Expression")
        label.setObjectName("fieldLabel")
        self.expression_input = QLineEdit()
        self.expression_input.setObjectName("expressionInput")
        self.expression_input.setMinimumHeight(48)
        self.expression_input.setAccessibleName("Mathematical expression")
        self.expression_input.setPlaceholderText("e.g. 1/3 + 1/6")
        label.setBuddy(self.expression_input)
        card_layout.addWidget(label)

        input_row = QHBoxLayout()
        input_row.setSpacing(12)
        input_row.addWidget(self.expression_input, 1)
        self.clear_button = QPushButton("Clear")
        self.clear_button.setObjectName("clearExpression")
        self.clear_button.setEnabled(False)
        self.clear_button.clicked.connect(self._clear_expression)
        input_row.addWidget(self.clear_button)
        card_layout.addLayout(input_row)

        self.calculate_button = QPushButton("Calculate")
        self.calculate_button.setObjectName("primaryButton")
        self.calculate_button.setEnabled(False)
        self.calculate_button.clicked.connect(self._calculate)
        self.expression_input.returnPressed.connect(self._calculate)
        card_layout.addWidget(self.calculate_button)
        layout.addWidget(card)

        result_card = QFrame()
        result_card.setObjectName("card")
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(20, 14, 20, 14)
        result_layout.setSpacing(10)

        result_header = QHBoxLayout()
        self.result_title = QLabel("Result")
        self.result_title.setObjectName("fieldLabel")
        result_header.addWidget(self.result_title)
        result_header.addStretch()
        self.copy_button = QPushButton("Copy")
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_result)
        result_header.addWidget(self.copy_button)
        result_layout.addLayout(result_header)

        # A read-only text view keeps even large exact fractions selectable and scrollable.
        self.result_output = QPlainTextEdit()
        self.result_output.setObjectName("resultOutput")
        self.result_output.setAccessibleName("Calculation result")
        self.result_output.setReadOnly(True)
        self.result_output.setPlaceholderText("Enter an expression to calculate.")
        self.result_output.setFixedHeight(72)
        self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        result_layout.addWidget(self.result_output)
        layout.addWidget(result_card)
        self.expression_input.textChanged.connect(self._update_draft_state)

        layout.addStretch()
        return workspace

    def _update_draft_state(self, text: str) -> None:
        self.clear_button.setEnabled(bool(text))
        self.calculate_button.setEnabled(bool(text.strip()))
        # Edited input invalidates the previous output; never imply it still matches.
        self.result_output.clear()
        self.result_title.setText("Result")
        self.copy_button.setEnabled(False)
        self.statusBar().showMessage("Ready")

    def _clear_expression(self) -> None:
        self.expression_input.clear()
        self.expression_input.setFocus()

    def _calculate(self) -> None:
        if not self.expression_input.text().strip():
            return

        result = calculate(CalculationRequest(self.expression_input.text()))
        self.result_output.setPlainText(result.text)
        is_exact = result.status is CalculationStatus.EXACT
        self.copy_button.setEnabled(is_exact)
        if is_exact:
            self.result_title.setText("Exact result")
            self.statusBar().showMessage("Calculated exactly")
        else:
            self.result_title.setText("Calculation error")
            self.statusBar().showMessage(result.status.value.capitalize())

    def _copy_result(self) -> None:
        if self.copy_button.isEnabled():
            QApplication.clipboard().setText(self.result_output.toPlainText())
            self.statusBar().showMessage("Result copied")
