"""Lazy, keyboard-accessible step presentation with a plain-text fallback."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mathforge.engine.steps.models import Derivation
from mathforge.ui.math_renderer import render_math


class StepViewer(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self._derivation = None
        self._rendered_index = -1
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        title = QLabel("Solution steps")
        title.setObjectName("fieldLabel")
        controls.addWidget(title)
        controls.addStretch()
        self.level = QComboBox()
        self.level.addItems(["Detailed", "Concise"])
        self.level.setAccessibleName("Explanation detail")
        self.level.currentIndexChanged.connect(self._refresh)
        controls.addWidget(self.level)
        self.copy = QPushButton("Copy steps")
        self.copy.clicked.connect(self._copy_steps)
        controls.addWidget(self.copy)
        self.close_button = QPushButton("Hide")
        self.close_button.clicked.connect(self.hide)
        controls.addWidget(self.close_button)
        layout.addLayout(controls)
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        layout.addWidget(self.note)
        self.content = QWidget()
        body = QVBoxLayout(self.content)
        body.setContentsMargins(0, 0, 0, 0)
        nav = QHBoxLayout()
        self.previous = QPushButton("Previous")
        self.previous.clicked.connect(
            lambda: self.selector.setCurrentIndex(self.selector.currentIndex() - 1)
        )
        self.selector = QComboBox()
        self.selector.setAccessibleName("Select solution step")
        self.selector.currentIndexChanged.connect(self._refresh)
        self.next = QPushButton("Next")
        self.next.clicked.connect(
            lambda: self.selector.setCurrentIndex(self.selector.currentIndex() + 1)
        )
        nav.addWidget(self.previous)
        nav.addWidget(self.selector, 1)
        nav.addWidget(self.next)
        body.addLayout(nav)
        self.explanation = QLabel()
        self.explanation.setTextFormat(Qt.TextFormat.PlainText)
        self.explanation.setWordWrap(True)
        body.addWidget(self.explanation)
        self.formula = QLabel()
        self.formula.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.formula.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        body.addWidget(self.formula)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setAccessibleName("Step expression in text")
        self.text.setFixedHeight(76)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        body.addWidget(self.text)
        layout.addWidget(self.content)
        self.hide()

    def reset(self):
        self._derivation = None
        self._rendered_index = -1
        self.selector.clear()
        self.formula.clear()
        self.text.clear()
        self.explanation.clear()
        self.hide()

    def show_derivation(self, derivation: Derivation):
        self.reset()
        self._derivation = derivation
        self.note.setText(derivation.note)
        has_steps = bool(derivation.steps)
        self.content.setVisible(has_steps)
        self.level.setEnabled(has_steps)
        self.copy.setEnabled(has_steps)
        for i, step in enumerate(derivation.steps, 1):
            self.selector.addItem(f"{i}. " + "  " * step.depth + step.title)
        self._refresh()
        self.show()

    def _refresh(self, *_):
        index = self.selector.currentIndex()
        if self._derivation is None or not 0 <= index < len(self._derivation.steps):
            return
        step = self._derivation.steps[index]
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self._derivation.steps))
        self.explanation.setText(step.explanation)
        self.explanation.setVisible(self.level.currentIndex() == 0)
        if index != self._rendered_index:
            pixmap = render_math(step.formula)
            self.formula.clear()
            if pixmap is not None and pixmap.deviceIndependentSize().width() > 520:
                pixmap = None  # Keep long mathematics selectable instead of stretching the page.
            self.formula.setVisible(pixmap is not None)
            if pixmap is not None:
                self.formula.setPixmap(pixmap)
            self.text.setPlainText(step.text)
            self.text.setFixedHeight(min(240, max(76, 24 * len(step.text.splitlines()) + 12)))
            self._rendered_index = index

    def _copy_steps(self):
        if self._derivation:
            QApplication.clipboard().setText(
                "\n\n".join(
                    f"{i}. {step.title}\n{step.explanation}\n{step.text}"
                    for i, step in enumerate(self._derivation.steps, 1)
                )
                + "\n\n"
                + self._derivation.note
            )
