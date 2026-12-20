"""The first MathForge workspace; computation will be connected separately."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    """Own the main layout and the calculator expression draft."""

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
        layout.setContentsMargins(36, 32, 36, 32)
        layout.setSpacing(20)

        title = QLabel("Calculator")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 24, 24, 24)
        card_layout.setSpacing(14)

        label = QLabel("&Expression")
        label.setObjectName("fieldLabel")
        self.expression_input = QLineEdit()
        self.expression_input.setObjectName("expressionInput")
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
        self.expression_input.textChanged.connect(self._update_draft_state)
        input_row.addWidget(self.clear_button)
        card_layout.addLayout(input_row)
        layout.addWidget(card)

        result_card = QFrame()
        result_card.setObjectName("card")
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(24, 24, 24, 24)
        result_layout.setSpacing(12)
        result_title = QLabel("Result")
        result_title.setObjectName("fieldLabel")
        result_layout.addWidget(result_title)
        empty_result = QLabel("Calculation is not available yet.")
        empty_result.setObjectName("muted")
        empty_result.setWordWrap(True)
        empty_result.setAlignment(Qt.AlignmentFlag.AlignLeft)
        result_layout.addWidget(empty_result)
        layout.addWidget(result_card)

        layout.addStretch()
        return workspace

    def _update_draft_state(self, text: str) -> None:
        self.clear_button.setEnabled(bool(text))

    def _clear_expression(self) -> None:
        self.expression_input.clear()
        self.expression_input.setFocus()
