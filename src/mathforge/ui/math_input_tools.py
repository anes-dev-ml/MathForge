"""Native text editing with safe syntax previews and mathematical templates."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mathforge.engine.algebra import ALLOWED_SYMBOLS
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import CalculationLimit, InvalidExpression
from mathforge.ui.math_renderer import render_math


class MathInputTools(QWidget):
    """A lightweight companion to QLineEdit; does not run mathematical evaluation."""

    def __init__(self, editor: QLineEdit, *, separate_keypad: bool = False) -> None:
        super().__init__()
        self.editor = editor
        self.workspace = "calculator"
        self.variable = "x"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.preview = QLabel()
        self.preview.setAccessibleName("Mathematical input preview")
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setContentsMargins(8, 4, 8, 4)
        self.preview_scroll = QScrollArea()
        self.preview_scroll.setObjectName("mathView")
        self.preview_scroll.setFixedHeight(58)
        self.preview_scroll.setWidget(self.preview)
        self.preview_scroll.hide()
        layout.addWidget(self.preview_scroll)
        self.message = QLabel()
        self.message.setObjectName("muted")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message)

        self.keypad_toggle = QPushButton("Hide keypad")
        self.keypad_toggle.setObjectName("keypadToggle")
        self.keypad_toggle.clicked.connect(self._toggle_keypad)
        self.keypad_panel = QWidget()
        self.keypad_panel.setObjectName("calculatorKeypad")
        keypad_layout = QVBoxLayout(self.keypad_panel)
        keypad_layout.setContentsMargins(0, 0, 0, 0)
        keypad_layout.setSpacing(8)
        keypad_layout.addWidget(self.keypad_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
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
                ("4", "4"),
                ("5", "5"),
                ("6", "6"),
                ("×", "*"),
                ("cos", "cos"),
                ("1", "1"),
                ("2", "2"),
                ("3", "3"),
                ("−", "-"),
                ("tan", "tan"),
                ("0", "0"),
                (".", "."),
                ("( )", "group"),
                ("+", "+"),
                ("√", "sqrt"),
                ("π", "pi"),
                ("e", "e"),
                ("a/b", "fraction"),
                ("a^b", "^"),
                ("ln", "ln"),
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
            button.clicked.connect(lambda _checked=False, value=template: self.insert(value))
            row, col = divmod(i, 5)
            keys.addWidget(button, row, col)
            keys.setColumnStretch(col, 1)
            self.buttons[template] = button
        keypad_layout.addWidget(self.keypad)
        if not separate_keypad:
            layout.addWidget(self.keypad_panel)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.refresh_preview)
        editor.textChanged.connect(self.schedule_preview)

    def configure(self, workspace: str, variable: str = "x") -> None:
        self.workspace = workspace
        self.variable = variable
        supported = workspace in ("calculator", "algebra", "calculus")
        self.setVisible(supported)
        self.keypad_panel.setVisible(workspace == "calculator")
        self._update_keypad()
        self.schedule_preview()

    def resize_for_window(self, height: int) -> None:
        compact = height < 700
        if compact != self._compact:
            self._compact = compact
            self._keypad_open = not compact
            self._update_keypad()

    def _toggle_keypad(self) -> None:
        self._keypad_open = not self._keypad_open
        self._update_keypad()

    def _update_keypad(self) -> None:
        self.keypad.setVisible(self.workspace == "calculator" and self._keypad_open)
        self.keypad_toggle.setText("Hide keypad" if self._keypad_open else "Show keypad")

    def inspect(self, text: str):
        if self.workspace == "algebra":
            return inspect_math_input(
                text, variables=ALLOWED_SYMBOLS, functions=frozenset(), constants=frozenset()
            )
        if self.workspace == "calculus":
            return inspect_math_input(text, variables=frozenset((self.variable,)))
        return inspect_math_input(text)

    def schedule_preview(self, *_args) -> None:
        self.timer.stop()
        self.preview_scroll.hide()
        self.message.hide()
        if self.workspace in ("calculator", "algebra", "calculus") and self.editor.text().strip():
            self.timer.start()

    def refresh_preview(self) -> None:
        if self.workspace not in ("calculator", "algebra", "calculus"):
            return
        try:
            info = self.inspect(self.editor.text())
        except (InvalidExpression, CalculationLimit) as error:
            self.message.setText(str(error))
            self.message.show()
            return
        pixmap = render_math(info.latex)
        if pixmap is not None:
            self.preview.setPixmap(pixmap)
            self.preview.adjustSize()
            self.preview_scroll.show()
        else:
            self.message.setText("Syntax preview unavailable; calculation is still available.")
            self.message.show()

    def insert(self, template: str) -> None:
        selected = self.editor.selectedText()
        start = self.editor.selectionStart() if selected else self.editor.cursorPosition()
        if template in ("sin", "cos", "tan", "sqrt", "ln"):
            text = f"{template}({selected})"
            cursor = len(template) + 1 + len(selected)
        elif template == "group":
            text = f"({selected})"
            cursor = 1 + len(selected)
        elif template == "fraction":
            text = f"({selected})/()"
            cursor = len(selected) + 4 if selected else 1
        elif template == "^":
            text = f"({selected})^()" if selected else "^()"
            cursor = len(text) - 1
        else:
            text = template
            cursor = len(text)
        self.editor.insert(text)
        self.editor.setCursorPosition(start + cursor)
        self.editor.setFocus()
