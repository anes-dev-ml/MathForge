"""Lazy, keyboard-accessible step presentation with a plain-text fallback."""

import re
from math import ceil

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mathforge.engine.steps.models import Derivation
from mathforge.ui.flow_layout import FlowLayout
from mathforge.ui.math_renderer import render_math


def _wrap_long_tokens(text: str) -> str:
    """Allow Qt to wrap long mathematical tokens without changing copied steps."""
    return re.sub(r"\S{24}(?=\S)", lambda match: match[0] + "\u200b", text)


class StepViewer(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self._derivation = None
        self._rendered_index = -1
        self._has_formula = False
        layout = QVBoxLayout(self)
        controls = FlowLayout()
        title = QLabel("Solution steps")
        title.setObjectName("fieldLabel")
        controls.addWidget(title)
        self.level = QComboBox()
        self.level.addItems(["Detailed", "Concise"])
        self.level.setAccessibleName("Explanation detail")
        self.level.currentIndexChanged.connect(self._refresh)
        controls.addWidget(self.level)
        self.copy = QPushButton("Copy steps")
        self.copy.clicked.connect(self._copy_steps)
        controls.addWidget(self.copy)
        self.text_toggle = QPushButton("Show text")
        self.text_toggle.setCheckable(True)
        self.text_toggle.setToolTip("Show selectable plain text for the current formula")
        self.text_toggle.toggled.connect(self._update_text_visibility)
        controls.addWidget(self.text_toggle)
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
        nav = FlowLayout()
        self.previous = QPushButton("Previous")
        self.previous.clicked.connect(
            lambda: self.selector.setCurrentIndex(self.selector.currentIndex() - 1)
        )
        self.selector = QComboBox()
        self.selector.setAccessibleName("Select solution step")
        self.selector.setMinimumContentsLength(10)
        self.selector.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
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
        self.formula_scroll = QScrollArea()
        self.formula_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.formula_scroll.setWidgetResizable(True)
        self.formula_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.formula_scroll.setMinimumWidth(0)
        self.formula_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.formula_scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.formula_scroll.setWidget(self.formula)
        body.addWidget(self.formula_scroll)
        self.text = QPlainTextEdit()
        self.text.setObjectName("stepText")
        self.text.setReadOnly(True)
        self.text.setAccessibleName("Step expression in text")
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(12)
        self.text.setFont(font)
        body.addWidget(self.text)
        layout.addWidget(self.content)
        self.hide()

    def reset(self):
        self._derivation = None
        self._rendered_index = -1
        self._has_formula = False
        self.selector.clear()
        self.formula.clear()
        self.text.clear()
        self.text_toggle.setChecked(False)
        self.explanation.clear()
        self.hide()

    def show_derivation(self, derivation: Derivation):
        self.reset()
        self._derivation = derivation
        self.note.setText(_wrap_long_tokens(derivation.note))
        has_steps = bool(derivation.steps)
        self.content.setVisible(has_steps)
        self.level.setEnabled(has_steps)
        self.copy.setEnabled(has_steps)
        self.text_toggle.setVisible(False)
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
        self.explanation.setText(_wrap_long_tokens(step.explanation))
        self.explanation.setVisible(self.level.currentIndex() == 0)
        if index != self._rendered_index:
            pixmap = render_math(step.formula)
            self.formula.clear()
            if pixmap is not None and (
                pixmap.deviceIndependentSize().width() > 520
                or pixmap.deviceIndependentSize().height() > 180
            ):
                pixmap = None  # Keep long mathematics selectable instead of stretching the page.
            self.formula_scroll.setVisible(pixmap is not None)
            if pixmap is not None:
                self.formula.setPixmap(pixmap)
                self.formula.setMinimumSize(
                    ceil(pixmap.deviceIndependentSize().width()),
                    ceil(pixmap.deviceIndependentSize().height()),
                )
                self.formula_scroll.setFixedHeight(
                    ceil(pixmap.deviceIndependentSize().height())
                    + self.formula_scroll.horizontalScrollBar().sizeHint().height()
                    + 4
                )
            self.text.setPlainText(step.text)
            lines = max(1, len(step.text.splitlines()))
            height = self.text.fontMetrics().lineSpacing() * lines + 32
            self.text.setFixedHeight(min(280, max(64, height)))
            self._has_formula = pixmap is not None
            self.text_toggle.setVisible(pixmap is not None)
            self._update_text_visibility()
            self._rendered_index = index

    def _update_text_visibility(self, *_):
        self.text.setVisible(not self._has_formula or self.text_toggle.isChecked())
        self.text_toggle.setText("Hide text" if self.text_toggle.isChecked() else "Show text")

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
