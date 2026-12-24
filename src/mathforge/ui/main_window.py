"""Calculator workspace and presentation of application results."""

import re
from dataclasses import dataclass, replace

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
    QSizePolicy,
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
from mathforge.engine.equations import normalize_equation
from mathforge.engine.graphing import MAX_GRAPH_FUNCTIONS
from mathforge.engine.math_input import (
    inspect_calculator_input,
    inspect_complex_input,
    inspect_math_input,
)
from mathforge.engine.matrices import reusable_matrix
from mathforge.engine.parsing import MAX_INPUT_LENGTH, CalculationLimit, InvalidExpression
from mathforge.engine.programmer import (
    DEFAULT_WORD_SIZE,
    WORD_SIZES,
    resolve_programmer_answer,
)
from mathforge.engine.scientific import (
    ANGLE_MODES,
    DEFAULT_ANGLE_MODE,
    DEFAULT_DISPLAY_PRECISION,
    DISPLAY_PRECISIONS,
    decimal_representation,
    resolve_answer,
)
from mathforge.engine.steps.models import SUPPORTED_OPERATIONS, Derivation
from mathforge.storage.local_store import (
    Entry,
    LocalStore,
    Preferences,
    StorageError,
    V2Store,
    workspace_for,
)
from mathforge.ui.advanced_fields import (
    FUNCTION_INPUTS,
    NAMED_OUTPUTS,
    OPERATIONS,
    PAIRED,
    AdvancedFields,
)
from mathforge.ui.algebra_fields import OPERATIONS as ALGEBRA_OPERATIONS
from mathforge.ui.algebra_fields import AlgebraFields
from mathforge.ui.calculation_worker import CalculationWorker
from mathforge.ui.calculator_layout import CALCULATOR_MAX_WIDTH, CalculatorBody, CalculatorHistory
from mathforge.ui.calculus_fields import OPERATIONS as CALCULUS_WORKSPACE_OPERATIONS
from mathforge.ui.calculus_fields import CalculusFields
from mathforge.ui.equation_fields import OPERATIONS as EQUATION_OPERATIONS
from mathforge.ui.equation_fields import EquationFields
from mathforge.ui.flow_layout import FlowLayout
from mathforge.ui.graph_calculus_panel import CALCULUS_OPERATIONS
from mathforge.ui.graph_workspace import GraphWorkspace
from mathforge.ui.library_workspace import LibraryWorkspace
from mathforge.ui.math_input_tools import MathInputTools
from mathforge.ui.math_renderer import render_math
from mathforge.ui.matrix_fields import (
    OPERATION_CHOICES as MATRIX_OPERATIONS,
)
from mathforge.ui.matrix_fields import (
    MatrixFields,
    MatrixOperationPicker,
    MatrixResultTable,
    matrix_tsv,
)
from mathforge.ui.navigation import WorkspaceNavigation
from mathforge.ui.step_viewer import StepViewer
from mathforge.ui.surface_workspace import SurfaceWorkspace


@dataclass(frozen=True, slots=True)
class WorkspaceDraft:
    expression: str = ""
    operation: str | None = None
    result: CalculationResult | None = None
    cursor: int = 0


class WorkbenchScrollContent(QWidget):
    """Keep wrapped controls at their required height inside the scroll area."""

    def heightForWidth(self, width: int) -> int:
        preferred = super().heightForWidth(width)
        layout = self.layout()
        if layout is None:
            return preferred
        return max(preferred, layout.minimumHeightForWidth(width))


