"""Calculator workspace and presentation of application results."""

from PySide6.QtCore import QSignalBlocker, Qt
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
from mathforge.ui.calculus_fields import CalculusFields
from mathforge.ui.math_renderer import render_math


class MainWindow(QMainWindow):
    """Own the main layout and coordinate the arithmetic use case."""

    def __init__(self) -> None:
        super().__init__()
        self._workspace = "calculator"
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
        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setObjectName("workspaceScroll")
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setWidget(self._build_workspace())
        root_layout.addWidget(self.workspace_scroll, 1)
        self.setCentralWidget(root)

        self.statusBar().showMessage("Ready")
        self.statusBar().addPermanentWidget(QLabel("Offline"))
        self._focus_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._focus_shortcut.activated.connect(self.expression_input.setFocus)
        self._calculate_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        self._calculate_shortcut.activated.connect(self._calculate)
        self._cancel_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._cancel_shortcut.activated.connect(self._cancel_calculation)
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
        self.calculus_nav = QPushButton("Calculus")
        for button in (self.calculator_nav, self.algebra_nav, self.calculus_nav):
            button.setObjectName("navigationButton")
            button.setCheckable(True)
            layout.addWidget(button)
        self.calculator_nav.setChecked(True)
        self.calculator_nav.clicked.connect(lambda: self._select_workspace("calculator"))
        self.algebra_nav.clicked.connect(lambda: self._select_workspace("algebra"))
        self.calculus_nav.clicked.connect(lambda: self._select_workspace("calculus"))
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
        self.operation_choice.setAccessibleName("Calculation operation")
        self.operation_choice.hide()
        layout.addWidget(self.operation_choice)
        self.calculus_fields = CalculusFields()
        self.calculus_fields.hide()
        layout.addWidget(self.calculus_fields)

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

        self.calculus_help = QLabel(
            "Use * for multiplication; sin, cos, tan, exp, log, sqrt. Angles in radians."
        )
        self.calculus_help.setObjectName("muted")
        self.calculus_help.setWordWrap(True)
        self.calculus_help.hide()
        card_layout.addWidget(self.calculus_help)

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
        self.cancel_button.clicked.connect(self._cancel_calculation)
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
        self.result_note = QLabel()
        self.result_note.setObjectName("muted")
        self.result_note.setTextFormat(Qt.TextFormat.PlainText)
        self.result_note.setWordWrap(True)
        self.result_note.hide()
        result_layout.addWidget(self.result_note)
        layout.addWidget(result_card)
        self.expression_input.textChanged.connect(self._update_draft_state)
        self.operation_choice.currentIndexChanged.connect(self._operation_changed)
        self.calculus_fields.changed.connect(self._operation_changed)

        layout.addStretch()
        return workspace

    def _select_workspace(self, workspace: str) -> None:
        self._workspace = workspace
        self.calculator_nav.setChecked(workspace == "calculator")
        self.algebra_nav.setChecked(workspace == "algebra")
        self.calculus_nav.setChecked(workspace == "calculus")
        self.page_title.setText(workspace.capitalize())
        self.operation_choice.setVisible(workspace != "calculator")
        self.calculus_fields.setVisible(workspace == "calculus")
        self.calculus_help.setVisible(workspace == "calculus")
        with QSignalBlocker(self.operation_choice):
            self.operation_choice.clear()
            if workspace == "algebra":
                operations = (
                    ("Simplify", CalculationOperation.SIMPLIFY),
                    ("Expand", CalculationOperation.EXPAND),
                    ("Factor", CalculationOperation.FACTOR),
                )
            elif workspace == "calculus":
                operations = (
                    ("Derivative", CalculationOperation.DERIVATIVE),
                    ("Indefinite integral", CalculationOperation.ANTIDERIVATIVE),
                    ("Definite integral", CalculationOperation.DEFINITE_INTEGRAL),
                    ("Limit", CalculationOperation.LIMIT),
                )
            else:
                operations = ()
            for label, operation in operations:
                self.operation_choice.addItem(label, operation.value)
        self.expression_input.setPlaceholderText(
            {
                "calculator": "e.g. 1/3 + 1/6",
                "algebra": "e.g. (x + 2)^2",
                "calculus": "e.g. x*exp(x^2)",
            }[workspace]
        )
        height = 112 if workspace != "calculator" else 72
        self.result_output.setFixedHeight(height)
        self.result_stack.setFixedHeight(height)
        self._operation_changed()
        self.expression_input.setFocus()

    def _operation_changed(self) -> None:
        if self._workspace == "calculus" and self.operation_choice.currentData():
            self.calculus_fields.configure(
                CalculationOperation(self.operation_choice.currentData())
            )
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
        self.result_note.clear()
        self.result_note.hide()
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
        if self._workspace != "calculator":
            operation = CalculationOperation(self.operation_choice.currentData())
            request = (
                self.calculus_fields.request(expression, operation)
                if self._workspace == "calculus"
                else CalculationRequest(expression, operation)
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
            self.calculus_nav,
            self.calculus_fields,
            self.operation_choice,
            self.expression_input,
        ):
            widget.setEnabled(not busy)
        self.clear_button.setEnabled(not busy and bool(self.expression_input.text()))
        self.calculate_button.setEnabled(not busy and bool(self.expression_input.text().strip()))
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        if busy:
            self.statusBar().showMessage("Computing…")

    def _cancel_calculation(self) -> None:
        if self._worker.busy:
            self.cancel_button.setEnabled(False)
            self.statusBar().showMessage("Stopping…")
            self._worker.cancel()

    def _show_result(self, result: CalculationResult) -> None:
        self._set_busy(False)
        self._result = result
        is_exact = result.status is CalculationStatus.EXACT
        has_math = result.status in (
            CalculationStatus.EXACT,
            CalculationStatus.UNEVALUATED,
            CalculationStatus.CONDITIONAL,
            CalculationStatus.DIVERGENT,
        )
        self.result_note.setText(result.note)
        self.result_note.setVisible(bool(result.note))
        if self._workspace != "calculator" and has_math and result.formatted:
            self.result_output.setFont(self._math_font)
            self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.result_output.setPlainText(result.formatted)
        else:
            self.result_output.setFont(self._plain_font)
            self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
            self.result_output.setPlainText(result.text)
        self.result_stack.setCurrentWidget(self.result_output)
        if has_math:
            pixmap = render_math(result.latex)
            if pixmap is not None:
                self.formula_label.setPixmap(pixmap)
                self.formula_label.setAccessibleName(result.text)
                self.formula_label.adjustSize()
                self.result_stack.setCurrentWidget(self.math_view)
        self.latex_button.setEnabled(has_math and bool(result.latex))
        self.copy_button.setEnabled(has_math)
        if is_exact:
            self.result_title.setText("Exact result")
            self.statusBar().showMessage("Calculated exactly")
        elif has_math:
            titles = {
                CalculationStatus.UNEVALUATED: "Unevaluated result",
                CalculationStatus.CONDITIONAL: "Conditional result",
                CalculationStatus.DIVERGENT: "Unbounded result",
            }
            self.result_title.setText(titles[result.status])
            self.statusBar().showMessage(result.status.value.capitalize())
        else:
            self.result_title.setText(
                "Calculation stopped"
                if result.status in (CalculationStatus.CANCELLED, CalculationStatus.TIMEOUT)
                else "Calculation error"
            )
            self.statusBar().showMessage(result.status.value.capitalize())

        if self._workspace == "calculus":
            self.workspace_scroll.ensureWidgetVisible(self.result_stack, 8, 8)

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
