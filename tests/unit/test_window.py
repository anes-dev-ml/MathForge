"""Smoke tests for the first desktop window."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mathforge.ui.main_window import MainWindow
from mathforge.ui.theme import COLORS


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
    assert window.result_stack.currentWidget() is window.math_view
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


def _wait_until(predicate, timeout_ms=10000):
    for _ in range(timeout_ms // 20):
        QApplication.processEvents()
        if predicate():
            return
        QTest.qWait(20)
    pytest.fail("Timed out waiting for calculation worker")


def test_algebra_workflow_and_latex(window):
    window.algebra_nav.click()
    assert window.page_title.text() == "Algebra"
    window.operation_choice.setCurrentText("Factor")
    window.expression_input.setText("x^2-1")
    window.calculate_button.click()
    assert not window.calculate_button.isEnabled()
    _wait_until(lambda: window.calculate_button.isEnabled())
    assert window.result_title.text() == "Exact result"
    assert window.copy_button.isEnabled()
    window.copy_button.click()
    assert QApplication.clipboard().text() == "(x - 1)*(x + 1)"
    window.latex_button.click()
    assert "x - 1" in QApplication.clipboard().text()
    window.operation_choice.setCurrentText("Expand")
    assert not window.copy_button.isEnabled()
    window.calculator_nav.click()
    assert not window.operation_choice.isVisible()


def test_worker_cancel_and_recover(window):
    window.algebra_nav.click()
    window.expression_input.setText("(x+y+1)^10")
    window.calculate_button.click()
    window.cancel_button.click()
    _wait_until(lambda: window.calculate_button.isEnabled())
    assert window.result_title.text() == "Calculation stopped"
    assert "cancelled" in window.result_output.toPlainText().lower()
    window.expression_input.setText("x+x")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    window.copy_button.click()
    assert QApplication.clipboard().text() == "2*x"


def test_worker_deadline_and_recovery(app):
    from mathforge.application.calculator import CalculationOperation, CalculationRequest
    from mathforge.ui.calculation_worker import CalculationWorker

    worker = CalculationWorker(timeout_ms=1)
    results = []
    worker.finished.connect(results.append)
    worker.start(CalculationRequest("x+x", CalculationOperation.SIMPLIFY))
    _wait_until(lambda: len(results) == 1)
    assert results[0].status.value == "timeout"
    assert not worker.busy
    worker.shutdown()


def test_math_renderer_and_typeset_result(app, window):
    from mathforge.ui.math_renderer import render_math

    picture = render_math(r"\frac{1}{2}x^{2}")
    assert picture is not None and not picture.isNull()
    assert render_math(r"\unsupportedcommand") is None
    assert render_math("x" * 257) is None

    window.algebra_nav.click()
    window.operation_choice.setCurrentText("Expand")
    window.expression_input.setText("(x+2)^2")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_stack.currentWidget() is window.math_view
    assert not window.formula_label.pixmap().isNull()
    window.expression_input.setText("x")
    assert window.result_stack.currentWidget() is window.result_output


def test_calculus_derivative_order_and_bound_invalidation(window):
    window.calculus_nav.click()
    assert window.page_title.text() == "Calculus"
    assert window.calculus_fields.order.isVisible()
    assert not window.calculus_fields.lower.isVisible()
    window.calculus_fields.variable.setCurrentText("t")
    window.calculus_fields.order.setValue(2)
    window.expression_input.setText("t^3")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    window.copy_button.click()
    assert QApplication.clipboard().text() == "6*t"
    assert window.result_note.isVisible()

    window.operation_choice.setCurrentText("Definite integral")
    assert not window.calculus_fields.order.isVisible()
    assert window.calculus_fields.lower.isVisible()
    assert window.calculus_fields.upper.isVisible()
    assert not window.copy_button.isEnabled()
    window.calculus_fields.variable.setCurrentText("x")
    window.expression_input.setText("x^2")
    window.calculus_fields.lower.setText("0")
    window.calculus_fields.upper.setText("1")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    window.copy_button.click()
    assert QApplication.clipboard().text() == "1/3"
    window.calculus_fields.upper.setText("2")
    assert not window.copy_button.isEnabled()
    assert not window.result_note.isVisible()


def test_calculus_limit_direction_and_status(window):
    window.calculus_nav.click()
    window.operation_choice.setCurrentText("Limit")
    assert window.calculus_fields.point.isVisible()
    assert window.calculus_fields.direction.isVisible()
    assert not window.calculus_fields.lower.isVisible()
    window.expression_input.setText("1/x")
    window.calculus_fields.point.setText("0")
    window.calculus_fields.direction.setCurrentText("Right")
    window.calculate_button.click()
    _wait_until(lambda: window.calculate_button.isEnabled())
    assert window.result_title.text() == "Unbounded result"
    window.copy_button.click()
    assert QApplication.clipboard().text() == "oo"
    window.calculus_fields.direction.setCurrentText("Both sides")
    window.calculate_button.click()
    _wait_until(lambda: window.calculate_button.isEnabled())
    assert window.result_title.text() == "Calculation error"
    assert not window.copy_button.isEnabled()


def test_equations_workspace_and_domain(window):
    window.equations_nav.click()
    window.expression_input.setText("x^2+1=0")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "EmptySet"
    window.equation_fields.domain.setCurrentText("Complex numbers")
    assert not window.copy_button.isEnabled()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "{-I, I}"
    window.operation_choice.setCurrentText("Solve linear system")
    assert not window.expression_input.isVisible()
    assert not window.calculate_button.isEnabled()
    window.equation_fields.variables.setText("x,y")
    window.equation_fields.equations.setPlainText("x+y=5\n2*x-y=1")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "{(2, 3)}"


def test_matrix_workspace_edit_resize_calculate(window):
    window.matrices_nav.click()
    assert not window.expression_input.isVisible()
    assert window.matrix_fields.b.isVisible()
    editor = window.matrix_fields.a
    for row, values in enumerate((("1", "2"), ("3", "4"))):
        for col, value in enumerate(values):
            editor.table.item(row, col).setText(value)
    editor.columns.setValue(3)
    assert editor.table.item(0, 0).text() == "1"
    assert editor.table.item(0, 2).text() == "0"
    editor.columns.setValue(2)
    window.operation_choice.setCurrentText("Determinant")
    assert not window.matrix_fields.b.isVisible()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "-2"
    editor.table.item(0, 0).setText("2")
    assert not window.copy_button.isEnabled()
    window.operation_choice.setCurrentText("Inverse")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert "Matrix" in window._result.text
    window.calculator_nav.click()
    assert window.expression_input.isVisible()
    assert not window.matrix_fields.isVisible()