class MainWindow(QMainWindow):
    """Own the main layout and coordinate the arithmetic use case."""

    def __init__(
        self,
        store: LocalStore | None = None,
        storage_warning: str = "",
        *,
        prefer_gpu: bool = False,
        prefer_fast_graph: bool = False,
    ) -> None:
        super().__init__()
        self._store = store if store is not None else V2Store(":memory:")
        self._preferences = self._store.load_preferences()
        try:
            self._angle_mode = self._store.load_angle_mode()
        except StorageError:
            self._angle_mode = DEFAULT_ANGLE_MODE
        self._calculator_context = ("scientific",)
        self._calculator_registers: dict[tuple, tuple[str, str]] = {}
        self._calculator_inputs: dict[str, str] = {}
        self._answer = ""
        self._memory = ""
        self._memory_pending = False
        self._decimal_mode = False
        self._pending_request: CalculationRequest | None = None
        self._explaining = False
        self._pending_colors: tuple[str, ...] = ()
        self._storage_warning = storage_warning
        self._workspace = ""
        self._drafts: dict[str, WorkspaceDraft] = {}
        self._result: CalculationResult | None = None
        self._prefer_formula = True
        self._result_base_height = 72
        self._formula_height = 72
        self._worker = CalculationWorker(self, reuse_graph=True)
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
        self.navigation = WorkspaceNavigation(self)
        self.navigation.requested.connect(self._select_workspace)
        root_layout.addWidget(self.navigation.sidebar)
        # Stable named navigation controls are also used by smoke tests.
        for name, workspace in (
            ("calculator", "calculator"),
            ("algebra", "algebra"),
            ("calculus", "calculus"),
            ("equations", "equations"),
            ("matrices", "linear algebra"),
            ("graph", "graphing"),
            ("surface", "surface"),
            ("advanced", "advanced"),
            ("library", "library"),
        ):
            setattr(self, f"{name}_nav", self.navigation.buttons[workspace])
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self.navigation.tabs)
        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setObjectName("workspaceScroll")
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setWidget(self._build_workspace())
        self.graph_workspace = GraphWorkspace(prefer_fast=prefer_fast_graph)
        self.graph_workspace.requested.connect(self._start_graph)
        self.graph_workspace.cancel_requested.connect(self._cancel_calculation)
        self.graph_workspace.superseded.connect(self._worker.cancel)
        self.graph_workspace.save_preset_requested.connect(self._save_preset)
        self.graph_scroll = self.graph_workspace
        self.pages = QStackedWidget()
        self.pages.addWidget(self.workspace_scroll)
        self.pages.addWidget(self.graph_scroll)
        self.surface_workspace = SurfaceWorkspace(prefer_gpu=prefer_gpu)
        self.surface_workspace.requested.connect(self._start_surface)
        self.surface_workspace.cancel_requested.connect(self._cancel_calculation)
        self.surface_workspace.save_preset_requested.connect(self._save_preset)
        self.pages.addWidget(self.surface_workspace)
        self.library_workspace = LibraryWorkspace(self._store, self._preferences, storage_warning)
        self.library_workspace.restore_requested.connect(self._restore_entry)
        self.library_workspace.preferences_changed.connect(self._preferences_changed)
        self.library_scroll = QScrollArea()
        self.library_scroll.setObjectName("workspaceScroll")
        self.library_scroll.setWidgetResizable(True)
        self.library_scroll.setWidget(self.library_workspace)
        self.pages.addWidget(self.library_scroll)
        content_layout.addWidget(self.pages, 1)
        root_layout.addWidget(content, 1)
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
        self._tab_shortcuts = []
        for sequence, offset in (("Ctrl+Tab", 1), ("Ctrl+Shift+Tab", -1)):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(lambda step=offset: self.navigation.cycle(step))
            self._tab_shortcuts.append(shortcut)
        self._select_workspace(self._preferences.startup_workspace)
        self.navigation.resize_for_window(self.width())
        self.math_input_tools.resize_for_window(self.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "navigation"):
            self.navigation.resize_for_window(event.size().width())
        if hasattr(self, "math_input_tools"):
            self.math_input_tools.resize_for_window(event.size().height())

    def _build_workspace(self) -> QWidget:
        workspace = WorkbenchScrollContent()
        workspace.setObjectName("workspace")
        outer = QVBoxLayout(workspace)
        outer.setContentsMargins(24, 20, 24, 20)
        self.workspace_content = QWidget()
        outer.addWidget(self.workspace_content, alignment=Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self.workspace_content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.page_title = QLabel("Calculator")
        self.page_title.setObjectName("pageTitle")
        layout.addWidget(self.page_title)

        self.operation_choice = QComboBox()
        self.operation_choice.setAccessibleName("Calculation operation")
        self.operation_choice.hide()
        layout.addWidget(self.operation_choice)
        self.algebra_fields = AlgebraFields()
        self.algebra_fields.hide()
        self.algebra_fields.operation_requested.connect(self._select_algebra_operation)
        self.algebra_fields.example_requested.connect(self._load_algebra_example)
        layout.addWidget(self.algebra_fields)
        self.calculus_fields = CalculusFields()
        self.calculus_fields.hide()
        self.calculus_fields.operation_requested.connect(self._select_calculus_operation)
        self.calculus_fields.example_requested.connect(self._load_calculus_example)
        layout.addWidget(self.calculus_fields)
        self.advanced_fields = AdvancedFields()
        self.advanced_fields.hide()
        self.advanced_fields.operation_requested.connect(self._select_advanced_operation)
        self.advanced_fields.example_requested.connect(self._load_advanced_example)
        layout.addWidget(self.advanced_fields)
        self.matrix_picker = MatrixOperationPicker()
        self.matrix_picker.hide()
        self.matrix_picker.operation_requested.connect(self._select_matrix_operation)
        self.matrix_picker.example_requested.connect(self._load_matrix_example)
        layout.addWidget(self.matrix_picker)
        self.equation_fields = EquationFields()
        self.equation_fields.hide()
        self.equation_fields.operation_requested.connect(self._select_equation_operation)
        self.equation_fields.example_requested.connect(self._load_equation_example)
        layout.addWidget(self.equation_fields)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 16, 16, 16)
        card_layout.setSpacing(10)

        label = self.expression_label = QLabel("&Expression")
        label.setObjectName("fieldLabel")
        self.expression_input = QLineEdit()
        self.expression_input.setObjectName("expressionInput")
        self.expression_input.setMinimumHeight(48)
        self.expression_input.setAccessibleName("Mathematical expression")
        self.expression_input.setPlaceholderText("e.g. 1/3 + 1/6 or sin(π/6)")
        label.setBuddy(self.expression_input)
        self.calculator_mode_controls = QWidget()
        mode_row = FlowLayout(self.calculator_mode_controls)
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_label = QLabel("Mode")
        self.calculator_mode_choice = QComboBox()
        self.calculator_mode_choice.setAccessibleName("Calculator mode")
        for mode in ("scientific", "complex", "programmer"):
            self.calculator_mode_choice.addItem(mode.capitalize(), mode)
        mode_label.setBuddy(self.calculator_mode_choice)
        mode_row.addWidget(mode_label)
        mode_row.addWidget(self.calculator_mode_choice)
        self.word_size_choice = QComboBox()
        self.word_size_choice.setAccessibleName("Programmer word size")
        for bits in WORD_SIZES:
            self.word_size_choice.addItem(f"{bits}-bit", bits)
        self.word_size_choice.setCurrentIndex(self.word_size_choice.findData(DEFAULT_WORD_SIZE))
        self.signed_choice = QComboBox()
        self.signed_choice.setAccessibleName("Programmer signedness")
        self.signed_choice.addItem("Signed", True)
        self.signed_choice.addItem("Unsigned", False)
        mode_row.addWidget(self.word_size_choice)
        mode_row.addWidget(self.signed_choice)
        card_layout.addWidget(self.calculator_mode_controls)
        self.calculator_angle_controls = QWidget()
        angle_row = QHBoxLayout(self.calculator_angle_controls)
        angle_row.setContentsMargins(0, 0, 0, 0)
        angle_label = QLabel("Angle unit")
        self.angle_mode_choice = QComboBox()
        self.angle_mode_choice.setAccessibleName("Calculator angle unit")
        self.angle_mode_choice.setToolTip(
            "Circular trig input and inverse trig output: radians, degrees or gradians. "
            "Hyperbolic functions do not use this setting."
        )
        for mode in ANGLE_MODES:
            self.angle_mode_choice.addItem(mode.upper(), mode)
        self.angle_mode_choice.setCurrentIndex(self.angle_mode_choice.findData(self._angle_mode))
        angle_label.setBuddy(self.angle_mode_choice)
        angle_row.addWidget(angle_label)
        angle_row.addWidget(self.angle_mode_choice)
        expression_header = FlowLayout()
        expression_header.addWidget(label, 1)
        expression_header.addWidget(self.calculator_angle_controls)
        card_layout.addLayout(expression_header)
        self.angle_mode_choice.currentIndexChanged.connect(self._angle_mode_changed)

        self.calculus_help = QLabel(
            "Implicit or explicit multiplication; use function parentheses. Angles are in radians."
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
        self.calculator_memory_controls = QWidget()
        memory_row = FlowLayout(self.calculator_memory_controls)
        memory_row.setContentsMargins(0, 0, 0, 0)
        memory_row.setSpacing(4)
        self.memory_indicator = QLabel("M —")
        self.memory_indicator.setObjectName("muted")
        memory_row.addWidget(self.memory_indicator)
        self.memory_buttons = {}
        for key, label, action in (
            ("Ans", "Insert previous exact answer", self._insert_answer),
            ("MC", "Clear memory", self._clear_memory),
            ("MR", "Recall memory into the expression", self._recall_memory),
            ("MS", "Store the current exact result", self._store_memory),
            ("M+", "Add the current exact result to memory", lambda: self._change_memory("+")),
            (
                "M-",
                "Subtract the current exact result from memory",
                lambda: self._change_memory("-"),
            ),
        ):
            button = QPushButton(key)
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.clicked.connect(action)
            memory_row.addWidget(button)
            self.memory_buttons[key] = button
        card_layout.addWidget(self.calculator_memory_controls)
        self.math_input_tools = MathInputTools(self.expression_input, separate_keypad=True)
        card_layout.addWidget(self.math_input_tools)
        card_layout.addWidget(self.advanced_fields.secondary_panel)
        self.advanced_fields.secondary_panel.hide()
        card_layout.addWidget(self.equation_fields.system_editor)
        self.equation_fields.system_editor.hide()
        self.matrix_fields = MatrixFields()
        self.matrix_fields.hide()
        card_layout.addWidget(self.matrix_fields)

        self.calculate_button = QPushButton("Calculate")
        self.calculate_button.setObjectName("primaryButton")
        self.calculate_button.setToolTip("Calculate (Ctrl+Enter)")
        self.calculate_button.setEnabled(False)
        self.calculate_button.clicked.connect(self._calculate)
        self.expression_input.returnPressed.connect(self._calculate)
        self.advanced_fields.secondary.returnPressed.connect(self._calculate)
        action_row = FlowLayout()
        action_row.addWidget(self.calculate_button, 1)
        self.save_preset_button = QPushButton("Save preset")
        self.save_preset_button.setEnabled(False)
        self.save_preset_button.clicked.connect(self._save_preset)
        action_row.addWidget(self.save_preset_button)
        self.graph_input_button = QPushButton("Add to graph")
        self.graph_input_button.setToolTip(
            "Add the original expression without replacing existing curves"
        )
        self.graph_input_button.clicked.connect(self._send_to_graph)
        self.graph_input_button.hide()
        action_row.addWidget(self.graph_input_button)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._cancel_calculation)
        self.cancel_button.hide()
        action_row.addWidget(self.cancel_button)
        card_layout.addLayout(action_row)
        self.calculator_history = CalculatorHistory()
        self.calculator_history.restore_requested.connect(self._restore_entry)
        self.calculator_body = CalculatorBody(self.calculator_history)
        self.calculator_body.workbench_layout.addWidget(card)

        result_card = QFrame()
        result_card.setObjectName("card")
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(16, 16, 16, 16)
        result_layout.setSpacing(10)

        result_header = FlowLayout()
        self.result_title = QLabel("Result")
        self.result_title.setObjectName("fieldLabel")
        result_header.addWidget(self.result_title, 1)
        self.result_presentation = QPushButton("Text")
        self.result_presentation.setObjectName("resultPresentation")
        self.result_presentation.setToolTip("Switch between typeset and text result")
        self.result_presentation.setAccessibleName("Switch result presentation")
        self.result_presentation.clicked.connect(self._toggle_result_presentation)
        self.result_presentation.hide()
        result_header.addWidget(self.result_presentation)
        self.steps_button = QPushButton("Show steps")
        self.steps_button.setToolTip("Generate a checked symbolic derivation")
        self.steps_button.clicked.connect(self._show_steps)
        self.steps_button.hide()
        result_header.addWidget(self.steps_button)
        self.copy_button = QPushButton("Copy")
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_result)
        result_header.addWidget(self.copy_button)
        self.latex_button = QPushButton("Copy LaTeX")
        self.latex_button.clicked.connect(self._copy_latex)
        self.latex_button.setEnabled(False)
        result_header.addWidget(self.latex_button)
        self.reuse_button = QPushButton("Use result")
        self.reuse_button.setToolTip("Use the exact value as the next expression")
        self.reuse_button.setEnabled(False)
        self.reuse_button.clicked.connect(self._reuse_result)
        result_header.addWidget(self.reuse_button)
        result_layout.addLayout(result_header)
        self.calculator_display_controls = QWidget()
        display_row = FlowLayout(self.calculator_display_controls)
        display_row.setContentsMargins(0, 0, 0, 0)
        self.decimal_toggle = QPushButton("Decimal")
        self.decimal_toggle.setCheckable(True)
        self.decimal_toggle.setToolTip("Switch exact/decimal without recalculating")
        self.decimal_toggle.toggled.connect(self._decimal_mode_changed)
        display_row.addWidget(self.decimal_toggle)
        digits_label = QLabel("Significant digits")
        self.precision_choice = QComboBox()
        self.precision_choice.setAccessibleName("Display significant digits")
        for digits in DISPLAY_PRECISIONS:
            self.precision_choice.addItem(str(digits), digits)
        self.precision_choice.setCurrentIndex(
            self.precision_choice.findData(DEFAULT_DISPLAY_PRECISION)
        )
        self.precision_choice.currentIndexChanged.connect(self._refresh_decimal_display)
        digits_label.setBuddy(self.precision_choice)
        display_row.addWidget(digits_label)
        display_row.addWidget(self.precision_choice)
        self.notation_choice = QComboBox()
        self.notation_choice.setAccessibleName("Decimal notation")
        for title, notation in (
            ("Auto", "auto"),
            ("Scientific", "scientific"),
            ("Engineering", "engineering"),
        ):
            self.notation_choice.addItem(title, notation)
        self.notation_choice.currentIndexChanged.connect(self._refresh_decimal_display)
        display_row.addWidget(self.notation_choice)
        result_layout.addWidget(self.calculator_display_controls)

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
        self.matrix_result_table = MatrixResultTable()
        self.result_stack.addWidget(self.matrix_result_table)
        result_layout.addWidget(self.result_stack)
        self.matrix_result_actions = QWidget()
        matrix_actions = FlowLayout(self.matrix_result_actions)
        matrix_actions.setContentsMargins(0, 0, 0, 0)
        self.matrix_result_shape = QLabel()
        self.matrix_result_shape.setObjectName("muted")
        matrix_actions.addWidget(self.matrix_result_shape, 1)
        self.matrix_copy_cells = QPushButton("Copy cells")
        self.matrix_copy_cells.clicked.connect(self._copy_matrix_cells)
        matrix_actions.addWidget(self.matrix_copy_cells)
        self.matrix_use_a = QPushButton("Use as A")
        self.matrix_use_a.clicked.connect(lambda: self._reuse_matrix("a"))
        matrix_actions.addWidget(self.matrix_use_a)
        self.matrix_use_b = QPushButton("Use as B")
        self.matrix_use_b.clicked.connect(lambda: self._reuse_matrix("b"))
        matrix_actions.addWidget(self.matrix_use_b)
        self.matrix_result_actions.hide()
        result_layout.addWidget(self.matrix_result_actions)
        self.decimal_label = QLabel()
        self.decimal_label.setObjectName("decimalPreview")
        self.decimal_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.decimal_label.setWordWrap(True)
        self.decimal_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.decimal_label.hide()
        result_layout.addWidget(self.decimal_label)
        self.result_note = QLabel()
        self.result_note.setObjectName("muted")
        self.result_note.setTextFormat(Qt.TextFormat.PlainText)
        self.result_note.setWordWrap(True)
        self.result_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.result_note.hide()
        result_layout.addWidget(self.result_note)
        self.calculator_body.workbench_layout.addWidget(result_card)
        self.step_viewer = StepViewer()
        self.calculator_body.workbench_layout.addWidget(self.step_viewer)
        self.keypad_card = QFrame()
        self.keypad_card.setObjectName("card")
        keypad_layout = QVBoxLayout(self.keypad_card)
        keypad_layout.setContentsMargins(16, 12, 16, 16)
        keypad_layout.addWidget(self.math_input_tools.keypad_panel)
        self.calculator_body.workbench_layout.addWidget(self.keypad_card)
        self.calculator_body.workbench_layout.addStretch()
        layout.addWidget(self.calculator_body)
        self.calculator_mode_choice.currentIndexChanged.connect(self._calculator_context_changed)
        self.word_size_choice.currentIndexChanged.connect(self._calculator_context_changed)
        self.signed_choice.currentIndexChanged.connect(self._calculator_context_changed)
        self.expression_input.textChanged.connect(self._update_draft_state)
        self.operation_choice.currentIndexChanged.connect(self._operation_changed)
        # A hidden editor can commit when a workspace is being switched.
        # Only refresh controls for the workspace that owns the changed input.
        for fields, owner in (
            (self.algebra_fields, "algebra"),
            (self.calculus_fields, "calculus"),
            (self.advanced_fields, "advanced"),
            (self.equation_fields, "equations"),
            (self.matrix_fields, "linear algebra"),
            (self.matrix_picker, "linear algebra"),
        ):
            fields.changed.connect(
                lambda workspace=owner: self._operation_changed()
                if self._workspace == workspace
                else None
            )

        layout.addStretch()
        return workspace

    def _select_workspace(self, workspace: str) -> None:
        if self._worker.busy:
            return
        if workspace == self._workspace:
            self.navigation.focus_workspace(workspace)
            self._focus_input()
            return
        if self._workspace and self._workspace not in ("graphing", "surface", "library"):
            self._drafts[self._workspace] = WorkspaceDraft(
                self.expression_input.text(),
                self.operation_choice.currentData(),
                self._result,
                self.expression_input.cursorPosition(),
            )
        if workspace not in ("graphing", "surface"):
            self._worker.release_idle()
        self._workspace = workspace
        self.graph_workspace.set_active(workspace == "graphing")
        self.surface_workspace.set_active(workspace == "surface")
        self.navigation.focus_workspace(workspace)
        if workspace == "library":
            self.pages.setCurrentWidget(self.library_scroll)
            self.library_workspace.refresh()
            self.statusBar().showMessage("Ready")
            self._focus_input()
            return
        if workspace == "surface":
            self.pages.setCurrentWidget(self.surface_workspace)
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
        calculator_mode = workspace == "calculator"
        self.workspace_content.setMaximumWidth(
            CALCULATOR_MAX_WIDTH
            if workspace
            in ("calculator", "algebra", "calculus", "equations", "linear algebra", "advanced")
            else 16777215
        )
        self.calculator_mode_controls.setVisible(calculator_mode)
        self.calculator_memory_controls.setVisible(calculator_mode)
        self._sync_calculator_controls()
        self.keypad_card.setVisible(calculator_mode)
        self.calculator_body.set_calculator_mode(calculator_mode)
        if calculator_mode:
            self._refresh_calculator_history()
        self.reuse_button.setVisible(workspace in ("calculator", "algebra"))
        self.equation_fields.setVisible(workspace == "equations")
        self.matrix_fields.setVisible(workspace == "linear algebra")
        self.matrix_picker.setVisible(workspace == "linear algebra")
        self.operation_choice.setVisible(
            workspace
            not in ("calculator", "algebra", "calculus", "equations", "linear algebra", "advanced")
        )
        self.graph_input_button.setVisible(workspace in ("calculus", "equations", "advanced"))
        self.graph_input_button.setToolTip(
            "After solving, plot the real polynomial residual (zeros are solutions) "
            "or a real x,y system. Rational and complex solutions stay in the solver."
            if workspace == "equations"
            else "Plot a Taylor approximation with its original function, "
            "or an interpolating polynomial."
            if workspace == "advanced"
            else "Add the original expression without replacing existing curves"
        )
        self.algebra_fields.setVisible(workspace == "algebra")
        self.calculus_fields.setVisible(workspace == "calculus")
        self.advanced_fields.setVisible(workspace == "advanced")
        self.calculus_help.setVisible(workspace == "calculus")
        with QSignalBlocker(self.operation_choice):
            self.operation_choice.clear()
            if workspace == "algebra":
                operations = tuple((label, op) for label, op, _, _ in ALGEBRA_OPERATIONS)
            elif workspace == "calculus":
                operations = tuple((label, op) for label, op, _, _ in CALCULUS_WORKSPACE_OPERATIONS)
            elif workspace == "equations":
                operations = tuple((label, op) for label, _, op, *_ in EQUATION_OPERATIONS)
            elif workspace == "linear algebra":
                operations = MATRIX_OPERATIONS
            elif workspace == "advanced":
                operations = tuple((label, op) for label, op, _ in OPERATIONS)
            else:
                operations = ()
            for label, operation in operations:
                self.operation_choice.addItem(label, operation.value)
        self.expression_input.setPlaceholderText(
            {
                "calculator": "e.g. 1/3 + 1/6 or sin(π/6)",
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
        self._result_base_height = height
        self.result_output.setFixedHeight(height)
        self.result_stack.setFixedHeight(height)
        self.result_output.setPlaceholderText(
            "Enter matrix entries and calculate."
            if workspace == "linear algebra"
            else "Enter an equation to solve."
            if workspace == "equations"
            else "Enter an expression to calculate."
        )
        draft = self._drafts.get(workspace, WorkspaceDraft())
        with QSignalBlocker(self.operation_choice), QSignalBlocker(self.expression_input):
            if draft.operation is not None:
                index = self.operation_choice.findData(draft.operation)
                if index >= 0:
                    self.operation_choice.setCurrentIndex(index)
            self.expression_input.setText(draft.expression)
            self.expression_input.setCursorPosition(draft.cursor)
        self._operation_changed()
        if calculator_mode:
            self._update_angle_placeholder()
        if draft.result is not None:
            self._render_math_result(draft.result)
        self._focus_input()

    def _select_algebra_operation(self, operation: str) -> None:
        if self._workspace == "algebra" and not self._worker.busy:
            self.operation_choice.setCurrentIndex(self.operation_choice.findData(operation))

    def _load_algebra_example(self, expression: str) -> None:
        if self._workspace == "algebra" and not self._worker.busy:
            self.expression_input.setText(expression)
            self.expression_input.setFocus()

    def _select_calculus_operation(self, operation: str) -> None:
        if self._workspace == "calculus" and not self._worker.busy:
            self.operation_choice.setCurrentIndex(self.operation_choice.findData(operation))

    def _load_calculus_example(self, request: CalculationRequest) -> None:
        if self._workspace == "calculus" and not self._worker.busy:
            self.calculus_fields.restore(request)
            self.expression_input.setText(request.expression)
            self.expression_input.setFocus()

    def _select_advanced_operation(self, operation: str) -> None:
        if self._workspace == "advanced" and not self._worker.busy:
            self.operation_choice.setCurrentIndex(self.operation_choice.findData(operation))

    def _load_advanced_example(self, request: CalculationRequest) -> None:
        if self._workspace == "advanced" and not self._worker.busy:
            self.expression_input.setText(self.advanced_fields.restore(request))
            self._focus_input()

    def _advanced_graph_available(self):
        return (
            self._workspace == "advanced"
            and self._result is not None
            and self._result.status is CalculationStatus.EXACT
            and self.operation_choice.currentData()
            in (
                CalculationOperation.TAYLOR.value,
                CalculationOperation.POLYNOMIAL_INTERPOLATION.value,
            )
        )

    def _send_advanced_to_graph(self):
        if not self._advanced_graph_available() or self._worker.busy:
            return
        request = self._capture_math_request()
        variable = request.variable if request.operation is CalculationOperation.TAYLOR else "x"
        sources = (
            (request.expression, self._result.text)
            if request.operation is CalculationOperation.TAYLOR
            else (self._result.text,)
        )
        try:
            expressions = []
            for source in sources:
                source = re.sub(r"\bE\b", "e", source)
                normalized = inspect_math_input(source, variables=frozenset((variable,))).normalized
                expressions.append(
                    re.sub(r"[A-Za-z]+", lambda m: "x" if m[0] == variable else m[0], normalized)
                )
            self._add_graph_expressions(tuple(expressions))
        except (InvalidExpression, CalculationLimit) as error:
            self.statusBar().showMessage(f"Cannot transfer polynomial: {error}")

    def _select_matrix_operation(self, operation: str) -> None:
        if self._workspace == "linear algebra" and not self._worker.busy:
            self.operation_choice.setCurrentIndex(self.operation_choice.findData(operation))

    def _load_matrix_example(self) -> None:
        if self._workspace == "linear algebra" and not self._worker.busy:
            operation = CalculationOperation(self.operation_choice.currentData())
            self.matrix_fields.load_example(operation)
            if operation is CalculationOperation.MATRIX_POWER:
                self.matrix_picker.power.setValue(2)
            self._focus_input()

    def _select_equation_operation(self, operation: str) -> None:
        if self._workspace == "equations" and not self._worker.busy:
            self.operation_choice.setCurrentIndex(self.operation_choice.findData(operation))

    def _load_equation_example(self, request: CalculationRequest) -> None:
        if self._workspace == "equations" and not self._worker.busy:
            self.equation_fields.restore(request)
            if request.operation is not CalculationOperation.LINEAR_SYSTEM:
                self.expression_input.setText(request.expression)
            self._focus_input()

    def _equation_graph_available(self) -> bool:
        if (
            self._workspace != "equations"
            or self._result is None
            or self._result.status is not CalculationStatus.EXACT
        ):
            return False
        request = self._capture_math_request()
        if request.domain != "real":
            return False
        if request.operation is CalculationOperation.SOLVE:
            return True
        return request.operation is CalculationOperation.LINEAR_SYSTEM and {
            name.strip() for name in request.variables.split(",")
        } == {"x", "y"}

    def _send_to_graph(self) -> None:
        if self._workspace == "calculus":
            self._send_calculus_to_graph()
        elif self._workspace == "advanced":
            self._send_advanced_to_graph()
        elif self._equation_graph_available() and not self._worker.busy:
            request = self._capture_math_request()
            names = frozenset(name.strip() for name in request.variables.split(","))
            try:
                if request.operation is CalculationOperation.SOLVE:
                    left, right = normalize_equation(request.expression, names)
                    variable = next(iter(names))
                    expression = re.sub(
                        r"[A-Za-z]+",
                        lambda m: "x" if m[0] == variable else m[0],
                        f"({left})-({right})",
                    )
                    self._add_graph_expressions((expression,))
                else:
                    lines = tuple(
                        "=".join(normalize_equation(line, names))
                        for line in request.expression.splitlines()
                        if line.strip()
                    )
                    self._add_graph_expressions(lines)
            except (InvalidExpression, CalculationLimit) as error:
                self.statusBar().showMessage(str(error))

    def _send_calculus_to_graph(self) -> None:
        if self._workspace != "calculus" or self._worker.busy:
            return
        try:
            normalized = self.math_input_tools.inspect(self.expression_input.text()).normalized
        except (InvalidExpression, CalculationLimit) as error:
            self.statusBar().showMessage(str(error))
            return
        variable = self.calculus_fields.variable.currentText()
        # The syntax adapter already validated names. Rename just the declared
        # variable token, never substrings in functions or constants.
        expression = re.sub(r"[A-Za-z]+", lambda m: "x" if m[0] == variable else m[0], normalized)
        self._add_graph_expressions((expression,))

    def _add_graph_expressions(self, expressions: tuple[str, ...]) -> None:
        if any(len(expression) > MAX_INPUT_LENGTH for expression in expressions):
            self.statusBar().showMessage("A graph expression exceeds the input length limit.")
            return
        graph = self.graph_workspace
        existing = {row.expression.text() for row in graph.rows}
        missing = tuple(dict.fromkeys(expr for expr in expressions if expr not in existing))
        empty = [row for row in graph.rows if not row.expression.text().strip()]
        if len(missing) > len(empty) + MAX_GRAPH_FUNCTIONS - len(graph.rows):
            self.statusBar().showMessage("Graph is full. Remove curves before adding these inputs.")
            return
        self._select_workspace("graphing")
        for expression in missing:
            if empty:
                row = empty.pop(0)
                row.expression.setText(expression)
            else:
                row = graph.add_row(expression)
            if row is not None:
                row.expression.setFocus()
                graph.rows_scroll.ensureWidgetVisible(row)
        self.statusBar().showMessage(
            "Added to graph. Press Plot if live plotting is off."
            if missing
            else "Expressions are already in the graph."
        )

    def _operation_changed(self) -> None:
        if self._workspace == "calculus" and self.operation_choice.currentData():
            self.calculus_fields.configure(
                CalculationOperation(self.operation_choice.currentData())
            )
        operation = self.operation_choice.currentData()
        if self._workspace == "algebra" and operation:
            self.algebra_fields.configure(CalculationOperation(operation))
        if self._workspace == "advanced" and operation:
            op = CalculationOperation(operation)
            self.advanced_fields.configure(op)
            self.expression_input.setPlaceholderText(self.advanced_fields.primary_placeholder(op))
        if self._workspace == "equations" and operation:
            self.equation_fields.configure(CalculationOperation(operation))
        if self._workspace == "linear algebra" and operation:
            self.matrix_picker.configure(CalculationOperation(operation))
            self.matrix_fields.configure(CalculationOperation(operation))
        self.equation_fields.system_editor.setVisible(self._is_system())
        advanced_op = (
            CalculationOperation(operation) if self._workspace == "advanced" and operation else None
        )
        self.advanced_fields.secondary_panel.setVisible(advanced_op in PAIRED)
        if advanced_op:
            self.graph_input_button.setVisible(
                advanced_op
                in (CalculationOperation.TAYLOR, CalculationOperation.POLYNOMIAL_INTERPOLATION)
            )
        expression_visible = self._workspace != "linear algebra" and not self._is_system()
        self.expression_label.setVisible(expression_visible)
        self.expression_input.setVisible(expression_visible)
        self.clear_button.setVisible(expression_visible)
        self.expression_label.setText(
            self.advanced_fields.input_label(advanced_op)
            if advanced_op
            else "&Equation"
            if self._workspace == "equations"
            else "&Expression"
        )
        self.calculate_button.setText("Solve" if self._workspace == "equations" else "Calculate")
        self.math_input_tools.configure(
            "equation"
            if self._workspace == "equations" and not self._is_system()
            else "calculus"
            if advanced_op in FUNCTION_INPUTS
            else self._workspace,
            self.equation_fields.variables.text().strip()
            if self._workspace == "equations"
            else self.advanced_fields.variable.currentText()
            if advanced_op in FUNCTION_INPUTS
            else self.calculus_fields.variable.currentText(),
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
        elif self._workspace == "surface":
            self.surface_workspace.focus_expression()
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
            return self.matrix_fields.dimension_state()[0]
        if self._workspace == "advanced" and self.operation_choice.currentData():
            return self.advanced_fields.has_required_inputs(
                self.expression_input.text(),
                CalculationOperation(self.operation_choice.currentData()),
            )
        if self._workspace == "equations" and not self.equation_fields.has_required_inputs():
            return False
        if self._is_system():
            return True
        if (
            self._workspace == "algebra"
            and self.operation_choice.currentData() == CalculationOperation.SUBSTITUTE.value
            and not self.algebra_fields.value.text().strip()
        ):
            return False
        if self._workspace == "calculus" and self.operation_choice.currentData():
            if not self.calculus_fields.has_required_inputs(
                CalculationOperation(self.operation_choice.currentData())
            ):
                return False
        return bool(self.expression_input.text().strip())

    def _update_draft_state(self, text: str) -> None:
        self._result = None
        self._refresh_memory_controls()
        self.decimal_toggle.setEnabled(False)
        self.steps_button.hide()
        self.step_viewer.reset()
        self.matrix_result_actions.hide()
        self.clear_button.setEnabled(
            bool(text)
            or (
                self._workspace == "advanced"
                and self.advanced_fields.secondary_panel.isVisible()
                and bool(self.advanced_fields.secondary.text())
            )
        )
        self.calculate_button.setEnabled(not self._worker.busy and self._has_input())
        self.save_preset_button.setEnabled(self.calculate_button.isEnabled())
        self.graph_input_button.setEnabled(
            not self._worker.busy and self._workspace == "calculus" and bool(text.strip())
        )
        # Edited input invalidates the previous output; never imply it still matches.
        self.result_output.clear()
        self.formula_label.clear()
        self.result_presentation.hide()
        self.result_stack.setFixedHeight(self._result_base_height)
        self.result_stack.setCurrentWidget(self.result_output)
        self.result_title.setText("Result")
        self.result_note.clear()
        self.result_note.hide()
        self.copy_button.setEnabled(False)
        self.latex_button.setEnabled(False)
        self.reuse_button.setEnabled(False)
        self.decimal_label.clear()
        self.decimal_label.hide()
        self.result_output.setFont(self._plain_font)
        self.result_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.statusBar().showMessage("Ready")

    def _clear_expression(self) -> None:
        if self._workspace == "advanced" and self.advanced_fields.secondary_panel.isVisible():
            self.advanced_fields.secondary.clear()
        self.expression_input.clear()
        self.expression_input.setFocus()

    def _current_reusable_value(self) -> str:
        if (
            self._workspace == "calculator"
            and self._result is not None
            and self._result.status is CalculationStatus.EXACT
        ):
            return self._result.reuse_expression
        return ""

    def _refresh_memory_controls(self) -> None:
        value = self._current_reusable_value()
        self.memory_indicator.setText("M ✓" if self._memory else "M —")
        self.memory_indicator.setToolTip(
            f"Exact memory: {self._memory}" if self._memory else "Memory is empty"
        )
        self.memory_buttons["Ans"].setEnabled(bool(self._answer))
        self.memory_buttons["Ans"].setToolTip(
            f"Previous exact answer: {self._answer}"
            if self._answer
            else "No reusable previous answer"
        )
        for key in ("MC", "MR"):
            self.memory_buttons[key].setEnabled(bool(self._memory))
        for key in ("MS", "M+", "M-"):
            self.memory_buttons[key].setEnabled(bool(value))

    def _insert_answer(self) -> None:
        self.math_input_tools.insert("Ans")

    def _recall_memory(self) -> None:
        if self._memory:
            self.math_input_tools.insert(f"({self._memory})")

    def _clear_memory(self) -> None:
        self._memory = ""
        self._refresh_memory_controls()

    def _store_memory(self) -> None:
        if value := self._current_reusable_value():
            self._memory = value
            self._refresh_memory_controls()

    def _change_memory(self, operator: str) -> None:
        value = self._current_reusable_value()
        if not value or self._worker.busy:
            return
        expression = f"({self._memory or '0'}){operator}({value})"
        try:
            request = self._mode_request(expression, memory=True)
        except (InvalidExpression, CalculationLimit) as error:
            self.statusBar().showMessage(f"Memory unchanged: {error}")
            return
        self._memory_pending = True
        self._set_busy(True)
        self._worker.start(request)

    def _decimal_mode_changed(self, checked: bool) -> None:
        self._decimal_mode = checked
        self._refresh_decimal_display()

    def _refresh_decimal_display(self, *_args) -> None:
        if self._workspace != "calculator":
            return
        result = self._result
        if self._mode() == "programmer":
            self.decimal_toggle.setEnabled(False)
            return
        notation = self.notation_choice.currentData()
        if result and result.complex_parts:
            real, imag, real_cache, imag_cache = result.complex_parts
            digits = self.precision_choice.currentData()
            a, a_approx = decimal_representation(real, real_cache, digits, notation)
            b, b_approx = decimal_representation(imag, imag_cache, digits, notation)
            if a and b:
                decimal = (
                    a
                    if imag == "0"
                    else (f"{a} {'-' if b.startswith('-') else '+'} {b.lstrip('-')}i")
                )
                approximate = a_approx or b_approx
            else:
                decimal, approximate = "", False
        else:
            decimal, approximate = (
                decimal_representation(
                    result.text, result.decimal, self.precision_choice.currentData(), notation
                )
                if result is not None and result.status is CalculationStatus.EXACT
                else ("", False)
            )
        self.decimal_toggle.setEnabled(bool(decimal))
        self.decimal_toggle.setText("Exact" if self._decimal_mode else "Decimal")
        if not decimal or result is None:
            return
        title = "Approximate decimal" if approximate else "Decimal"
        if self._decimal_mode:
            self.result_title.setText(title)
            self.result_output.setPlainText(decimal)
            self.result_stack.setCurrentWidget(self.result_output)
            self.result_stack.setFixedHeight(self._result_base_height)
            self.result_presentation.hide()
            self.decimal_label.hide()
            self.result_note.setVisible(bool(result.complex_parts and result.note))
            self.copy_button.setToolTip("Copy displayed decimal")
            self.latex_button.setToolTip("Copy exact LaTeX")
        else:
            self.result_title.setText("Exact result")
            self.result_output.setPlainText(result.text)
            if self._matrix_formula_available:
                self.result_presentation.show()
                self._apply_result_presentation()
            self.copy_button.setToolTip("Copy exact result")
            self.latex_button.setToolTip("Copy LaTeX")
            if result.complex_parts:
                self.result_note.setText(result.note)
                self.result_note.setVisible(bool(result.note))
                self.decimal_label.setText(f"{title}: {decimal}")
                self.decimal_label.show()
            elif result.decimal:
                self.result_note.setText(f"{title}: {decimal}")
                self.result_note.show()
            else:
                self.decimal_label.setText(
                    f"{title}: {decimal}" if "/" in result.text or notation != "auto" else ""
                )
                self.decimal_label.setVisible(bool(self.decimal_label.text()))

    def _mode(self) -> str:
        return self.calculator_mode_choice.currentData()

    def _sync_calculator_controls(self) -> None:
        active = self._workspace == "calculator"
        mode = self._mode()
        self.calculator_angle_controls.setVisible(active and mode == "scientific")
        self.calculator_display_controls.setVisible(active and mode != "programmer")
        self.word_size_choice.setVisible(active and mode == "programmer")
        self.signed_choice.setVisible(active and mode == "programmer")
        if active:
            self.math_input_tools.set_calculator_mode(mode)
            self._update_angle_placeholder()

    def _calculator_context_changed(self, *_args) -> None:
        mode = self._mode()
        context = (
            (mode, self.word_size_choice.currentData(), self.signed_choice.currentData())
            if mode == "programmer"
            else (mode,)
        )
        old = self._calculator_context
        if context == old:
            return
        self._calculator_registers[old] = (self._answer, self._memory)
        self._answer, self._memory = self._calculator_registers.get(context, ("", ""))
        self._calculator_context = context
        if self._workspace == "calculator":
            if mode != old[0]:
                self._calculator_inputs[old[0]] = self.expression_input.text()
                self.expression_input.setText(self._calculator_inputs.get(mode, ""))
            self._sync_calculator_controls()
            self._update_draft_state(self.expression_input.text())

    def _mode_request(self, expression: str, *, memory=False) -> CalculationRequest:
        mode = self._mode()
        if mode == "programmer":
            expression = resolve_programmer_answer(expression, self._answer)
            return CalculationRequest(
                expression,
                CalculationOperation.PROGRAMMER,
                word_size=self.word_size_choice.currentData(),
                signed=self.signed_choice.currentData(),
            )
        if mode == "complex":
            info = inspect_complex_input(expression)
            expression = resolve_answer(
                info.normalized, self._answer, inspector=inspect_complex_input
            )
            return CalculationRequest(expression, CalculationOperation.CALCULATOR_COMPLEX)
        if memory:
            return CalculationRequest(
                inspect_calculator_input(expression).normalized, CalculationOperation.SCIENTIFIC
            )
        raise InvalidExpression("Invalid calculator mode.")

    def _update_angle_placeholder(self) -> None:
        if self._mode() == "complex":
            self.expression_input.setPlaceholderText("e.g. (3+4i)/(1-i), sqrt(-2) · radians")
            return
        if self._mode() == "programmer":
            self.expression_input.setPlaceholderText("e.g. 0xFF & 0b1010 or 1 << 4")
            return
        angle = {"rad": "π/6", "deg": "30", "grad": "100"}[self._angle_mode]
        self.expression_input.setPlaceholderText(f"e.g. 1/3 + 1/6 or sin({angle})")

    def _angle_mode_changed(self, _index: int) -> None:
        mode = self.angle_mode_choice.currentData()
        if mode not in ANGLE_MODES or mode == self._angle_mode:
            return
        self._angle_mode = mode
        if self._workspace == "calculator":
            self._update_angle_placeholder()
            self._update_draft_state(self.expression_input.text())
        try:
            self._store.save_angle_mode(mode)
        except StorageError:
            self.statusBar().showMessage("Angle unit changed for this session; setting not saved")

    def _capture_math_request(self) -> CalculationRequest:
        expression = self.expression_input.text()
        if self._workspace == "calculator":
            if self._mode() != "scientific":
                return self._mode_request(expression)
            try:
                info = inspect_calculator_input(expression)
            except (InvalidExpression, CalculationLimit):
                # Preserve the immediate legacy arithmetic error path for malformed input.
                return CalculationRequest(expression)
            if re.search(r"\bans\b", info.normalized):
                expression = resolve_answer(info.normalized, self._answer)
            # New visual shorthand is normalized for the legacy arithmetic
            # evaluator; scientific requests already use the adapter themselves.
            if not info.scientific and any(char in expression for char in "²³·"):
                expression = info.normalized
            return CalculationRequest(
                expression,
                CalculationOperation.SCIENTIFIC
                if info.scientific
                else CalculationOperation.ARITHMETIC,
                angle_mode=self._angle_mode if info.scientific else DEFAULT_ANGLE_MODE,
            )
        if self._workspace in ("algebra", "calculus"):
            try:
                expression = self.math_input_tools.inspect(expression).normalized
            except (InvalidExpression, CalculationLimit):
                # The existing engine remains the authority for invalid inputs.
                pass
        operation = CalculationOperation(self.operation_choice.currentData())
        if self._workspace == "algebra":
            return self.algebra_fields.request(expression, operation)
        if self._workspace == "calculus":
            return self.calculus_fields.request(expression, operation)
        if self._workspace == "advanced":
            return self.advanced_fields.request(expression, operation)
        if self._workspace == "equations":
            return self.equation_fields.request(expression, operation)
        if self._workspace == "linear algebra":
            # Commit the active cell editor before taking the request snapshot.
            self.calculate_button.setFocus()
            return self.matrix_fields.request(
                operation,
                self.matrix_picker.power.value()
                if operation is CalculationOperation.MATRIX_POWER
                else 1,
            )
        return CalculationRequest(expression, operation)

    def _calculate(self) -> None:
        if self._workspace == "library":
            return
        if self._workspace == "surface":
            self.surface_workspace.plot()
            return
        if self._workspace == "graphing":
            self.graph_workspace.plot()
            return
        if not self._has_input() or self._worker.busy:
            return
        try:
            request = self._capture_math_request()
        except (InvalidExpression, CalculationLimit) as error:
            status = (
                CalculationStatus.LIMIT
                if isinstance(error, CalculationLimit)
                else CalculationStatus.INVALID
            )
            self._render_math_result(CalculationResult(status, str(error)))
            return
        self._pending_request = request
        self._pending_colors = ()
        if request.operation is not CalculationOperation.ARITHMETIC:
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
        elif self._workspace == "surface":
            request, colors = self.surface_workspace.capture(), ()
        else:
            try:
                request, colors = self._capture_math_request(), ()
            except (InvalidExpression, CalculationLimit) as error:
                self.statusBar().showMessage(str(error))
                return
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
        elif workspace == "surface":
            self.surface_workspace.restore(request)
        else:
            if workspace == "calculator":
                mode = (
                    "complex"
                    if request.operation is CalculationOperation.CALCULATOR_COMPLEX
                    else "programmer"
                    if request.operation is CalculationOperation.PROGRAMMER
                    else "scientific"
                )
                self.calculator_mode_choice.setCurrentIndex(
                    self.calculator_mode_choice.findData(mode)
                )
                if mode == "programmer":
                    self.word_size_choice.setCurrentIndex(
                        self.word_size_choice.findData(request.word_size)
                    )
                    self.signed_choice.setCurrentIndex(self.signed_choice.findData(request.signed))
                if request.operation is CalculationOperation.SCIENTIFIC:
                    self.angle_mode_choice.setCurrentIndex(
                        self.angle_mode_choice.findData(request.angle_mode)
                    )
            if workspace != "calculator":
                self.operation_choice.setCurrentIndex(
                    self.operation_choice.findData(request.operation.value)
                )
            if request.operation is not CalculationOperation.LINEAR_SYSTEM:
                self.expression_input.setText(request.expression)
            if workspace == "algebra":
                self.algebra_fields.restore(request)
            elif workspace == "calculus":
                self.calculus_fields.restore(request)
            elif workspace == "advanced":
                self.expression_input.setText(self.advanced_fields.restore(request))
            elif workspace == "equations":
                self.equation_fields.restore(request)
            elif workspace == "linear algebra":
                if request.operation is CalculationOperation.MATRIX_POWER:
                    self.matrix_picker.power.setValue(request.order)
                self.matrix_fields.a.restore(request.matrix_a)
                if request.matrix_b:
                    self.matrix_fields.b.restore(request.matrix_b)
            self._update_draft_state(self.expression_input.text())
        self.statusBar().showMessage("Inputs restored; calculate when ready")

    def _refresh_calculator_history(self) -> None:
        self.calculator_history.refresh(self._store, self._preferences.record_history)

    def _preferences_changed(self, preferences: Preferences) -> None:
        self._preferences = preferences

    def _record_result(self, result: CalculationResult) -> None:
        request, colors = self._pending_request, self._pending_colors
        self._pending_request, self._pending_colors = None, ()
        if request is not None and self._preferences.record_history:
            try:
                self._store.record(request, result, colors)
                if self._workspace == "calculator":
                    self._refresh_calculator_history()
            except StorageError as error:
                # Storage problems must never erase a valid mathematical result.
                self.storage_indicator.setText("History not saved")
                self.storage_indicator.setToolTip(str(error))
                self.storage_indicator.show()
                self.statusBar().showMessage(str(error))

    def _set_navigation_busy(self, busy: bool) -> None:
        self.navigation.set_busy(busy)

    def _start_surface(self, request: CalculationRequest) -> None:
        self._set_navigation_busy(True)
        self.statusBar().showMessage(
            "Computing surface…"
            if request.operation is CalculationOperation.SURFACE_CALCULUS
            else "Sampling surface…"
        )
        self._worker.start(request)

    def _start_graph(self, request: CalculationRequest) -> None:
        self._pending_request = self.graph_workspace.job_history_request or request
        self._pending_colors = self.graph_workspace.job_colors
        self._set_navigation_busy(True)
        self.statusBar().showMessage("Sampling…")
        self._worker.start(request)

    def _set_busy(self, busy: bool) -> None:
        self._set_navigation_busy(busy)
        for widget in (
            self.algebra_fields,
            self.calculus_fields,
            self.advanced_fields,
            self.advanced_fields.secondary_panel,
            self.equation_fields,
            self.equation_fields.system_editor,
            self.matrix_fields,
            self.matrix_picker,
            self.operation_choice,
            self.expression_input,
            self.math_input_tools,
            self.keypad_card,
            self.calculator_angle_controls,
            self.calculator_mode_controls,
            self.calculator_memory_controls,
            self.calculator_display_controls,
            self.calculator_history,
        ):
            widget.setEnabled(not busy)
        self.clear_button.setEnabled(not busy and bool(self.expression_input.text()))
        self.calculate_button.setEnabled(not busy and self._has_input())
        self.save_preset_button.setEnabled(self.calculate_button.isEnabled())
        self.graph_input_button.setEnabled(
            not busy
            and (
                (self._workspace == "calculus" and bool(self.expression_input.text().strip()))
                or self._equation_graph_available()
                or self._advanced_graph_available()
            )
        )
        self.steps_button.setEnabled(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        if busy:
            self.statusBar().showMessage("Computing…")

    def _cancel_calculation(self) -> None:
        if self._worker.busy:
            if self._workspace == "graphing":
                self.graph_workspace.mark_cancelled()
            elif self._workspace == "surface":
                self.surface_workspace.mark_cancelled()
            else:
                self.cancel_button.setEnabled(False)
            self.statusBar().showMessage("Stopping…")
            self._worker.cancel()

    def _show_steps(self) -> None:
        if self._worker.busy or self._result is None:
            return
        if self._result.derivation is not None:
            self.step_viewer.show_derivation(self._result.derivation)
            self.workspace_scroll.ensureWidgetVisible(self.step_viewer)
            return
        request = self._capture_math_request()
        if request.operation not in SUPPORTED_OPERATIONS:
            return
        self._explaining = True
        self._set_busy(True)
        self.statusBar().showMessage("Generating solution steps…")
        self._worker.start(replace(request, explain=True))

    def _finish_steps(self, result: CalculationResult) -> None:
        self._explaining = False
        self._set_busy(False)
        if self._result is None:
            return
        if (
            result.derivation is not None
            and result.text == self._result.text
            and result.status == self._result.status
        ):
            self._result = replace(self._result, derivation=result.derivation)
            derivation = result.derivation
        else:
            derivation = Derivation(
                "unsupported",
                note=(
                    "Steps were not generated: " + result.text[:256]
                    if result.derivation is None
                    else "The computed result changed; recalculate first."
                ),
            )
        self.step_viewer.show_derivation(derivation)
        self.workspace_scroll.ensureWidgetVisible(self.step_viewer)
        self.statusBar().showMessage("Solution steps" if derivation.steps else "Steps unavailable")

    def _show_result(self, result: CalculationResult) -> None:
        if self._memory_pending:
            self._memory_pending = False
            self._set_busy(False)
            value = result.reuse_expression if result.status is CalculationStatus.EXACT else ""
            if value:
                self._memory = value
                self.statusBar().showMessage("Memory updated")
            else:
                self.statusBar().showMessage("Memory unchanged: " + result.text[:160])
            self._refresh_memory_controls()
            return
        if self._explaining:
            self._finish_steps(result)
            return
        if self._workspace == "surface":
            self.surface_workspace.finish(result)
            if not self.surface_workspace._busy:
                self._set_navigation_busy(False)
                self.statusBar().showMessage(result.status.value.capitalize())
            return
        if self._workspace == "graphing":
            self._set_navigation_busy(False)
            record = self.graph_workspace.finish(result)
            analysis = (
                self._pending_request is not None
                and self._pending_request.operation is CalculationOperation.GRAPH_ANALYSIS
                and result.status is CalculationStatus.APPROXIMATE
            )
            calculus = (
                self._pending_request is not None
                and self._pending_request.operation in CALCULUS_OPERATIONS
                and result.status is CalculationStatus.APPROXIMATE
            )
            self.statusBar().showMessage(
                "Visual calculus"
                if calculus
                else "Graph analysis"
                if analysis
                else result.status.value.capitalize()
            )
            if record:
                self._record_result(result)
            else:
                self._pending_request, self._pending_colors = None, ()
            return
        self._set_busy(False)
        if (
            self._workspace == "calculator"
            and self._pending_request is not None
            and result.status is CalculationStatus.EXACT
        ):
            self._answer = result.reuse_expression
        self._render_math_result(result)
        self._record_result(result)

    def _render_math_result(self, result: CalculationResult) -> None:
        """Render cached or fresh output without recording it a second time."""
        self._result = result
        self.step_viewer.reset()
        self.steps_button.setVisible(
            self.operation_choice.currentData() in SUPPORTED_OPERATIONS
            and (
                result.status in (CalculationStatus.EXACT, CalculationStatus.CONDITIONAL)
                or (
                    self.operation_choice.currentData()
                    in ("numeric_root", "numeric_integral", "numeric_definite_integral")
                    and result.status is CalculationStatus.APPROXIMATE
                )
                or (
                    self.operation_choice.currentData() == "limit"
                    and result.status is CalculationStatus.DIVERGENT
                    and result.text in ("oo", "-oo")
                )
            )
        )
        if self._workspace == "equations":
            self.graph_input_button.setEnabled(self._equation_graph_available())
        if self._workspace == "advanced":
            self.graph_input_button.setEnabled(self._advanced_graph_available())
        is_exact = result.status is CalculationStatus.EXACT
        has_math = result.status in (
            CalculationStatus.EXACT,
            CalculationStatus.APPROXIMATE,
            CalculationStatus.UNEVALUATED,
            CalculationStatus.CONDITIONAL,
            CalculationStatus.DIVERGENT,
        )
        algebra_condition = (
            self._workspace == "algebra" and result.status is CalculationStatus.CONDITIONAL
        )
        self.result_note.setObjectName("algebraDomain" if algebra_condition else "muted")
        self.result_note.style().unpolish(self.result_note)
        self.result_note.style().polish(self.result_note)
        self.result_note.setText(
            result.note.replace(" != ", " ≠ ") if algebra_condition else result.note
        )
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
        self.result_stack.setFixedHeight(self._result_base_height)
        self.formula_label.clear()
        self.result_presentation.hide()
        self._matrix_formula_available = False
        if has_math:
            pixmap = render_math(result.latex)
            if pixmap is not None:
                self.formula_label.setPixmap(pixmap)
                self.formula_label.setAccessibleName(result.text)
                self.formula_label.adjustSize()
                self._formula_height = max(
                    self._result_base_height,
                    min(240, int(pixmap.deviceIndependentSize().height()) + 38),
                )
                self.result_presentation.show()
                self._matrix_formula_available = True
                self._apply_result_presentation()
        named_advanced = (
            self._workspace == "advanced"
            and is_exact
            and result.formatted
            and self.operation_choice.currentData() in {op.value for op in NAMED_OUTPUTS}
        )
        if named_advanced:
            self.result_output.setFont(self._plain_font)
            self.result_stack.setCurrentWidget(self.result_output)
            self.result_stack.setFixedHeight(
                max(self._result_base_height, 32 + 24 * len(result.formatted.splitlines()))
            )
            if self._matrix_formula_available:
                self.result_presentation.setText("Formula")
        matrix_cells = self._workspace == "linear algebra" and bool(result.matrix_values)
        self.matrix_result_actions.setVisible(matrix_cells)
        if matrix_cells:
            self.matrix_result_table.set_values(result.matrix_values)
            self.matrix_result_shape.setText(
                f"{len(result.matrix_values)} × {len(result.matrix_values[0])}"
            )
            can_reuse = reusable_matrix(result.matrix_values)
            for button in (self.matrix_use_a, self.matrix_use_b):
                button.setEnabled(can_reuse)
                button.setToolTip(
                    "Load exact cells into the selected input matrix"
                    if can_reuse
                    else "Result exceeds the exact input budget; copy cells instead."
                )
            self._show_matrix_grid()
        self.latex_button.setEnabled(has_math and bool(result.latex))
        self.copy_button.setEnabled(has_math)
        self.copy_button.setToolTip(
            "Copy expression only; select the domain conditions separately"
            if self._workspace == "algebra" and result.status is CalculationStatus.CONDITIONAL
            else "Copy result"
        )
        self.latex_button.setToolTip(
            "Copy formula only; domain conditions are shown separately"
            if self._workspace == "algebra" and result.status is CalculationStatus.CONDITIONAL
            else "Copy LaTeX"
        )
        calculator_exact = self._workspace == "calculator" and is_exact
        reusable = False
        if calculator_exact:
            reusable = bool(result.reuse_expression)
        if self._workspace == "algebra" and is_exact:
            try:
                self.math_input_tools.inspect(result.text)
                reusable = True
            except (InvalidExpression, CalculationLimit):
                pass
        self.reuse_button.setEnabled(reusable)
        self.reuse_button.setToolTip(
            "Use the exact value as the next expression"
            if reusable
            else "Conditional results retain domain restrictions and cannot be reused directly"
            if result.status is CalculationStatus.CONDITIONAL and self._workspace == "algebra"
            else "Result cannot be entered within the supported grammar and input budget"
        )
        self.decimal_label.clear()
        self.decimal_label.hide()
        if is_exact:
            if self._workspace == "equations":
                title = "Exact solution set"
                if result.text == "EmptySet":
                    title = "No solutions"
                elif result.note.startswith("Unique solution."):
                    title = "Unique solution"
                elif result.note.startswith("Infinitely many solutions."):
                    title = "Infinitely many solutions"
                elif result.note.startswith("Identity"):
                    title = "Identity"
                self.result_title.setText(title)
            elif self._workspace == "linear algebra" and result.text == "EmptySet":
                self.result_title.setText("No solution")
            elif self._workspace == "linear algebra" and result.note.startswith("Infinitely many"):
                self.result_title.setText("Infinitely many solutions")
            elif self._workspace == "linear algebra" and result.note.startswith("Unique solution"):
                self.result_title.setText("Unique solution")
            elif matrix_cells:
                self.result_title.setText("Exact matrix")
            else:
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

        if self._workspace == "calculator":
            self._refresh_memory_controls()
            self._refresh_decimal_display()
        if self._workspace in (
            "algebra",
            "calculus",
            "equations",
            "linear algebra",
            "advanced",
        ) or (self._workspace == "calculator" and self.height() < 700):
            target = self.matrix_result_actions if matrix_cells else self.result_stack
            self.workspace_scroll.ensureWidgetVisible(target, 8, 8)

    def _show_matrix_grid(self):
        self.result_stack.setCurrentWidget(self.matrix_result_table)
        self.result_stack.setFixedHeight(min(260, 45 + 34 * self.matrix_result_table.rowCount()))
        self.result_presentation.setText("Text")
        self.result_presentation.show()

    def _copy_matrix_cells(self):
        if self._result and self._result.matrix_values:
            QApplication.clipboard().setText(matrix_tsv(self._result.matrix_values))
            self.statusBar().showMessage("Exact matrix cells copied")

    def _reuse_matrix(self, target: str):
        if self._workspace != "linear algebra" or self._worker.busy or not self._result:
            return
        values = self._result.matrix_values
        if reusable_matrix(values):
            editor = self.matrix_fields.a if target == "a" else self.matrix_fields.b
            editor.restore(values)
            if editor.isVisible():
                editor.table.setFocus()
            self.statusBar().showMessage(f"Result loaded into matrix {target.upper()}.")

    def _toggle_result_presentation(self) -> None:
        if self._workspace == "linear algebra" and self._result and self._result.matrix_values:
            current = self.result_stack.currentWidget()
            if current is self.matrix_result_table:
                self.result_stack.setCurrentWidget(self.result_output)
                self.result_stack.setFixedHeight(self._result_base_height)
                self.result_presentation.setText(
                    "Formula" if self._matrix_formula_available else "Grid"
                )
            elif current is self.result_output and self._matrix_formula_available:
                self.result_stack.setCurrentWidget(self.math_view)
                self.result_stack.setFixedHeight(self._formula_height)
                self.result_presentation.setText("Grid")
            else:
                self._show_matrix_grid()
            return
        if (
            self._workspace == "advanced"
            and self._result
            and self.operation_choice.currentData() in {op.value for op in NAMED_OUTPUTS}
        ):
            if self.result_stack.currentWidget() is self.result_output:
                self.result_stack.setCurrentWidget(self.math_view)
                self.result_stack.setFixedHeight(self._formula_height)
                self.result_presentation.setText("Details")
            else:
                self.result_stack.setCurrentWidget(self.result_output)
                self.result_stack.setFixedHeight(
                    max(
                        self._result_base_height, 32 + 24 * len(self._result.formatted.splitlines())
                    )
                )
                self.result_presentation.setText("Formula")
            return
        self._prefer_formula = not self._prefer_formula
        self._apply_result_presentation()

    def _apply_result_presentation(self) -> None:
        if self._prefer_formula:
            self.result_stack.setCurrentWidget(self.math_view)
            self.result_stack.setFixedHeight(self._formula_height)
            self.result_presentation.setText("Text")
            self.math_view.horizontalScrollBar().setValue(0)
            self.math_view.verticalScrollBar().setValue(0)
        else:
            self.result_stack.setCurrentWidget(self.result_output)
            self.result_stack.setFixedHeight(self._result_base_height)
            self.result_presentation.setText("Formula")

    def _reuse_result(self) -> None:
        if self.reuse_button.isEnabled() and self._result is not None:
            expression = self._result.text
            if self._workspace == "calculator":
                expression = self._result.reuse_expression
            self.expression_input.setText(expression)
            self.expression_input.setFocus()

    def _copy_result(self) -> None:
        if self.copy_button.isEnabled() and self._result is not None:
            text = (
                self.result_output.toPlainText()
                if self._workspace == "calculator"
                and self._decimal_mode
                and self.decimal_toggle.isEnabled()
                else self._result.text
            )
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage("Result copied")

    def _copy_latex(self) -> None:
        if self.latex_button.isEnabled() and self._result is not None:
            QApplication.clipboard().setText(self._result.latex)
            self.statusBar().showMessage("LaTeX copied")

    def closeEvent(self, event) -> None:
        self.graph_workspace.set_active(False)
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
