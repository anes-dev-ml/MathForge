"""Calculator workspace and presentation of application results."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
    calculate,
)
from mathforge.ui.calculation_worker import CalculationWorker
from mathforge.ui.math_renderer import render_math


class MainWindow(QMainWindow):
    """Own the main layout and coordinate the arithmetic use case."""

    def __init__(self) -> None:
        super().__init__()
        self._algebra = False
        self._result: CalculationResult | None = None
        self._worker = CalculationWorker(self)
        self._worker.finished.connect(self._show_result)
        self.setWindowTitle("MathForge")
        self.resize(1280, 800)
        self.setMinimumSize(760, 480)

        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_sidebar())
        scroll = QScrollArea()
        scroll.setObjectName("workspaceScroll")
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._build_workspace())
        root_layout.addWidget(scroll, 1)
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

        self.calculator_nav = QPushButton("Calculator")
        self.algebra_nav = QPushButton("Algebra")
        for button in (self.calculator_nav, self.algebra_nav):
            button.setObjectName("navigationButton")
            button.setCheckable(True)
            layout.addWidget(button)
        self.calculator_nav.setChecked(True)
        self.calculator_nav.clicked.connect(lambda: self._select_workspace(False))
        self.algebra_nav.clicked.connect(lambda: self._select_workspace(True))
        layout.addStretch()
        return sidebar

    def _build_workspace(self) -> QWidget:
        workspace = QWidget()
        workspace.setObjectName("workspace")
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(36, 20, 36, 20)
        layout.setSpacing(14)

        self.page_title = QLabel("Calculator")
        self.page_title.setObjectName("pageTitle")
        layout.addWidget(self.page_title)

        self.operation_choice = QComboBox()
        self.operation_choice.setAccessibleName("Algebra operation")
        for operation in (
            CalculationOperation.SIMPLIFY,
            CalculationOperation.EXPAND,
            CalculationOperation.FACTOR,
        ):
            self.operation_choice.addItem(operation.value.capitalize(), operation.value)
        self.operation_choice.currentIndexChanged.connect(self._operation_changed)
        self.operation_choice.hide()
        layout.addWidget(self.operation_choice)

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
        action_row = QHBoxLayout()
        action_row.addWidget(self.calculate_button, 1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._worker.cancel)
        self.cancel_button.hide()
        action_row.addWidget(self.cancel_button)
        card_layout.addLayout(action_row)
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
        self.latex_button = QPushButton("Copy LaTeX")
        self.latex_button.clicked.connect(self._copy_latex)
        self.latex_button.setEnabled(False)
        result_header.addWidget(self.latex_button)
        result_layout.addLayout(result_header)

        # A read-only text view keeps even large exact fractions selectable and scrollable.
        self.result_output = QPlainTextEdit()
        self.result_output.setObjectName("resultOutput")
        self.result_output.setAccessibleName("Calculation result")
        self.result_output.setReadOnly(True)
        self.result_output.setPlaceholderText("Enter an expression to calculate.")
        self.result_output.setFixedHeight(72)
        self._plain_font = self.result_output.font()
        self._math_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._math_font.setPointSize(13)
        self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.result_stack = QStackedWidget()
        self.result_stack.addWidget(self.result_output)
        self.result_stack.setFixedHeight(72)
        self.math_view = QScrollArea()
        self.math_view.setObjectName("mathView")
        self.math_view.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.formula_label = QLabel()
        self.formula_label.setContentsMargins(12, 10, 12, 10)
        self.math_view.setWidget(self.formula_label)
        self.result_stack.addWidget(self.math_view)
        result_layout.addWidget(self.result_stack)
        layout.addWidget(result_card)
        self.expression_input.textChanged.connect(self._update_draft_state)

        layout.addStretch()
        return workspace

    def _select_workspace(self, algebra: bool) -> None:
        self._algebra = algebra
        self.calculator_nav.setChecked(not algebra)
        self.algebra_nav.setChecked(algebra)
        self.page_title.setText("Algebra" if algebra else "Calculator")
        self.operation_choice.setVisible(algebra)
        self.expression_input.setPlaceholderText("e.g. (x + 2)^2" if algebra else "e.g. 1/3 + 1/6")
        self.calculate_button.setText("Calculate")
        height = 112 if algebra else 72
        self.result_output.setFixedHeight(height)
        self.result_stack.setFixedHeight(height)
        self._update_draft_state(self.expression_input.text())
        self.expression_input.setFocus()

    def _operation_changed(self) -> None:
        self._update_draft_state(self.expression_input.text())

    def _update_draft_state(self, text: str) -> None:
        self._result = None
        self.clear_button.setEnabled(bool(text))
        self.calculate_button.setEnabled(bool(text.strip()))
        # Edited input invalidates the previous output; never imply it still matches.
        self.result_output.clear()
        self.formula_label.clear()
        self.result_stack.setCurrentWidget(self.result_output)
        self.result_title.setText("Result")
        self.copy_button.setEnabled(False)
        self.latex_button.setEnabled(False)
        self.result_output.setFont(self._plain_font)
        self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.statusBar().showMessage("Ready")

    def _clear_expression(self) -> None:
        self.expression_input.clear()
        self.expression_input.setFocus()

    def _calculate(self) -> None:
        expression = self.expression_input.text()
        if not expression.strip() or self._worker.busy:
            return
        if self._algebra:
            request = CalculationRequest(
                expression, CalculationOperation(self.operation_choice.currentData())
            )
            self._update_draft_state(expression)
            self._set_busy(True)
            self._worker.start(request)
        else:
            self._show_result(calculate(CalculationRequest(expression)))

    def _set_busy(self, busy: bool) -> None:
        for widget in (
            self.calculator_nav,
            self.algebra_nav,
            self.operation_choice,
            self.expression_input,
        ):
            widget.setEnabled(not busy)
        self.clear_button.setEnabled(not busy and bool(self.expression_input.text()))
        self.calculate_button.setEnabled(not busy and bool(self.expression_input.text().strip()))
        self.cancel_button.setVisible(busy)
        if busy:
            self.statusBar().showMessage("Computing…")

    def _show_result(self, result: CalculationResult) -> None:
        self._set_busy(False)
        self._result = result
        is_exact = result.status is CalculationStatus.EXACT
        if self._algebra and is_exact and result.formatted:
            self.result_output.setFont(self._math_font)
            self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.result_output.setPlainText(result.formatted)
        else:
            self.result_output.setFont(self._plain_font)
            self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
            self.result_output.setPlainText(result.text)
        self.result_stack.setCurrentWidget(self.result_output)
        if is_exact:
            pixmap = render_math(result.latex)
            if pixmap is not None:
                self.formula_label.setPixmap(pixmap)
                self.formula_label.setAccessibleName(result.text)
                self.formula_label.adjustSize()
                self.result_stack.setCurrentWidget(self.math_view)
        self.latex_button.setEnabled(is_exact and bool(result.latex))
        self.copy_button.setEnabled(is_exact)
        if is_exact:
            self.result_title.setText("Exact result")
            self.statusBar().showMessage("Calculated exactly")
        else:
            self.result_title.setText(
                "Calculation stopped"
                if result.status in (CalculationStatus.CANCELLED, CalculationStatus.TIMEOUT)
                else "Calculation error"
            )
            self.statusBar().showMessage(result.status.value.capitalize())

    def _copy_result(self) -> None:
        if self.copy_button.isEnabled() and self._result is not None:
            QApplication.clipboard().setText(self._result.text)
            self.statusBar().showMessage("Result copied")

    def _copy_latex(self) -> None:
        if self.latex_button.isEnabled() and self._result is not None:
            QApplication.clipboard().setText(self._result.latex)
            self.statusBar().showMessage("LaTeX copied")

    def closeEvent(self, event) -> None:
        self._worker.shutdown()
        super().closeEvent(event)
