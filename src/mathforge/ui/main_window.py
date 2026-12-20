"""Calculator workspace and presentation of application results."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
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
from mathforge.storage.local_store import (
    Entry,
    LocalStore,
    Preferences,
    StorageError,
    workspace_for,
)
from mathforge.ui.advanced_fields import OPERATIONS, PLACEHOLDERS, AdvancedFields
from mathforge.ui.calculation_worker import CalculationWorker
from mathforge.ui.calculus_fields import CalculusFields
from mathforge.ui.equation_fields import EquationFields
from mathforge.ui.graph_workspace import GraphWorkspace
from mathforge.ui.library_workspace import LibraryWorkspace
from mathforge.ui.math_renderer import render_math
from mathforge.ui.matrix_fields import MatrixFields


class MainWindow(QMainWindow):
    """Own the main layout and coordinate the arithmetic use case."""

    def __init__(self, store: LocalStore | None = None, storage_warning: str = "") -> None:
        super().__init__()
        self._store = store if store is not None else LocalStore(":memory:")
        self._preferences = self._store.load_preferences()
        self._pending_request: CalculationRequest | None = None
        self._pending_colors: tuple[str, ...] = ()
        self._storage_warning = storage_warning
        self._workspace = "calculator"
        self._result: CalculationResult | None = None
        self._worker = CalculationWorker(self)
        self._worker.finished.connect(self._show_result)
        self.setWindowTitle("MathForge")
        self.resize(
            self._preferences.width if self._preferences.remember_size else 1280,
            self._preferences.height if self._preferences.remember_size else 800,
        )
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
        self.graph_workspace = GraphWorkspace()
        self.graph_workspace.requested.connect(self._start_graph)
        self.graph_workspace.cancel_requested.connect(self._cancel_calculation)
        self.graph_workspace.save_preset_requested.connect(self._save_preset)
        self.graph_scroll = QScrollArea()
        self.graph_scroll.setObjectName("workspaceScroll")
        self.graph_scroll.setWidgetResizable(True)
        self.graph_scroll.setWidget(self.graph_workspace)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.workspace_scroll)
        self.pages.addWidget(self.graph_scroll)
        self.library_workspace = LibraryWorkspace(self._store, self._preferences, storage_warning)
        self.library_workspace.restore_requested.connect(self._restore_entry)
        self.library_workspace.preferences_changed.connect(self._preferences_changed)
        self.library_scroll = QScrollArea()
        self.library_scroll.setObjectName("workspaceScroll")
        self.library_scroll.setWidgetResizable(True)
        self.library_scroll.setWidget(self.library_workspace)
        self.pages.addWidget(self.library_scroll)
        root_layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self.statusBar().showMessage("Ready")
        self.storage_indicator = QLabel("Session-only storage" if storage_warning else "")
        self.storage_indicator.setToolTip(storage_warning)
        self.storage_indicator.setVisible(bool(storage_warning))
        self.statusBar().addPermanentWidget(self.storage_indicator)
        self.statusBar().addPermanentWidget(QLabel("Offline"))
        self._focus_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._focus_shortcut.activated.connect(self._focus_input)
        self._calculate_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        self._calculate_shortcut.activated.connect(self._calculate)
        self._cancel_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._cancel_shortcut.activated.connect(self._cancel_calculation)
        self._select_workspace(self._preferences.startup_workspace)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(210)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 24, 18, 24)
        layout.setSpacing(5)

        brand = QLabel("MathForge")
        brand.setObjectName("brand")
        layout.addWidget(brand)

        self.calculator_nav = QPushButton("Calculator")
        self.algebra_nav = QPushButton("Algebra")
        self.calculus_nav = QPushButton("Calculus")
        self.equations_nav = QPushButton("Equations")
        self.matrices_nav = QPushButton("Linear algebra")
        self.graph_nav = QPushButton("Graphing")
        self.library_nav = QPushButton("Library")
        self.advanced_nav = QPushButton("Advanced")
        for button in (
            self.calculator_nav,
            self.algebra_nav,
            self.calculus_nav,
            self.equations_nav,
            self.matrices_nav,
            self.graph_nav,
            self.advanced_nav,
            self.library_nav,
        ):
            button.setObjectName("navigationButton")
            button.setCheckable(True)
            layout.addWidget(button)
        self.calculator_nav.setChecked(True)
        self.calculator_nav.clicked.connect(lambda: self._select_workspace("calculator"))
        self.algebra_nav.clicked.connect(lambda: self._select_workspace("algebra"))
        self.calculus_nav.clicked.connect(lambda: self._select_workspace("calculus"))
        self.equations_nav.clicked.connect(lambda: self._select_workspace("equations"))
        self.matrices_nav.clicked.connect(lambda: self._select_workspace("linear algebra"))
        self.graph_nav.clicked.connect(lambda: self._select_workspace("graphing"))
        self.library_nav.clicked.connect(lambda: self._select_workspace("library"))
        self.advanced_nav.clicked.connect(lambda: self._select_workspace("advanced"))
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
        self.advanced_fields = AdvancedFields()
        self.advanced_fields.hide()
        layout.addWidget(self.advanced_fields)
        self.equation_fields = EquationFields()
        self.equation_fields.hide()
        layout.addWidget(self.equation_fields)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 14, 20, 14)
        card_layout.setSpacing(10)

        label = self.expression_label = QLabel("&Expression")
        label.setObjectName("fieldLabel")
        self.expression_input = QLineEdit()
        self.expression_input.setObjectName("expressionInput")
        self.expression_input.setMinimumHeight(48)
        self.expression_input.setAccessibleName("Mathematical expression")
        self.expression_input.setPlaceholderText("e.g. 1/3 + 1/6")
        label.setBuddy(self.expression_input)
        card_layout.addWidget(label)

        self.calculus_help = QLabel(
            "Use * for multiplication; sin, cos, tan, exp, log, sqrt, abs; angles in radians."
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
        self.matrix_fields = MatrixFields()
        self.matrix_fields.hide()
        card_layout.addWidget(self.matrix_fields)

        self.calculate_button = QPushButton("Calculate")
        self.calculate_button.setObjectName("primaryButton")
        self.calculate_button.setEnabled(False)
        self.calculate_button.clicked.connect(self._calculate)
        self.expression_input.returnPressed.connect(self._calculate)
        action_row = QHBoxLayout()
        action_row.addWidget(self.calculate_button, 1)
        self.save_preset_button = QPushButton("Save preset")
        self.save_preset_button.setEnabled(False)
        self.save_preset_button.clicked.connect(self._save_preset)
        action_row.addWidget(self.save_preset_button)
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
        self.advanced_fields.changed.connect(self._operation_changed)
        self.equation_fields.changed.connect(self._operation_changed)
        self.matrix_fields.changed.connect(self._operation_changed)

        layout.addStretch()
        return workspace

    def _select_workspace(self, workspace: str) -> None:
        self._workspace = workspace
        self.calculator_nav.setChecked(workspace == "calculator")
        self.algebra_nav.setChecked(workspace == "algebra")
        self.calculus_nav.setChecked(workspace == "calculus")
        self.equations_nav.setChecked(workspace == "equations")
        self.matrices_nav.setChecked(workspace == "linear algebra")
        self.graph_nav.setChecked(workspace == "graphing")
        self.library_nav.setChecked(workspace == "library")
        self.advanced_nav.setChecked(workspace == "advanced")
        if workspace == "library":
            self.pages.setCurrentWidget(self.library_scroll)
            self.library_workspace.refresh()
            self.statusBar().showMessage("Ready")
            self._focus_input()
            return
        if workspace == "graphing":
            self.pages.setCurrentWidget(self.graph_scroll)
            self.statusBar().showMessage("Ready")
            self._focus_input()
            return
        self.pages.setCurrentWidget(self.workspace_scroll)
        self.page_title.setText(workspace.capitalize())
        self.equation_fields.setVisible(workspace == "equations")
        self.matrix_fields.setVisible(workspace == "linear algebra")
        self.operation_choice.setVisible(workspace != "calculator")
        self.calculus_fields.setVisible(workspace == "calculus")
        self.advanced_fields.setVisible(workspace == "advanced")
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
                    ("Limit (L’Hôpital)", CalculationOperation.LIMIT_LHOPITAL),
                )
            elif workspace == "equations":
                operations = (
                    ("Solve polynomial equation", CalculationOperation.SOLVE),
                    ("Solve linear system", CalculationOperation.LINEAR_SYSTEM),
                )
            elif workspace == "linear algebra":
                operations = (
                    ("A + B", CalculationOperation.MATRIX_ADD),
                    ("A − B", CalculationOperation.MATRIX_SUBTRACT),
                    ("A × B", CalculationOperation.MATRIX_MULTIPLY),
                    ("Transpose", CalculationOperation.TRANSPOSE),
                    ("Determinant", CalculationOperation.DETERMINANT),
                    ("Inverse", CalculationOperation.INVERSE),
                    ("Rank", CalculationOperation.RANK),
                    ("Reduced row echelon form", CalculationOperation.RREF),
                    ("Eigenvalues", CalculationOperation.EIGENVALUES),
                    ("Eigenvectors", CalculationOperation.EIGENVECTORS),
                )
            elif workspace == "advanced":
                operations = tuple((label, op) for label, op, _ in OPERATIONS)
            else:
                operations = ()
            for label, operation in operations:
                self.operation_choice.addItem(label, operation.value)
        self.expression_input.setPlaceholderText(
            {
                "calculator": "e.g. 1/3 + 1/6",
                "algebra": "e.g. (x + 2)^2",
                "calculus": "e.g. x*exp(x^2)",
                "equations": "e.g. x^2 - 4 = 0",
                "linear algebra": "",
                "advanced": "e.g. exp(x)",
            }[workspace]
        )
        height = (
            216 if workspace == "linear algebra" else (112 if workspace != "calculator" else 72)
        )
        self.result_output.setFixedHeight(height)
        self.result_stack.setFixedHeight(height)
        self.result_output.setPlaceholderText(
            "Enter matrix entries and calculate."
            if workspace == "linear algebra"
            else "Enter an equation to solve."
            if workspace == "equations"
            else "Enter an expression to calculate."
        )
        self._operation_changed()
        self._focus_input()

    def _operation_changed(self) -> None:
        if self._workspace == "calculus" and self.operation_choice.currentData():
            self.calculus_fields.configure(
                CalculationOperation(self.operation_choice.currentData())
            )
        operation = self.operation_choice.currentData()
        if self._workspace == "advanced" and operation:
            op = CalculationOperation(operation)
            self.advanced_fields.configure(op)
            self.expression_input.setPlaceholderText(PLACEHOLDERS[op])
        if self._workspace == "equations" and operation:
            self.equation_fields.configure(CalculationOperation(operation))
        if self._workspace == "linear algebra" and operation:
            self.matrix_fields.configure(CalculationOperation(operation))
        expression_visible = self._workspace != "linear algebra" and not self._is_system()
        self.expression_label.setVisible(expression_visible)
        self.expression_input.setVisible(expression_visible)
        self.clear_button.setVisible(expression_visible)
        self.expression_label.setText(
            "&Equation" if self._workspace == "equations" else "&Expression"
        )
        self._update_draft_state(self.expression_input.text())

    def _is_system(self) -> bool:
        return (
            self._workspace == "equations"
            and self.operation_choice.currentData() == CalculationOperation.LINEAR_SYSTEM.value
        )

    def _focus_input(self) -> None:
        if self._workspace == "library":
            self.library_workspace.search.setFocus()
        elif self._workspace == "graphing":
            self.graph_workspace.inputs[0].setFocus()
        elif self._workspace == "linear algebra":
            self.matrix_fields.a.table.setFocus()
        elif self._is_system():
            self.equation_fields.equations.setFocus()
        else:
            self.expression_input.setFocus()

    def _has_input(self) -> bool:
        if self._workspace == "linear algebra":
            return True
        if self._is_system():
            return bool(self.equation_fields.equations.toPlainText().strip())
        return bool(self.expression_input.text().strip())

    def _update_draft_state(self, text: str) -> None:
        self._result = None
        self.clear_button.setEnabled(bool(text))
        self.calculate_button.setEnabled(not self._worker.busy and self._has_input())
        self.save_preset_button.setEnabled(self.calculate_button.isEnabled())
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

    def _capture_math_request(self) -> CalculationRequest:
        expression = self.expression_input.text()
        if self._workspace == "calculator":
            return CalculationRequest(expression)
        operation = CalculationOperation(self.operation_choice.currentData())
        if self._workspace == "calculus":
            return self.calculus_fields.request(expression, operation)
        if self._workspace == "advanced":
            return self.advanced_fields.request(expression, operation)
        if self._workspace == "equations":
            return self.equation_fields.request(expression, operation)
        if self._workspace == "linear algebra":
            # Commit the active cell editor before taking the request snapshot.
            self.calculate_button.setFocus()
            return self.matrix_fields.request(operation)
        return CalculationRequest(expression, operation)

    def _calculate(self) -> None:
        if self._workspace == "library":
            return
        if self._workspace == "graphing":
            self.graph_workspace.plot()
            return
        if not self._has_input() or self._worker.busy:
            return
        request = self._capture_math_request()
        self._pending_request = request
        self._pending_colors = ()
        if self._workspace != "calculator":
            self._update_draft_state(self.expression_input.text())
            self._set_busy(True)
            self._worker.start(request)
        else:
            self._show_result(calculate(request))

    def _save_preset(self) -> None:
        if self._worker.busy or self._workspace == "library":
            return
        if self._workspace == "graphing":
            request, colors = self.graph_workspace.capture()
        else:
            request, colors = self._capture_math_request(), ()
        title, accepted = QInputDialog.getText(self, "Save preset", "Preset name:")
        if not accepted:
            return
        try:
            self._store.save_preset(title, request, colors)
        except StorageError as error:
            self.statusBar().showMessage(str(error))
            return
        self.statusBar().showMessage("Preset saved to local library")

    def _restore_entry(self, entry: Entry) -> None:
        if self._worker.busy:
            return
        request = entry.request
        workspace = workspace_for(request.operation)
        self._select_workspace(workspace)
        if workspace == "graphing":
            self.graph_workspace.restore(request, entry.colors)
        else:
            if workspace != "calculator":
                self.operation_choice.setCurrentIndex(
                    self.operation_choice.findData(request.operation.value)
                )
            self.expression_input.setText(request.expression)
            if workspace == "calculus":
                fields = self.calculus_fields
                fields.variable.setCurrentText(request.variable)
                fields.order.setValue(request.order)
                fields.lower.setText(request.lower)
                fields.upper.setText(request.upper)
                fields.point.setText(request.point)
                fields.direction.setCurrentIndex(fields.direction.findData(request.direction))
            elif workspace == "advanced":
                self.advanced_fields.restore(request)
            elif workspace == "equations":
                self.equation_fields.variables.setText(request.variables)
                self.equation_fields.domain.setCurrentIndex(
                    self.equation_fields.domain.findData(request.domain)
                )
                self.equation_fields.equations.setPlainText(
                    request.expression
                    if request.operation is CalculationOperation.LINEAR_SYSTEM
                    else ""
                )
            elif workspace == "linear algebra":
                self.matrix_fields.a.restore(request.matrix_a)
                if request.matrix_b:
                    self.matrix_fields.b.restore(request.matrix_b)
            self._update_draft_state(self.expression_input.text())
        self.statusBar().showMessage("Inputs restored; calculate when ready")

    def _preferences_changed(self, preferences: Preferences) -> None:
        self._preferences = preferences

    def _record_result(self, result: CalculationResult) -> None:
        request, colors = self._pending_request, self._pending_colors
        self._pending_request, self._pending_colors = None, ()
        if request is not None and self._preferences.record_history:
            try:
                self._store.record(request, result, colors)
            except StorageError as error:
                # Storage problems must never erase a valid mathematical result.
                self.storage_indicator.setText("History not saved")
                self.storage_indicator.setToolTip(str(error))
                self.storage_indicator.show()
                self.statusBar().showMessage(str(error))

    def _set_navigation_busy(self, busy: bool) -> None:
        for widget in (
            self.calculator_nav,
            self.algebra_nav,
            self.calculus_nav,
            self.equations_nav,
            self.matrices_nav,
            self.graph_nav,
            self.advanced_nav,
            self.library_nav,
        ):
            widget.setEnabled(not busy)

    def _start_graph(self, request: CalculationRequest) -> None:
        self._pending_request = request
        _, self._pending_colors = self.graph_workspace.capture()
        self._set_navigation_busy(True)
        self.statusBar().showMessage("Sampling…")
        self._worker.start(request)

    def _set_busy(self, busy: bool) -> None:
        self._set_navigation_busy(busy)
        for widget in (
            self.calculus_fields,
            self.advanced_fields,
            self.equation_fields,
            self.matrix_fields,
            self.operation_choice,
            self.expression_input,
        ):
            widget.setEnabled(not busy)
        self.clear_button.setEnabled(not busy and bool(self.expression_input.text()))
        self.calculate_button.setEnabled(not busy and self._has_input())
        self.save_preset_button.setEnabled(self.calculate_button.isEnabled())
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        if busy:
            self.statusBar().showMessage("Computing…")

    def _cancel_calculation(self) -> None:
        if self._worker.busy:
            if self._workspace == "graphing":
                self.graph_workspace.cancel_button.setEnabled(False)
            else:
                self.cancel_button.setEnabled(False)
            self.statusBar().showMessage("Stopping…")
            self._worker.cancel()

    def _show_result(self, result: CalculationResult) -> None:
        if self._workspace == "graphing":
            self._set_navigation_busy(False)
            self.graph_workspace.finish(result)
            self.statusBar().showMessage(result.status.value.capitalize())
            self._record_result(result)
            return
        self._set_busy(False)
        self._result = result
        is_exact = result.status is CalculationStatus.EXACT
        has_math = result.status in (
            CalculationStatus.EXACT,
            CalculationStatus.APPROXIMATE,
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
                CalculationStatus.APPROXIMATE: "Approximate result",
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

        if self._workspace in ("calculus", "equations", "linear algebra", "advanced"):
            self.workspace_scroll.ensureWidgetVisible(self.result_stack, 8, 8)
        self._record_result(result)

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
        try:
            if self._preferences.remember_size:
                self._store.save_window_size(self.width(), self.height())
        except StorageError:
            # Never block application shutdown on an unavailable database.
            pass
        finally:
            self._store.close()
        super().closeEvent(event)
