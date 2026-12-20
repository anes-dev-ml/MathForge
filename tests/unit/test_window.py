"""Smoke tests for the first desktop window."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mathforge.ui.main_window import MainWindow
from mathforge.ui.theme import COLORS, apply_theme


@pytest.fixture(scope="session")
def app():
    application = QApplication.instance() or QApplication([])
    apply_theme(application)
    yield application


@pytest.fixture
def window(app):
    widget = MainWindow()
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    app.processEvents()


def test_window_starts_with_themed_workspace(window):
    assert window.windowTitle() == "MathForge"
    assert window.statusBar().currentMessage() == "Ready"
    assert window.expression_input.isVisible()
    assert COLORS["accent"] in QApplication.instance().styleSheet()
    assert not window.clear_button.isEnabled()


def test_expression_can_be_edited_and_cleared(window):
    window.expression_input.setText("1/3 + 1/6")
    assert window.clear_button.isEnabled()

    window.clear_button.click()

    assert window.expression_input.text() == ""
    assert not window.clear_button.isEnabled()


def test_window_can_resize_to_supported_minimum(window):
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760
    assert window.height() == 480
    assert window.expression_input.isVisible()
    assert window.clear_button.isVisible()


def test_keyboard_shortcut_focuses_expression(window):
    window.activateWindow()
    window.expression_input.setText("2 + 2")
    window.clear_button.setFocus()
    QApplication.processEvents()
    QTest.keyClick(window.clear_button, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert window.expression_input.hasFocus()


def test_calculate_copy_and_invalidate(window):
    assert not window.calculate_button.isEnabled()
    assert not window.copy_button.isEnabled()
    window.expression_input.setText("1/3 + 1/6")
    window.calculate_button.click()
    assert window.result_output.toPlainText() == "1/2"
    assert window.result_title.text() == "Exact result"
    assert window.copy_button.isEnabled()
    window.copy_button.click()
    assert QApplication.clipboard().text() == "1/2"

    window.expression_input.setText("3/4")
    assert window.result_output.toPlainText() == ""
    assert not window.copy_button.isEnabled()


def test_enter_calculates_then_recovers_from_error(window):
    window.expression_input.setText("1/0")
    QTest.keyClick(window.expression_input, Qt.Key.Key_Return)
    assert "zero" in window.result_output.toPlainText()
    assert not window.copy_button.isEnabled()

    window.expression_input.setText("0.1 + 0.2")
    QTest.keyClick(window.expression_input, Qt.Key.Key_Return)
    assert window.result_output.toPlainText() == "3/10"
    window.clear_button.click()
    assert window.result_output.toPlainText() == ""
    assert not window.calculate_button.isEnabled()
