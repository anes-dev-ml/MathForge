"""Native text editing with safe syntax previews and mathematical templates."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mathforge.engine.algebra import ALLOWED_SYMBOLS
from mathforge.engine.equations import normalize_equation
from mathforge.engine.math_input import (
    CALCULATOR_FUNCTION_NAMES,
    COMPLEX_FUNCTION_NAMES,
    FUNCTION_NAMES,
    MathInput,
    inspect_calculator_input,
    inspect_complex_input,
    inspect_math_input,
)
from mathforge.engine.parsing import CalculationLimit, InvalidExpression
from mathforge.engine.programmer import inspect_programmer_input
from mathforge.ui.flow_layout import FlowLayout
from mathforge.ui.math_renderer import render_math


class MathInputTools(QWidget):
    """A lightweight companion to QLineEdit; does not run mathematical evaluation."""

    def __init__(self, editor: QLineEdit, *, separate_keypad: bool = False) -> None:
        super().__init__()
        self.editor = editor
        self.workspace = "calculator"
        self.calculator_mode = "scientific"
        self.variable = "x"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.quick_tools = QWidget()
        quick = FlowLayout(self.quick_tools)
        quick.setContentsMargins(0, 0, 0, 0)
        quick.setSpacing(5)
        self.quick_buttons = {}
        for label, template, tooltip in (
            ("a/b", "fraction", "Insert fraction"),
            ("xⁿ", "^", "Insert power"),
            ("x²", "square", "Square the selection or preceding base"),
            ("( )", "group", "Group expression"),
            ("√", "sqrt", "Insert square root"),
            ("π", "pi", "Insert π"),
        ):
            button = QPushButton(label)
            button.setObjectName("mathQuickKey")
            button.setToolTip(tooltip)
            button.setAccessibleName(tooltip)
            button.clicked.connect(lambda _checked=False, value=template: self.insert(value))
            quick.addWidget(button)
            self.quick_buttons[template] = button
        self.variable_button = QPushButton("Variables")
        self.variable_button.setObjectName("mathQuickKey")
        self.variable_button.setAccessibleName("Insert variable")
        self.variable_menu = QMenu(self.variable_button)
        self.variable_button.setMenu(self.variable_menu)
        quick.addWidget(self.variable_button)
        self.functions_button = QPushButton("Functions")
        self.functions_button.setObjectName("mathQuickKey")
        self.functions_button.setAccessibleName("Insert mathematical function")
        self.functions_menu = QMenu(self.functions_button)
        self.functions_button.setMenu(self.functions_menu)
        self._populate_functions()
        quick.addWidget(self.functions_button)
        layout.addWidget(self.quick_tools)

        self.preview_slot = QWidget()
        preview_layout = QVBoxLayout(self.preview_slot)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(0)
        self.preview_slot.hide()
        layout.addWidget(self.preview_slot)
        self.preview = QLabel()
        self.preview.setAccessibleName("Mathematical input preview")
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setContentsMargins(8, 4, 8, 4)
        self.preview_scroll = QScrollArea()
        self.preview_scroll.setObjectName("mathView")
        self.preview_scroll.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.preview_scroll.setFixedHeight(58)
        self.preview_scroll.setWidget(self.preview)
        self.preview_scroll.hide()
        preview_layout.addWidget(self.preview_scroll)
        self.message = QLabel()
        self.message.setObjectName("muted")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.hide()
        preview_layout.addWidget(self.message)

        self.keypad_toggle = QPushButton("Hide keypad")
        self.keypad_toggle.setObjectName("keypadToggle")
        self.keypad_toggle.clicked.connect(self._toggle_keypad)
        self.keypad_panel = QWidget()
        self.keypad_panel.setObjectName("calculatorKeypad")
        keypad_layout = QVBoxLayout(self.keypad_panel)
        keypad_layout.setContentsMargins(0, 0, 0, 0)
        keypad_layout.setSpacing(8)
        keypad_header = QHBoxLayout()
        keypad_header.addWidget(self.keypad_toggle)
        self.second_button = QPushButton("2nd")
        self.second_button.setCheckable(True)
        self.second_button.setObjectName("calculatorSecondKey")
        self.second_button.setToolTip("Switch between primary and secondary scientific functions")
        self.second_button.setAccessibleName("Secondary scientific functions")
        self.second_button.toggled.connect(self._update_second_keys)
        keypad_header.addWidget(self.second_button)
        keypad_header.addStretch()
        keypad_layout.addLayout(keypad_header)
        self._compact = False
        self._keypad_open = True
        self.keypad = QWidget()
        keys = QGridLayout(self.keypad)
        keys.setContentsMargins(0, 0, 0, 0)
        keys.setSpacing(5)
        self.buttons = {}
        for i, (label, template) in enumerate(
            (
                ("7", "7"),
                ("8", "8"),
                ("9", "9"),
                ("÷", "/"),
                ("sin", "sin"),
                ("sinh", "sinh"),
                ("sec", "sec"),
                ("4", "4"),
                ("5", "5"),
                ("6", "6"),
                ("×", "*"),
                ("cos", "cos"),
                ("cosh", "cosh"),
                ("csc", "csc"),
                ("1", "1"),
                ("2", "2"),
                ("3", "3"),
                ("−", "-"),
                ("tan", "tan"),
                ("tanh", "tanh"),
                ("cot", "cot"),
                ("0", "0"),
                (".", "."),
                ("( )", "group"),
                ("+", "+"),
                ("√", "sqrt"),
                ("log₁₀", "log10"),
                ("floor", "floor"),
                ("π", "pi"),
                ("e", "e"),
                ("a/b", "fraction"),
                ("a^b", "^"),
                ("ln", "ln"),
                ("n!", "factorial"),
                ("abs", "abs"),
            )
        ):
            button = QPushButton(label)
            button.setAccessibleName(f"Insert {label}")
            button.setToolTip(f"Insert {label}")
            button.setObjectName("mathKey")
            role = (
                "number"
                if template.isdigit() or template == "."
                else ("operator" if template in ("/", "*", "-", "+", "^") else "function")
            )
            button.setProperty("keyRole", role)
            button.setProperty("template", template)
            button.clicked.connect(
                lambda _checked=False, key=button: self.insert(key.property("template"))
            )
            row, col = divmod(i, 7)
            keys.addWidget(button, row, col)
            keys.setColumnStretch(col, 1)
            self.buttons[template] = button
        self._second_keys = {
            "sin": ("sin", "asin", "sin⁻¹"),
            "cos": ("cos", "acos", "cos⁻¹"),
            "tan": ("tan", "atan", "tan⁻¹"),
            "sqrt": ("√", "cbrt", "∛"),
            "ln": ("ln", "exp", "eˣ"),
            "sinh": ("sinh", "asinh", "sinh⁻¹"),
            "cosh": ("cosh", "acosh", "cosh⁻¹"),
            "tanh": ("tanh", "atanh", "tanh⁻¹"),
            "log10": ("log₁₀", "log2", "log₂"),
            "sec": ("sec", "asec", "sec⁻¹"),
            "csc": ("csc", "acsc", "csc⁻¹"),
            "cot": ("cot", "acot", "cot⁻¹"),
            "floor": ("floor", "ceil", "ceil"),
        }
        keypad_layout.addWidget(self.keypad)
        self.mode_keypads = {}
        self.mode_buttons = {}
        for mode, templates in (
            (
                "complex",
                (
                    "7",
                    "8",
                    "9",
                    "/",
                    "i",
                    "conj",
                    "4",
                    "5",
                    "6",
                    "*",
                    "re",
                    "im",
                    "1",
                    "2",
                    "3",
                    "-",
                    "abs",
                    "arg",
                    "0",
                    ".",
                    "group",
                    "+",
                    "sqrt",
                    "exp",
                    "pi",
                    "e",
                    "^",
                    "sin",
                    "cos",
                    "ln",
                ),
            ),
            (
                "programmer",
                (
                    "7",
                    "8",
                    "9",
                    "/",
                    "&",
                    "|",
                    "4",
                    "5",
                    "6",
                    "*",
                    "^",
                    "~",
                    "1",
                    "2",
                    "3",
                    "-",
                    "<<",
                    ">>",
                    "0",
                    "group",
                    "%",
                    "+",
                    "0x",
                    "0b",
                    "A",
                    "B",
                    "C",
                    "D",
                    "E",
                    "F",
                    "0o",
                ),
            ),
        ):
            panel = QWidget()
            grid = QGridLayout(panel)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(5)
            buttons = {}
            for index, template in enumerate(templates):
                label = {"group": "( )", "^": "XOR" if mode == "programmer" else "a^b"}.get(
                    template, template
                )
                button = QPushButton(label.replace("&", "&&"))
                button.setObjectName("mathKey")
                button.setToolTip(f"Insert {template}")
                button.clicked.connect(lambda _, value=template: self.insert(value))
                row, col = divmod(index, 6)
                grid.addWidget(button, row, col)
                grid.setColumnStretch(col, 1)
                buttons[template] = button
            self.mode_keypads[mode] = panel
            self.mode_buttons[mode] = buttons
            keypad_layout.addWidget(panel)
            panel.hide()
        if not separate_keypad:
            layout.addWidget(self.keypad_panel)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.refresh_preview)
        editor.textChanged.connect(self.schedule_preview)
        self.next_field = QShortcut(QKeySequence("Ctrl+Space"), editor)
        self.next_field.setContext(Qt.ShortcutContext.WidgetShortcut)
        self.next_field.activated.connect(self.focus_next_placeholder)
        self.quick_buttons["fraction"].setToolTip(
            "Insert fraction; Ctrl+Space moves to next empty field"
        )

    def set_calculator_mode(self, mode: str) -> None:
        self.calculator_mode = mode
        self.configure(self.workspace, self.variable)

    def _function_names(self):
        if self.workspace != "calculator":
            return FUNCTION_NAMES
        if self.calculator_mode == "complex":
            return COMPLEX_FUNCTION_NAMES
        if self.calculator_mode == "programmer":
            return frozenset()
        return CALCULATOR_FUNCTION_NAMES

    def configure(self, workspace: str, variable: str = "x") -> None:
        self.workspace = workspace
        self.variable = variable
        supported = workspace in ("calculator", "algebra", "calculus", "equation")
        self.setVisible(supported)
        self.keypad_panel.setVisible(workspace == "calculator")
        programmer = workspace == "calculator" and self.calculator_mode == "programmer"
        self.quick_tools.setVisible(not programmer)
        self.quick_buttons["sqrt"].setVisible(workspace not in ("algebra", "equation"))
        self.quick_buttons["pi"].setVisible(workspace not in ("algebra", "equation"))
        self.functions_button.setVisible(workspace not in ("algebra", "equation"))
        self.variable_button.setVisible(workspace in ("algebra", "calculus", "equation"))
        self._populate_functions()
        self.variable_menu.clear()
        if workspace in ("algebra", "calculus", "equation"):
            names = sorted(ALLOWED_SYMBOLS) if workspace == "algebra" else (variable,)
            for name in names:
                if name not in ALLOWED_SYMBOLS:
                    continue
                self.variable_menu.addAction(name, lambda value=name: self.insert(value))
        self.next_field.setEnabled(supported)
        self._update_keypad()
        self.schedule_preview()

    def _populate_functions(self) -> None:
        self.functions_menu.clear()
        names = self._function_names()
        for name in sorted(names):
            if not name.endswith("rad") and name != "ceiling":
                self.functions_menu.addAction(name, lambda value=name: self.insert(value))

    def resize_for_window(self, height: int) -> None:
        compact = height < 700
        if compact != self._compact:
            self._compact = compact
            self._keypad_open = not compact
            self._update_keypad()

    def _toggle_keypad(self) -> None:
        self._keypad_open = not self._keypad_open
        self._update_keypad()

    def _update_second_keys(self, enabled: bool) -> None:
        for primary, (label, secondary, second_label) in self._second_keys.items():
            button = self.buttons[primary]
            template = secondary if enabled else primary
            button.setText(second_label if enabled else label)
            button.setProperty("template", template)
            button.setAccessibleName(f"Insert {template}")
            button.setToolTip(f"Insert {template}")

    def _update_keypad(self) -> None:
        opened = self.workspace == "calculator" and self._keypad_open
        self.second_button.setVisible(opened and self.calculator_mode == "scientific")
        self.keypad.setVisible(opened and self.calculator_mode == "scientific")
        for mode, panel in self.mode_keypads.items():
            panel.setVisible(opened and self.calculator_mode == mode)
        self.keypad_toggle.setText("Hide keypad" if self._keypad_open else "Show keypad")

    def inspect(self, text: str):
        if self.workspace == "equation":
            if self.variable not in ALLOWED_SYMBOLS:
                raise InvalidExpression("Choose one supported variable: a, b, c, t, x, y or z.")
            variables = frozenset((self.variable,))
            left, right = normalize_equation(text, variables)
            sides = [
                inspect_math_input(
                    side, variables=variables, functions=frozenset(), constants=frozenset()
                )
                for side in (left, right)
            ]
            return MathInput(f"{left}={right}", f"{sides[0].latex}={sides[1].latex}", True)
        if self.workspace == "algebra":
            return inspect_math_input(
                text, variables=ALLOWED_SYMBOLS, functions=frozenset(), constants=frozenset()
            )
        if self.workspace == "calculus":
            return inspect_math_input(text, variables=frozenset((self.variable,)))
        if self.calculator_mode == "complex":
            return inspect_complex_input(text)
        if self.calculator_mode == "programmer":
            # The integer parser validates syntax; no MathText interpretation of
            # programmer XOR, shifts or raw base literals.
            return MathInput(inspect_programmer_input(text), "", False)
        return inspect_calculator_input(text)

    def schedule_preview(self, *_args) -> None:
        self.timer.stop()
        self.preview_scroll.hide()
        self.preview.clear()
        self.message.hide()
        active = self.workspace in ("calculator", "algebra", "calculus", "equation") and bool(
            self.editor.text().strip()
        )
        self.preview_slot.setVisible(active)
        if active:
            self.preview_slot.setMinimumHeight(self.preview_scroll.height())
            self.message.setText("Updating syntax preview…")
            self.message.show()
            self.timer.start()
        else:
            self.preview_slot.setMinimumHeight(0)
            self.preview_scroll.setFixedHeight(58)

    def refresh_preview(self) -> None:
        if self.workspace not in ("calculator", "algebra", "calculus", "equation"):
            return
        try:
            info = self.inspect(self.editor.text())
        except (InvalidExpression, CalculationLimit) as error:
            self.message.setText(f"Syntax: {error}")
            self.message.show()
            return
        if self.workspace == "calculator" and self.calculator_mode == "programmer":
            self.message.setText("Integer syntax valid · evaluate to see all bases")
            self.message.show()
            return
        pixmap = render_math(info.latex)
        if pixmap is not None:
            self.message.hide()
            self.preview.setPixmap(pixmap)
            self.preview.adjustSize()
            height = max(58, min(144, int(pixmap.deviceIndependentSize().height()) + 28))
            self.preview_scroll.setFixedHeight(height)
            self.preview_slot.setMinimumHeight(height)
            self.preview_scroll.show()
            self.preview_scroll.horizontalScrollBar().setValue(0)
            self.preview_scroll.verticalScrollBar().setValue(0)
        else:
            self.message.setText("Syntax preview unavailable; calculation is still available.")
            self.message.show()

    def focus_next_placeholder(self) -> None:
        """Jump forward to an empty pair, without intercepting normal Tab navigation."""
        if not self.editor.isEnabled() or not self.next_field.isEnabled():
            return
        position = self.editor.cursorPosition()
        index = self.editor.text().find("()", position)
        if index >= 0:
            self.editor.setCursorPosition(index + 1)

    def insert(self, template: str) -> None:
        if not self.editor.isEnabled():
            return
        selected = self.editor.selectedText()
        start = self.editor.selectionStart() if selected else self.editor.cursorPosition()
        if template in self._function_names():
            text = f"{template}({selected})"
            cursor = len(template) + 1 + len(selected)
        elif template == "group":
            text = f"({selected})"
            cursor = 1 + len(selected)
        elif template == "fraction":
            text = f"({selected})/()"
            cursor = len(selected) + 4 if selected else 1
        elif template == "square":
            text = f"({selected})^2" if selected else "^2"
            cursor = len(text)
        elif template == "^" and not (
            self.workspace == "calculator" and self.calculator_mode == "programmer"
        ):
            text = f"({selected})^()" if selected else "^()"
            cursor = len(text) - 1
        else:
            text = template
            cursor = len(text)
        self.editor.insert(text)
        self.editor.setCursorPosition(start + cursor)
        self.editor.setFocus()
