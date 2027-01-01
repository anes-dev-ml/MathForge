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
    window.equation_fields.equations.setPlainText("x+y=5\n2x-y=1")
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


def test_graph_plot_resample_and_edit(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    assert window.pages.currentWidget() is window.graph_scroll
    graph.inputs[0].setText("1/x")
    graph.add_row("sin(x)")
    graph.plot_button.click()
    assert not window.calculator_nav.isEnabled()
    _wait_until(lambda: graph._result is not None)
    assert graph._result.status.value == "approximate"
    assert len(graph._result.graph_series[0].segments) == 2
    assert len(graph._result.graph_series) == 2
    assert window.calculator_nav.isEnabled()
    graph.canvas.set_view((-2, 2), (-10, 10))
    assert graph.resample_button.isEnabled()
    assert "Updating graph" in graph.message.text()
    graph.resample_button.click()
    _wait_until(lambda: graph._result is not None)
    assert graph.lower.value() == -2
    assert graph.upper.value() == 2
    assert graph.resample_button.isEnabled()
    graph.colors[0].setCurrentText("Sky")
    assert graph._result is not None
    assert any(line.get_color() == "#75C9F0" for line in graph.axes.lines)
    graph.inputs[0].setText("x")
    assert graph._result is None
    assert graph.resample_button.isEnabled()
    window.calculator_nav.click()
    assert window.pages.currentWidget() is window.workspace_scroll
    assert window.expression_input.isVisible()


def test_graph_cancel_and_recover(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.plot_button.click()
    graph.cancel_button.click()
    _wait_until(lambda: not graph._busy)
    assert "cancelled" in graph.message.text().lower()
    assert graph._result is None
    graph.plot_button.click()
    _wait_until(lambda: graph._result is not None)
    assert graph.toolbar.isEnabled()


def test_graph_invalid_input_recovers(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.inputs[0].setText("y")
    graph.plot_button.click()
    _wait_until(lambda: not graph._busy)
    assert "Unknown name" in graph.message.text()
    assert graph._result is None
    graph.inputs[0].setText("x")
    graph.plot_button.click()
    _wait_until(lambda: graph._result is not None)


def test_library_history_search_favorite_and_restore(window):
    window.expression_input.setText("1/3+1/6")
    window.calculate_button.click()
    window.expression_input.setText("4/5")
    window.calculate_button.click()
    window.library_nav.click()
    library = window.library_workspace
    assert library.table.rowCount() == 2
    library.search.setText("1/3")
    assert library.table.rowCount() == 1
    library.table.selectRow(0)
    assert "1/2" in library.detail.toPlainText()
    library.copy_button.click()
    assert QApplication.clipboard().text() == "1/2"
    library.favorite_button.click()
    library.search.clear()
    library.mode.setCurrentText("Favorites")
    assert library.table.rowCount() == 1
    library.table.selectRow(0)
    library.restore_button.click()
    assert window.expression_input.text() == "1/3+1/6"
    assert not window.copy_button.isEnabled()


def test_calculus_preset_round_trip(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText", lambda *_args: ("Integral practice", True))
    window.calculus_nav.click()
    window.operation_choice.setCurrentText("Definite integral")
    window.calculus_fields.variable.setCurrentText("t")
    window.calculus_fields.lower.setText("1")
    window.calculus_fields.upper.setText("3")
    window.expression_input.setText("t^2")
    window.save_preset_button.click()
    window.calculator_nav.click()
    window.library_nav.click()
    library = window.library_workspace
    library.mode.setCurrentText("Saved presets")
    assert library.table.rowCount() == 1
    library.table.selectRow(0)
    library.restore_button.click()
    assert window.operation_choice.currentText() == "Definite integral"
    assert window.expression_input.text() == "t^2"
    assert window.calculus_fields.variable.currentText() == "t"
    assert window.calculus_fields.lower.text() == "1"
    assert window.calculus_fields.upper.text() == "3"
    assert not window.copy_button.isEnabled()


def test_matrix_preset_restore(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText", lambda *_args: ("Matrix multiplication", True))
    window.matrices_nav.click()
    window.operation_choice.setCurrentText("A × B")
    a, b = window.matrix_fields.a, window.matrix_fields.b
    a.rows.setValue(1)
    a.table.item(0, 0).setText("1/3")
    a.table.item(0, 1).setText("2")
    b.columns.setValue(1)
    b.table.item(0, 0).setText("3")
    b.table.item(1, 0).setText("4")
    window.save_preset_button.click()
    a.rows.setValue(2)
    b.columns.setValue(2)
    window.library_nav.click()
    library = window.library_workspace
    library.mode.setCurrentText("Saved presets")
    library.table.selectRow(0)
    library.restore_button.click()
    assert a.values() == (("1/3", "2"),)
    assert b.values() == (("3",), ("4",))
    assert window.operation_choice.currentText() == "A × B"
    assert not window.copy_button.isEnabled()


def test_graph_preset_restores_functions_view_and_colors(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText", lambda *_args: ("Reciprocal", True))
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.inputs[0].setText("")
    graph.add_row()
    graph.add_row("1/x")
    graph.colors[2].setCurrentText("Sky")
    graph.lower.setValue(-3)
    graph.upper.setValue(4)
    graph.save_button.click()
    graph.inputs[2].clear()
    window.library_nav.click()
    library = window.library_workspace
    library.mode.setCurrentText("Saved presets")
    library.table.selectRow(0)
    library.restore_button.click()
    assert graph.inputs[0].text() == "1/x"
    assert graph.colors[0].currentText() == "Sky"
    assert graph.lower.value() == -3 and graph.upper.value() == 4
    assert graph._result is None


def test_preferences_disable_automatic_history(window):
    window.library_nav.click()
    library = window.library_workspace
    library.tabs.setCurrentIndex(1)
    library.history_enabled.setChecked(False)
    library.startup.setCurrentText("Calculus")
    library.save_preferences_button.click()
    window.calculator_nav.click()
    window.expression_input.setText("2+3")
    window.calculate_button.click()
    assert window.copy_button.isEnabled()
    assert not window._store.entries("history")
    assert window._store.load_preferences().startup_workspace == "calculus"


def test_history_storage_failure_does_not_erase_result(window, monkeypatch):
    from mathforge.storage.local_store import StorageError

    def fail(*_args):
        raise StorageError("Test database unavailable.")

    monkeypatch.setattr(window._store, "record", fail)
    window.expression_input.setText("2+3")
    window.calculate_button.click()
    assert window.copy_button.isEnabled()
    assert window.result_output.toPlainText() == "5"
    assert window.storage_indicator.isVisible()


def test_window_reopen_uses_saved_preferences_and_history(app, tmp_path):
    from mathforge.storage.local_store import LocalStore, Preferences

    path = tmp_path / "history.sqlite3"
    store = LocalStore(path)
    store.save_preferences(Preferences(startup_workspace="algebra", width=900, height=600))
    first = MainWindow(store)
    first.show()
    QApplication.processEvents()
    assert first.algebra_nav.isChecked()
    assert (first.width(), first.height()) == (900, 600)
    first.calculator_nav.click()
    first.expression_input.setText("1/7")
    first.calculate_button.click()
    first.resize(950, 650)
    first.close()
    reopened = MainWindow(LocalStore(path))
    reopened.show()
    QApplication.processEvents()
    assert reopened.algebra_nav.isChecked()
    assert (reopened.width(), reopened.height()) == (950, 650)
    reopened.library_nav.click()
    assert reopened.library_workspace.table.rowCount() == 1
    reopened.close()


def test_library_clear_requires_confirmation_and_keeps_favorite(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    window.expression_input.setText("1+1")
    window.calculate_button.click()
    window.expression_input.setText("2+2")
    window.calculate_button.click()
    window.library_nav.click()
    library = window.library_workspace
    library.table.selectRow(0)
    library.favorite_button.click()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    library.clear_button.click()
    assert library.table.rowCount() == 2
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    library.clear_button.click()
    assert library.table.rowCount() == 1
    assert window._store.entries("history")[0].favorite


def test_session_only_warning_does_not_block_math(app):
    from mathforge.storage.local_store import LocalStore

    widget = MainWindow(LocalStore(":memory:"), "Local database unavailable.")
    widget.show()
    QApplication.processEvents()
    assert widget.storage_indicator.isVisible()
    widget.expression_input.setText("2+3")
    widget.calculate_button.click()
    assert widget.copy_button.isEnabled()
    widget.library_nav.click()
    assert widget.library_workspace.warning.isVisible()
    assert widget.library_workspace.table.rowCount() == 1
    widget.close()


def test_lhopital_mode_and_advanced_workspace(window):
    window.calculus_nav.click()
    window.operation_choice.setCurrentText("Limit (L’Hôpital)")
    window.expression_input.setText("(sin(x)-x)/x^3")
    window.calculus_fields.point.setText("0")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "-1/6"
    assert "3, 3" in window._result.note
    window.advanced_nav.click()
    window.operation_choice.setCurrentText("Numerical root (bisection)")
    window.expression_input.setText("cos(x)-x")
    window.advanced_fields.lower.setText("0")
    window.advanced_fields.upper.setText("1")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_title.text() == "Approximate result"
    window.library_nav.click()
    assert window.library_workspace.table.rowCount() == 2


def test_advanced_preset_restores_parameters(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText", lambda *_args: ("Taylor practice", True))
    window.advanced_nav.click()
    window.operation_choice.setCurrentText("Taylor / Maclaurin polynomial")
    window.advanced_fields.variable.setCurrentText("t")
    window.advanced_fields.order.setValue(4)
    window.advanced_fields.point.setText("1")
    window.expression_input.setText("exp(t)")
    window.save_preset_button.click()
    window.library_nav.click()
    library = window.library_workspace
    library.mode.setCurrentText("Saved presets")
    library.table.selectRow(0)
    library.restore_button.click()
    assert window.advanced_nav.isChecked()
    assert window.expression_input.text() == "exp(t)"
    assert window.advanced_fields.variable.currentText() == "t"
    assert window.advanced_fields.point.text() == "1"
    assert window.advanced_fields.order.value() == 4
    assert not window.copy_button.isEnabled()


def test_tabs_preserve_drafts_operations_and_results_without_recording_again(window):
    tabs = window.navigation.tabs
    assert tabs.count() == 1
    window.expression_input.setText("1/3 + 1/6")
    window.calculate_button.click()
    assert window._result.text == "1/2"
    window.calculus_nav.click()
    assert window.expression_input.text() == ""
    window.operation_choice.setCurrentText("Definite integral")
    window.expression_input.setText("x^2")
    window.calculus_fields.upper.setText("3")
    window.algebra_nav.click()
    window.expression_input.setText("x+1")
    assert tabs.count() == 3
    tabs.setCurrentIndex(0)
    assert window.expression_input.text() == "1/3 + 1/6"
    assert window.copy_button.isEnabled()
    assert window.decimal_label.text() == "Decimal: 0.5"
    assert window._result.text == "1/2"
    assert len(window._store.entries("history")) == 1
    tabs.setCurrentIndex(1)
    assert window.operation_choice.currentText() == "Definite integral"
    assert window.calculus_fields.upper.text() == "3"
    assert window.expression_input.text() == "x^2"
    assert not window.copy_button.isEnabled()
    assert not window.decimal_label.isVisible()
    window.algebra_nav.click()
    assert tabs.count() == 3
    assert window.expression_input.text() == "x+1"


def test_keyboard_tab_cycle_and_compact_navigation(window):
    window.algebra_nav.click()
    window.activateWindow()
    QApplication.processEvents()
    QTest.keyClick(window.expression_input, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert window.calculator_nav.isChecked()
    window.navigation.toggle.click()
    assert window.navigation.sidebar.width() == 76
    window.navigation.toggle.click()
    assert window.navigation.sidebar.width() == 208
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.navigation.sidebar.width() == 76
    assert not window.navigation.toggle.isVisible()
    assert window.expression_input.isVisible()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
    window.resize(1280, 800)
    QApplication.processEvents()
    assert window.navigation.sidebar.width() == 208


def test_tab_switch_locked_during_worker_and_restored_afterwards(window):
    window.calculator_nav.click()
    window.algebra_nav.click()
    window.expression_input.setText("x+1")
    window.calculate_button.click()
    assert not window.navigation.tabs.isEnabled()
    window.navigation.cycle(1)
    assert window.algebra_nav.isChecked()
    _wait_until(lambda: window.navigation.tabs.isEnabled())
    assert window._result.text == "x + 1"


def test_decimal_preview_and_reuse_exact_value(window):
    window.expression_input.setText("1/3")
    window.calculate_button.click()
    assert window.decimal_label.text() == "Approximate decimal: 0.333333333333"
    assert window.reuse_button.isEnabled()
    assert window._result.text == "1/3"
    window.expression_input.setText("1/3 + 1/6")
    window.calculate_button.click()
    window.reuse_button.click()
    assert window.expression_input.text() == "1/2"
    assert not window.decimal_label.isVisible()
    assert not window.copy_button.isEnabled()
    window.expression_input.setText("2^128*2^128")
    window.calculate_button.click()
    assert window.copy_button.isEnabled()
    assert not window.reuse_button.isEnabled()


def test_all_workspace_tabs_fit_compact_shell_without_duplicate_tabs(window):
    for button in window.navigation.buttons.values():
        button.click()
    window.calculator_nav.click()
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760
    assert window.navigation.tabs.count() == 9
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
    assert window.expression_input.isVisible()


def test_scientific_keypad_preview_worker_and_reuse(window):
    tools = window.math_input_tools
    tools.buttons["sqrt"].click()
    assert window.expression_input.text() == "sqrt()"
    assert window.expression_input.cursorPosition() == 5
    QTest.keyClicks(window.expression_input, "2")
    _wait_until(lambda: tools.preview_scroll.isVisible())
    assert window._result is None
    window.calculate_button.click()
    assert not tools.isEnabled()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "sqrt(2)"
    assert "Approximate decimal" in window.result_note.text()
    assert window._store.entries("history")[0].request.operation.value == "scientific"
    window.reuse_button.click()
    assert window.expression_input.text() == "sqrt(2)"
    window.expression_input.setText("2sin(π/6)")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "1"


def test_editor_normalizes_implicit_algebra_and_calculus_without_changing_legacy_engine(window):
    window.algebra_nav.click()
    window.expression_input.setText("2x+3x")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "5*x"
    assert window._store.entries("history")[0].request.expression == "2*x+3*x"
    window.calculus_nav.click()
    window.expression_input.setText("3x^2")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "6*x"


def test_template_selection_undo_and_compact_keypad(window):
    window.expression_input.setText("1+2")
    window.expression_input.selectAll()
    window.math_input_tools.buttons["sin"].click()
    assert window.expression_input.text() == "sin(1+2)"
    window.expression_input.undo()
    assert window.expression_input.text() == "1+2"
    window.resize(760, 480)
    QApplication.processEvents()
    assert not window.math_input_tools.keypad.isVisible()
    window.math_input_tools.keypad_toggle.click()
    assert window.math_input_tools.keypad.isVisible()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def test_graph_resolution_warning_visible_and_no_false_curve(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.inputs[0].setText("sin(100000*pi*x)")
    graph.lower.setValue(-1)
    graph.upper.setValue(1)
    graph.plot_button.click()
    _wait_until(lambda: graph._result is not None)
    assert graph._result.graph_series[0].underresolved
    assert not graph._result.graph_series[0].segments
    assert "Underresolved intervals omitted" in graph.message.text()
    assert COLORS["warning"] in graph.message.styleSheet()
    graph.inputs[0].setText("sin(x)")
    assert not graph.message.styleSheet()


def test_graph_dynamic_rows_live_and_parameters(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("a*x+b")
    graph.parameters["a"].setValue(20)
    for expression in ("x^2", "sin(x)", "1/x", "x+2", "y", "cos(x)"):
        graph.add_row(expression)
    for _ in range(3):
        graph.add_row("x")
    assert not graph.add_button.isEnabled()
    assert graph.add_row("x") is None
    request, _ = graph.capture()
    assert len(request.graph_functions) == 10
    assert "a" not in request.graph_functions[0]
    graph.rows[-1].visible_curve.setChecked(False)
    graph.remove_row(graph.rows[-2].key)
    assert graph.add_button.isEnabled()
    before = len(window._store.entries("history"))
    graph.live.setChecked(True)
    graph.inputs[0].setText("x+3")
    graph.inputs[0].setText("x+4")
    _wait_until(lambda: graph._result is not None)
    assert graph._result.graph_series[0].expression == "x+4"
    assert len(graph._result.graph_series) == 8
    assert graph.rows[5].note.text()
    assert not graph.canvas._artists[graph.rows[5].key]
    assert len(window._store.entries("history")) == before
    stable = graph.canvas._artists[graph.rows[0].key][0]
    graph.canvas.set_view((-2, 2), (-3, 3))
    _wait_until(lambda: graph._result is not None)
    assert graph.canvas._artists[graph.rows[0].key][0] is stable
    graph.plot()
    _wait_until(lambda: not graph._busy)
    assert len(window._store.entries("history")) == before + 1


def test_graph_canvas_pins_curve_and_direct_gestures(window):
    from types import SimpleNamespace

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    canvas = graph.canvas
    canvas.set_curve(100, (((-2, -2), (-1, -1)), ((1, 1), (2, 2))), "#A5A6FF")
    canvas.draw()
    px, py = canvas.axes.transData.transform((1.5, 1.5))
    key, x, y = canvas.pin_nearest(px + 2, py)
    assert key == 100 and x == pytest.approx(y)
    assert canvas.annotation.get_visible()
    px, py = canvas.axes.transData.transform((0, 0))
    assert canvas.pin_nearest(px, py) is None
    assert not canvas.annotation.get_visible()
    canvas._scroll(SimpleNamespace(inaxes=canvas.axes, step=1, xdata=2, ydata=0))
    assert canvas.axes.get_xlim() == pytest.approx((-7.6, 8.4))
    canvas._press(SimpleNamespace(button=1, inaxes=canvas.axes, x=100, y=100))
    canvas._move(SimpleNamespace(x=140, y=120))
    canvas._release(SimpleNamespace(inaxes=canvas.axes, x=140, y=120))
    assert canvas.axes.get_xlim()[0] < -7.6
    canvas.reset()
    assert canvas.axes.get_xlim() == (-10, 10)
    canvas.square_units()
    assert (canvas.axes.get_ylim()[1] - canvas.axes.get_ylim()[0]) / 20 == pytest.approx(
        canvas.axes.bbox.height / canvas.axes.bbox.width
    )


def test_graph_analysis_landmarks_and_trace(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x^2-2")
    graph.add_row("x")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    count = len(window._store.entries("history"))
    assert graph.analyze_button.isEnabled()
    graph.analyze_button.click()
    _wait_until(lambda: not graph._busy)
    assert graph.landmark_list.count() == 7
    assert graph._result is not None
    assert len(window._store.entries("history")) == count
    graph.landmark_list.setCurrentIndex(1)
    assert "sqrt(2)" in graph.canvas.annotation.get_text()
    assert "≈" not in graph.canvas.annotation.get_text()
    point, _ = graph.canvas._landmarks[0]
    graph.canvas.draw()
    graph.canvas.pin_nearest(*graph.axes.transData.transform((point.x, point.y)))
    assert "sqrt(2)" in graph.canvas.annotation.get_text()
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760
    graph.inputs[0].setText("1/x")
    assert not graph.canvas._landmarks
    assert graph.landmark_list.isHidden()
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    key = graph.rows[0].key
    assert graph.canvas.trace_at(key, 2)[1] == pytest.approx(0.5, abs=0.02)
    assert graph.canvas.trace_at(key, 0) is None


def test_graph_relations_integrated_with_dynamic_rows(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x^2+y^2<=25")
    graph.add_row("y>2x+1")
    graph.add_row("y=sin(x)")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    circle, line, wave = graph._result.graph_series
    assert circle.regions and line.regions and wave.relation == "function"
    key = graph.rows[1].key
    assert graph.canvas._artists[key][0].get_linestyle() == "--"
    patch = graph.canvas._region_artists[key][0]
    graph.colors[1].setCurrentText("Sky")
    assert patch.get_facecolor()[2] > patch.get_facecolor()[0]
    graph.canvas.set_view((-10, 10), (-3, 7))
    assert graph._result is None
    assert key not in graph.canvas._region_artists
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    assert graph._request.graph_y_lower == -3
    assert graph._request.graph_y_upper == 7
    graph.rows[1].visible_curve.setChecked(False)
    assert key not in graph.canvas._region_artists
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760


def test_visual_calculus_overlays_keep_graph_and_history(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x^2")
    graph.add_row("x^2+y^2=9")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    before = len(window._store.entries("history"))
    original = graph.canvas._artists[graph.rows[0].key][0]
    graph.calculus_toggle.click()
    panel = graph.calculus_panel
    assert panel.source.count() == 1
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert "2*x" in panel.output.text()
    assert graph.canvas._artists[graph.rows[0].key][0] is original
    assert graph._calculus_keys == [-1]
    panel.mode.setCurrentText("Tangent")
    assert not graph._calculus_keys
    graph.canvas.point_pinned.emit(graph.rows[0].key, 2.0, 4.0)
    assert panel.point.text() == "2"
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert "slope = 4" in panel.output.text()
    assert graph.canvas._artists[-1][0].get_linestyle() == "--"
    panel.mode.setCurrentText("Integral")
    panel.lower.setText("0")
    panel.upper.setText("2")
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert "8/3" in panel.output.text()
    assert graph.canvas._region_artists[-1]
    assert len(window._store.entries("history")) == before
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760
    graph.inputs[0].setText("x")
    assert not graph._calculus_keys
    assert not panel.run.isEnabled()


def test_visual_calculus_worker_result_discarded_after_expression_change(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("sin(x)")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    graph.calculus_toggle.click()
    graph.calculus_panel.run.click()
    assert graph._busy
    graph.inputs[0].setText("x")
    _wait_until(lambda: not graph._busy)
    assert not graph._calculus_keys
    assert graph._result is None
    assert not graph.calculus_panel.output.text()


def test_area_between_curves_selection_overlay_and_invalidation(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x")
    graph.add_row("x^2")
    graph.add_row("x^2+y^2=4")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    before = len(window._store.entries("history"))
    graph.calculus_toggle.click()
    panel = graph.calculus_panel
    panel.mode.setCurrentText("Area")
    assert panel.second.count() == panel.source.count() == 2
    assert panel.second.currentData() != panel.source.currentData()
    panel.second.setCurrentIndex(0)
    assert not panel.run.isEnabled()
    panel.second.setCurrentIndex(1)
    assert panel.run.isEnabled()
    panel.lower.setText("0")
    panel.upper.setText("1")
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert panel.output.text() == "Area between curves: 1/6"
    assert graph.canvas._region_artists[-1]
    assert len(window._store.entries("history")) == before
    graph.rows[1].visible_curve.setChecked(False)
    assert not graph._calculus_keys
    assert not panel.run.isEnabled()


def test_parametric_template_mixed_rows_trace_and_viewport_independence(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].clear()
    graph.parametric_button.click()
    row = graph.rows[-1]
    assert row.expression.text().startswith("param(")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    assert graph._result.graph_series[0].relation == "parametric"
    artist = graph.canvas._artists[row.key][0]
    result = graph._result
    graph.canvas.set_view((-2, 2), (-2, 2))
    assert graph._result is result and graph.canvas._artists[row.key][0] is artist
    graph.canvas.draw()
    px, py = graph.canvas.axes.transData.transform((1, 0))
    pinned = graph.canvas.pin_nearest(px, py)
    assert pinned[0] == row.key
    assert "Boundary" not in graph.canvas.annotation.get_text()
    graph.calculus_toggle.click()
    assert graph.calculus_panel.source.count() == 0
    graph.inputs[0].setText("x")
    row.expression.setText("param(a*cos(t),sin(t),0,2*pi)")
    graph.parameters["a"].setValue(20)
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    assert graph.calculus_panel.source.count() == 1
    assert graph._result.graph_series[1].expression.startswith("param((2)*")
    assert graph._result.graph_series[1].segments[0][0] == (2, 0)
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.size().width() == 760


def test_polar_template_and_viewport_trace_and_parameters(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].clear()
    graph.polar_button.click()
    row = graph.rows[-1]
    assert row.expression.text().startswith("polar(")
    row.expression.setText("polar(a,0,2*pi)")
    graph.parameters["a"].setValue(-20)
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    curve = graph._result.graph_series[0]
    assert curve.relation == "polar"
    assert curve.segments[0][0] == (-2, 0)
    result = graph._result
    graph.canvas.set_view((-3, 3), (-3, 3))
    assert graph._result is result
    graph.canvas.draw()
    px, py = graph.canvas.axes.transData.transform((-2, 0))
    pinned = graph.canvas.pin_nearest(px, py)
    assert pinned[0] == row.key
    assert "Boundary" not in graph.canvas.annotation.get_text()
    graph.calculus_toggle.click()
    assert graph.calculus_panel.source.count() == 0
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.size().width() == 760


def test_piecewise_template_endpoint_rendering_and_cleanup(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].clear()
    graph.piecewise_button.click()
    row = graph.rows[-1]
    assert row.expression.text().startswith("piece(")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    curve = graph._result.graph_series[0]
    assert curve.endpoints == ((0, 0, False), (0, 1, True))
    open_marker, closed_marker = graph.canvas._endpoint_artists[row.key]
    from mathforge.ui.theme import COLORS

    assert open_marker.get_markerfacecolor() == COLORS["background"]
    assert closed_marker.get_markerfacecolor() == row.color.currentData()
    row.color.setCurrentIndex(2)
    assert open_marker.get_markeredgecolor() == row.color.currentData()
    assert closed_marker.get_markerfacecolor() == row.color.currentData()
    graph.calculus_toggle.click()
    assert graph.calculus_panel.source.count() == 0
    row.visible_curve.setChecked(False)
    assert row.key not in graph.canvas._endpoint_artists
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.size().width() == 760


def test_parameter_animation_frames_and_history(window):
    from mathforge.ui.parameter_animation import AnimationSettings

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("a*x+b")
    graph.parameter_toggle.click()
    graph._apply_animation_settings("a", AnimationSettings(0, 12, 5, 50, "Once"))
    graph.parameters["a"].setValue(0)
    before = len(window._store.entries("history"))
    frames = []
    graph.requested.connect(lambda request: frames.append(request.graph_functions[0]))
    graph.animation_play.click()
    _wait_until(lambda: not graph._playing and not graph._busy, 20000)
    assert len(frames) == 4
    assert graph.parameters["a"].value() == 12
    assert graph._result.graph_series[0].expression == frames[-1]
    assert len(window._store.entries("history")) == before
    assert not graph.live.isChecked()
    assert not graph.animation_timer.isActive()
    assert graph.parameters["b"].value() == 10
    assert graph.animation_play.text() == "Play"
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760 and window.height() == 480
    assert graph.animation_play.isVisible()


def test_parameter_animation_pauses_and_cancels(window):
    from mathforge.ui.parameter_animation import AnimationSettings

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("a*x")
    graph._apply_animation_settings("a", AnimationSettings(-10, 20, 10, 1000, "Loop"))
    graph.animation_play.click()
    _wait_until(lambda: graph._result is not None and graph.animation_timer.isActive())
    artist = graph.canvas._artists[graph.rows[0].key][0]
    graph.animation_timer.stop()
    graph._advance_animation()
    assert graph._busy
    assert graph.canvas._artists[graph.rows[0].key][0] is artist
    graph.animation_play.click()
    _wait_until(lambda: not graph._busy)
    assert not graph._playing and not graph.animation_timer.isActive()
    assert graph._result is not None
    graph.animation_play.click()
    _wait_until(lambda: graph.animation_timer.isActive())
    graph.inputs[0].setText("b*x")
    assert not graph._playing and not graph.animation_timer.isActive()
    graph.animation_play.click()
    assert "Use parameter a" in graph.message.text()
    graph.animation_target.setCurrentText("b")
    graph.animation_play.click()
    assert graph._playing and graph._busy
    graph.cancel_button.click()
    _wait_until(lambda: not graph._busy)
    assert not graph._playing and not graph.animation_timer.isActive()
    assert not graph.canvas._artists
    graph.animation_play.click()
    _wait_until(lambda: graph.animation_timer.isActive())
    window.calculator_nav.click()
    assert not graph._playing and not graph.animation_timer.isActive()


def test_surface_worker_camera_styles_and_local_history(window):
    window.surface_nav.click()
    surface = window.surface_workspace
    before = len(window._store.entries("history"))
    surface.expression.setText("sqrt(9-x^2-y^2)")
    surface.plot_button.click()
    assert surface._busy
    assert not surface.expression.isEnabled()
    _wait_until(lambda: not surface._busy)
    assert surface.canvas.mesh is not None
    assert surface.canvas.artist is not None
    assert len(window._store.entries("history")) == before
    surface.style.setCurrentText("Wireframe")
    assert surface.canvas.artist is not None
    surface.canvas.zoom(1.2)
    assert surface.canvas._zoom == 1.2
    surface.canvas.reset_camera()
    assert surface.canvas._zoom == 1
    surface.z_min.setValue(0)
    surface.z_max.setValue(2)
    surface._apply_z()
    assert surface.canvas.get_z_limits() == (0, 2)
    surface.style.setCurrentText("Surface")
    assert surface.canvas.get_z_limits() == (0, 2)
    surface.expression.setText("x^y")
    assert surface.canvas.mesh is None
    surface.plot()
    _wait_until(lambda: not surface._busy)
    assert "constant" in surface.message.text()
    surface.expression.setText("x+y")
    surface.plot()
    surface.cancel_button.click()
    _wait_until(lambda: not surface._busy)
    assert "cancelled" in surface.message.text().lower()
    assert surface.canvas.mesh is None
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.width() == 760 and window.height() == 480
    window.graph_nav.click()
    assert window.graph_workspace.isVisible()
    window.surface_nav.click()
    assert surface.expression.text() == "x+y"


def test_graph_analysis_multiple_visible_rows_and_numeric_intersections(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("y=sin(x)")
    hidden = graph.add_row("x^2")
    hidden.visible_curve.setChecked(False)
    graph.add_row("cos(x)")
    graph.add_row("x")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    original = graph.canvas._artists[graph.rows[0].key][0]
    graph.canvas.set_view(graph.axes.get_xlim(), (-4, 4))
    assert graph.canvas._artists[graph.rows[0].key][0] is original
    assert graph.analyze_button.isEnabled()
    graph.analyze_button.click()
    _wait_until(lambda: not graph._busy)
    entries = [graph.landmark_list.itemText(i) for i in range(graph.landmark_list.count())]
    assert any("Intersection · f1, 3:" in label and "≈" in label for label in entries)
    assert any("Intersection · f3, 4:" in label and "≈" in label for label in entries)
    assert not any("f2:" in label or "f2," in label or ", 2:" in label for label in entries)
    index = next(i for i, label in enumerate(entries) if "Intersection · f1, 3:" in label)
    graph.landmark_list.setCurrentIndex(index)
    assert "≈" in graph.canvas.annotation.get_text()


def test_analyze_stays_active_and_reuses_or_refreshes_viewport(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x^2-4")
    graph.add_row("x")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    requests = []
    graph.requested.connect(lambda req: requests.append(req.operation))
    graph.analyze_button.click()
    _wait_until(lambda: not graph._busy)
    assert graph.analyze_button.isChecked()
    cache = graph._analysis_cache
    assert graph.canvas._landmarks
    graph.canvas.set_view((-3, 3), (-4, 4))
    QTest.qWait(400)
    assert graph._analysis_cache is cache
    assert graph.analyze_button.isChecked()
    assert graph.canvas._landmarks
    assert requests == [Op.GRAPH_ANALYSIS]
    graph.canvas.set_view((-12, 12), (-4, 4))
    graph.canvas.set_view((-13, 13), (-4, 4))
    assert graph.canvas._landmarks  # known, still-valid points remain visible
    _wait_until(lambda: graph._analysis_cache is not cache and not graph._busy)
    assert graph._analysis_cache[:2] == (-13, 13)
    assert requests == [Op.GRAPH_ANALYSIS, Op.GRAPH_ANALYSIS]
    graph.inputs[0].setText("x^2-9")
    assert not graph.canvas._landmarks and graph.analyze_button.isChecked()
    graph.canvas.zoom(0.8)
    QTest.qWait(400)
    assert requests == [Op.GRAPH_ANALYSIS, Op.GRAPH_ANALYSIS]  # unplotted edit
    graph.plot()
    _wait_until(lambda: graph._analysis_cache is not None and not graph._busy)
    assert any(p.kind == "root" and p.rows == (0,) and p.x == 3 for p, _ in graph.canvas._landmarks)
    graph.analyze_button.click()
    assert not graph.analyze_button.isChecked()
    assert not graph.canvas._landmarks


def test_partial_analysis_refreshes_on_zoom_with_live_graph(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("sin(x)")
    graph.add_row("cos(x)")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    graph.analyze_button.click()
    _wait_until(lambda: not graph._busy)
    assert graph._analysis_cache[3]
    graph.live.setChecked(True)
    requests = []
    graph.requested.connect(lambda req: requests.append(req.operation))
    graph.canvas.set_view((-5, 5), (-3, 3))
    graph.canvas.set_view((-2, 2), (-3, 3))
    assert graph.canvas._landmarks
    _wait_until(lambda: graph._analysis_cache[:2] == (-2, 2) and not graph._busy)
    assert requests == [Op.GRAPH, Op.GRAPH_ANALYSIS]
    assert graph.analyze_button.isChecked()


def test_shared_and_independent_parameters_are_scoped(window):
    from mathforge.ui.parameter_animation import AnimationSettings

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("a*x+b+c")
    second = graph.add_row("a*x+b+c")
    third = graph.add_row("x^2")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    unrelated = graph.canvas._artists[third.key][0]
    assert [graph.parameters[name].value() for name in "abc"] == [10, 10, 0]
    graph.parameter_toggle.click()
    graph.parameter_values["a"].setValue(2.5)
    request, _ = graph.capture()
    assert request.graph_functions[:2] == ("(2.5)*x+(1)+(0)",) * 2
    assert graph.canvas._artists[third.key][0] is unrelated
    graph.parameter_scope.setCurrentIndex(graph.parameter_scope.findData(second.key))
    assert not graph.parameters["a"].isEnabled()
    graph.parameter_independent.setChecked(True)
    assert graph.parameters["a"].isEnabled()
    assert graph.parameter_values["a"].value() == 2.5
    graph._apply_animation_settings("a", AnimationSettings(-200, 200, 5, 50, "Once"))
    graph.parameter_values["a"].setValue(-3.5)
    request, _ = graph.capture()
    assert request.graph_functions[:2] == ("(2.5)*x+(1)+(0)", "(-3.5)*x+(1)+(0)")
    graph.parameter_scope.setCurrentIndex(0)
    graph.parameters["a"].setValue(40)
    assert graph.capture()[0].graph_functions[:2] == ("(4)*x+(1)+(0)", "(-3.5)*x+(1)+(0)")
    graph.parameter_scope.setCurrentIndex(graph.parameter_scope.findData(second.key))
    assert graph.parameters["a"].minimum() == -200
    graph.parameter_reset.click()
    assert graph.capture()[0].graph_functions[:2] == ("(4)*x+(1)+(0)", "(1)*x+(1)+(0)")
    assert graph.parameters["a"].minimum() == -100
    graph.parameter_independent.setChecked(False)
    assert graph.capture()[0].graph_functions[:2] == ("(4)*x+(1)+(0)",) * 2
    graph.remove_row(second.key)
    assert graph.parameter_scope.currentIndex() == 0
    assert graph.parameter_values["a"].value() == 4.0


def test_local_parameter_animation_does_not_change_shared_curve(window):
    from mathforge.ui.parameter_animation import AnimationSettings

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("a*x")
    second = graph.add_row("a*x")
    graph.parameter_scope.setCurrentIndex(graph.parameter_scope.findData(second.key))
    graph.parameter_independent.setChecked(True)
    graph._apply_animation_settings("a", AnimationSettings(0, 10, 5, 50, "Once"))
    graph.parameters["a"].setValue(0)
    frames = []
    graph.requested.connect(lambda req: frames.append(req.graph_functions))
    graph.animation_play.click()
    _wait_until(lambda: not graph._playing and not graph._busy, 20000)
    assert frames == [
        ("(1)*x", "(0)*x"),
        ("(1)*x", "(0.5)*x"),
        ("(1)*x", "(1)*x"),
    ]
    assert graph._shared_parameters.values["a"] == 10
    assert second.parameter_state.values["a"] == 10


def test_graph_burst_supersedes_worker_once_and_uses_latest_view(app):
    from mathforge.application.calculator import CalculationResult, CalculationStatus
    from mathforge.ui.graph_workspace import GraphWorkspace

    graph = GraphWorkspace()
    try:
        requests = []
        cancellations = []
        graph.requested.connect(requests.append)
        graph.superseded.connect(lambda: cancellations.append(True))
        graph.set_active(True)
        graph.timer.stop()
        graph.plot()
        assert len(requests) == 1
        for limit in (9, 8, 7, 6, 5):
            graph.canvas.set_view((-limit, limit), (-5, 5))
        assert len(cancellations) == 1
        assert len(requests) == 1
        graph.finish(CalculationResult(CalculationStatus.CANCELLED, "Superseded"))
        _wait_until(lambda: len(requests) == 2)
        assert (requests[1].graph_lower, requests[1].graph_upper) == (-5, 5)
        assert graph._busy
    finally:
        graph.set_active(False)
        graph.close()


def test_calculus_persists_through_pan_zoom_and_scoped_parameter_edit(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x")
    second = graph.add_row("a*x^2")
    graph.parameter_scope.setCurrentIndex(graph.parameter_scope.findData(second.key))
    graph.parameter_independent.setChecked(True)
    graph.parameters["a"].setValue(20)
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    graph.calculus_toggle.click()
    panel = graph.calculus_panel
    panel.source.setCurrentIndex(panel.source.findData(second.key))
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert panel.output.text().endswith("4*x")
    requests = []
    graph.requested.connect(lambda req: requests.append(req.operation))
    artist = graph.canvas._artists[-1][0]
    graph.canvas.set_view((-4, 4), (-3, 3))
    graph.canvas.set_view((-3, 3), (-3, 3))
    assert panel.source.currentData() == second.key
    assert panel.output.text().endswith("4*x")
    assert graph.canvas._artists[-1][0] is artist
    _wait_until(lambda: graph._calculus_coverage[:2] == (-3, 3) and not graph._busy)
    assert requests == [Op.GRAPH_DERIVATIVE]
    assert panel.source.currentData() == second.key
    graph.parameters["a"].setValue(30)
    assert not graph._calculus_keys and not panel.output.text()
    assert graph._calculus_plan is not None
    graph.plot()
    _wait_until(lambda: panel.output.text().endswith("6*x") and not graph._busy)
    assert requests == [Op.GRAPH_DERIVATIVE, Op.GRAPH, Op.GRAPH_DERIVATIVE]
    graph.calculus_toggle.click()
    assert graph._calculus_plan is None and not graph._calculus_keys


def test_calculus_tangent_and_integral_persist_with_live_and_analyze(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("x^2")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    graph.analyze_button.click()
    _wait_until(lambda: not graph._busy)
    graph.calculus_toggle.click()
    panel = graph.calculus_panel
    panel.mode.setCurrentText("Tangent")
    panel.point.setText("2")
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert "slope = 4" in panel.output.text()
    graph.live.setChecked(True)
    requests = []
    graph.requested.connect(lambda req: requests.append(req.operation))
    graph.canvas.set_view((-2, 1), (-4, 4))
    _wait_until(lambda: graph._result is not None and not graph._busy)
    # Cached straight tangent covers this subrange even though its anchor is offscreen.
    assert requests == [Op.GRAPH]
    assert "slope = 4" in panel.output.text()
    assert graph._calculus_keys == [-1, -2]
    graph.canvas.set_view((11, 15), (-4, 4))
    _wait_until(lambda: graph._calculus_coverage[:2] == (11, 15) and not graph._busy)
    assert graph.analyze_button.isChecked()
    _wait_until(lambda: graph._analysis_cache[:2] == (11, 15) and not graph._busy)
    assert "slope = 4" in panel.output.text()
    assert requests[-3:] == [Op.GRAPH, Op.GRAPH_TANGENT, Op.GRAPH_ANALYSIS]
    panel.mode.setCurrentText("Integral")
    panel.lower.setText("0")
    panel.upper.setText("2")
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert panel.output.text() == "Signed integral: 8/3"
    assert not graph._calculus_keys
    graph.canvas.set_view((-1, 3), (-1, 8))
    _wait_until(lambda: graph._calculus_coverage[:2] == (-1, 3) and not graph._busy)
    assert panel.output.text() == "Signed integral: 8/3"
    assert graph.canvas._region_artists[-1]


def test_calculus_control_change_discards_inflight_result(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("sin(x)")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    graph.calculus_toggle.click()
    panel = graph.calculus_panel
    panel.run.click()
    assert graph._busy
    panel.mode.setCurrentText("Integral")
    _wait_until(lambda: not graph._busy)
    assert not graph._calculus_keys and not panel.output.text()
    assert graph._calculus_plan is None


def test_calculus_area_uses_independent_parameter_sets_and_retains_sources(window):
    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("a*x")
    second = graph.add_row("a*x")
    graph.parameter_scope.setCurrentIndex(graph.parameter_scope.findData(second.key))
    graph.parameter_independent.setChecked(True)
    graph.parameters["a"].setValue(30)
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    graph.calculus_toggle.click()
    panel = graph.calculus_panel
    panel.mode.setCurrentText("Area")
    panel.second.setCurrentIndex(panel.second.findData(second.key))
    panel.lower.setText("0")
    panel.upper.setText("1")
    panel.run.click()
    _wait_until(lambda: not graph._busy)
    assert panel.output.text() == "Area between curves: 1"
    graph.canvas.set_view((0, 0.5), (-1, 3))
    _wait_until(lambda: graph._calculus_coverage[:2] == (0, 0.5) and not graph._busy)
    assert panel.output.text() == "Area between curves: 1"
    assert panel.source.currentData() == graph.rows[0].key
    assert panel.second.currentData() == second.key
    assert graph.canvas._region_artists[-1]


def test_analysis_filters_are_local_stable_and_distinguish_empty_results(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.graph_nav.click()
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.inputs[0].setText("sin(x)")
    first = graph.rows[0]
    hidden = graph.add_row("x^2")
    hidden.visible_curve.setChecked(False)
    second = graph.add_row("cos(x)")
    third = graph.add_row("x")
    graph.plot()
    _wait_until(lambda: graph._result is not None)
    requests = []
    graph.requested.connect(lambda request: requests.append(request.operation))
    graph.analyze_button.click()
    _wait_until(lambda: not graph._busy)
    panel = graph.analysis_panel
    assert not panel.isHidden()
    assert panel.scope.findData(str(hidden.key)) == -1
    assert "partial analysis" in panel.status.text()
    cache = graph._analysis_cache
    panel.scope.setCurrentIndex(panel.scope.findData(f"{first.key},{second.key}"))
    assert graph.canvas._landmarks
    assert all(p.rows == (0, 1) and p.kind == "intersection" for p, _ in graph.canvas._landmarks)
    panel.precision.setCurrentIndex(panel.precision.findData("approximate"))
    assert all(p.approximate for p, _ in graph.canvas._landmarks)
    graph.landmark_list.setCurrentIndex(1)
    assert "≈" in panel.detail.text()
    assert "f1, 3" in panel.detail.text()
    panel.kind.setCurrentIndex(panel.kind.findData("root"))
    assert not graph.canvas._landmarks
    assert "no matching results" in panel.status.text()
    assert graph.landmark_list.isHidden()
    assert graph._analysis_cache is cache
    assert requests == [Op.GRAPH_ANALYSIS]

    # Removing a hidden row renumbers the labels but not the chosen pair.
    graph.remove_row(hidden.key)
    assert panel.scope.currentData() == f"{first.key},{second.key}"
    panel.kind.setCurrentIndex(0)
    graph.plot()
    _wait_until(lambda: graph._analysis_cache is not None and not graph._busy)
    assert panel.scope.currentData() == f"{first.key},{second.key}"
    assert all("f1, 2" in label for _, label in graph.canvas._landmarks)
    graph.remove_row(second.key)
    assert panel.scope.currentData() == ""
    assert panel.scope.findData(str(third.key)) >= 0
    graph.analyze_button.click()
    assert panel.isHidden()


def test_calculus_conditional_primitive_and_nonsmooth_derivative_ui(window):
    window.calculus_nav.click()
    window.operation_choice.setCurrentText("Indefinite integral")
    window.expression_input.setText("abs(x)")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_title.text() == "Conditional result"
    assert "C" in window._result.text
    assert "arbitrary constant" in window.result_note.text()
    window.operation_choice.setCurrentText("Derivative")
    window.calculus_fields.order.setValue(2)
    assert not window.copy_button.isEnabled()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_title.text() == "Unevaluated result"
    assert "distributional" in window.result_note.text()


def test_calculator_reference_layout_reflows_and_preserves_draft(window):
    from PySide6.QtWidgets import QBoxLayout

    window.resize(1440, 900)
    QApplication.processEvents()
    body = window.calculator_body
    assert body.columns.direction() == QBoxLayout.Direction.LeftToRight
    assert window.workspace_content.width() <= 1120
    assert window.result_stack.mapTo(window, window.result_stack.rect().topLeft()).y() < (
        window.math_input_tools.keypad.mapTo(
            window, window.math_input_tools.keypad.rect().topLeft()
        ).y()
    )
    window.expression_input.setText("2+3")
    window.calculate_button.click()
    window.resize(760, 480)
    QApplication.processEvents()
    assert body.columns.direction() == QBoxLayout.Direction.TopToBottom
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
    assert window.result_output.toPlainText() == "5"
    window.algebra_nav.click()
    assert not window.calculator_history.isVisible()
    assert not window.keypad_card.isVisible()
    window.calculator_nav.click()
    assert window.expression_input.text() == "2+3"
    assert window.result_output.toPlainText() == "5"
    assert window.calculator_history.isVisible()


def test_calculator_recent_history_is_filtered_bounded_and_restores_input(window):
    history = window.calculator_history
    assert history.entries.count() == 0
    for value in range(8):
        window.expression_input.setText(f"{value}+1")
        window.calculate_button.click()
    window.algebra_nav.click()
    window.expression_input.setText("2*x+3*x")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    window.calculator_nav.click()
    assert history.entries.count() == 6
    assert history.entries.item(0).text() == "7+1\n8"
    assert history.entries.item(5).text() == "2+1\n3"
    count = len(window._store.entries("history"))
    history.entries.setCurrentRow(3)
    history.restore_button.click()
    assert window.expression_input.text() == "4+1"
    assert not window.copy_button.isEnabled()
    assert len(window._store.entries("history")) == count


def test_calculator_history_refreshes_after_library_changes(window):
    window.expression_input.setText("4+4")
    window.calculate_button.click()
    window.library_nav.click()
    library = window.library_workspace
    library.tabs.setCurrentIndex(1)
    library.history_enabled.setChecked(False)
    library.save_preferences_button.click()
    window.calculator_nav.click()
    assert window.calculator_history.message.text() == "History recording is off."
    assert window.calculator_history.entries.count() == 1
    window.expression_input.setText("8+8")
    window.calculate_button.click()
    assert window.calculator_history.entries.count() == 1
    assert window.result_output.toPlainText() == "16"


def test_calculator_recent_history_read_failure_is_nonfatal(window, monkeypatch):
    from mathforge.storage.local_store import StorageError

    def fail(*_args, **_kwargs):
        raise StorageError("Unavailable")

    monkeypatch.setattr(window._store, "entries", fail)
    window.expression_input.setText("4+4")
    window.calculate_button.click()
    assert window.result_output.toPlainText() == "8"
    assert window.calculator_history.message.text() == (
        "Recent calculations unavailable. Check the Library."
    )


def test_shared_templates_context_and_placeholder_navigation(window):
    tools = window.math_input_tools
    window.expression_input.setFocus()
    tools.quick_buttons["fraction"].click()
    assert window.expression_input.text() == "()/()"
    assert window.expression_input.cursorPosition() == 1
    QTest.keyClicks(window.expression_input, "2")
    QTest.keyClick(window.expression_input, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
    assert window.expression_input.cursorPosition() == 5
    QTest.keyClicks(window.expression_input, "3")
    assert window.expression_input.text() == "(2)/(3)"
    window.calculate_button.click()
    assert window._result.text == "2/3"
    window.algebra_nav.click()
    assert tools.quick_tools.isVisible()
    assert not tools.quick_buttons["sqrt"].isVisible()
    assert not tools.functions_button.isVisible()
    next(action for action in tools.variable_menu.actions() if action.text() == "y").trigger()
    assert window.expression_input.text() == "y"
    window.expression_input.selectAll()
    tools.quick_buttons["square"].click()
    assert window.expression_input.text() == "(y)^2"
    window.expression_input.undo()
    assert window.expression_input.text() == "y"
    window.calculus_nav.click()
    window.calculus_fields.variable.setCurrentText("t")
    assert [action.text() for action in tools.variable_menu.actions()] == ["t"]
    tools.variable_menu.actions()[0].trigger()
    window.expression_input.selectAll()
    next(
        action for action in tools.functions_button.menu().actions() if action.text() == "exp"
    ).trigger()
    assert window.expression_input.text() == "exp(t)"


def test_visual_shorthand_calculator_and_algebra(window):
    window.expression_input.setText("2³·3")
    window.calculate_button.click()
    assert window._result.text == "24"
    assert window._result.status.value == "exact"
    window.expression_input.setText("√(9)+2²")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "7"
    window.algebra_nav.click()
    window.expression_input.setText("x²+x²")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "2*x**2"


def test_result_presentation_switch_does_not_recalculate(window):
    window.expression_input.setText("1/3")
    window.calculate_button.click()
    assert window.result_stack.currentWidget() is window.math_view
    assert window.result_presentation.isVisible()
    window.result_presentation.click()
    assert window.result_stack.currentWidget() is window.result_output
    assert window.result_output.toPlainText() == "1/3"
    assert window.result_presentation.text() == "Formula"
    assert len(window._store.entries("history")) == 1
    window.result_presentation.click()
    assert window.result_stack.currentWidget() is window.math_view
    window.expression_input.setText("1/0")
    window.calculate_button.click()
    assert not window.result_presentation.isVisible()
    assert window.result_stack.currentWidget() is window.result_output
    assert not window.copy_button.isEnabled()


def test_preview_refresh_clears_stale_formula_and_resizes(window):
    tools = window.math_input_tools
    window.expression_input.setText("(1/2)/(3/4)")
    _wait_until(lambda: tools.preview_scroll.isVisible())
    height = tools.preview_scroll.height()
    assert height > 58
    assert tools.preview.pixmap() is not None and not tools.preview.pixmap().isNull()
    window.expression_input.setText("√2")
    assert not tools.preview_scroll.isVisible()
    _wait_until(lambda: tools.message.text().startswith("Syntax:"))
    assert not tools.preview_scroll.isVisible()
    window.expression_input.clear()
    assert not tools.preview_slot.isVisible()


def test_direct_math_raster_has_visible_glyphs_and_transparent_background(app):
    from mathforge.ui.math_renderer import render_math

    pixmap = render_math(r"\frac{1}{2}")
    assert pixmap is not None and not pixmap.isNull()
    image = pixmap.toImage()
    alphas = [
        image.pixelColor(x, y).alpha() for x in range(image.width()) for y in range(image.height())
    ]
    assert min(alphas) == 0
    assert max(alphas) > 200
    assert render_math(r"\notSupportedMathCommand") is None
    assert render_math("x" * 257) is None


def test_tall_result_expands_then_returns_to_base_height(window):
    from mathforge.application.calculator import CalculationResult, CalculationStatus

    base_height = window.result_stack.height()
    formula = r"\frac{\frac{1}{2}}{\frac{3}{4}}"
    window._render_math_result(CalculationResult(CalculationStatus.EXACT, "2/3", latex=formula))
    assert window.result_stack.currentWidget() is window.math_view
    assert window.result_stack.height() > base_height
    assert window.result_stack.height() <= 240
    window.expression_input.setText("2+2")
    assert window.result_stack.height() == base_height
    assert not window.result_presentation.isVisible()


def test_algebra_operation_panel_rational_domain_and_reuse(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.algebra_nav.click()
    assert window.algebra_fields.isVisible()
    assert not window.operation_choice.isVisible()
    window.algebra_fields.buttons[Op.CANCEL_RATIONAL].click()
    window.algebra_fields.example.click()
    assert window.expression_input.text() == "(x^2-1)/(x-1)"
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "x + 1"
    assert window.result_title.text() == "Conditional result"
    assert "(x - 1) ≠ 0" in window.result_note.text()
    assert not window.reuse_button.isEnabled()
    assert window._store.entries("history")[0].request.operation is Op.CANCEL_RATIONAL
    window.algebra_fields.buttons[Op.EXPAND].click()
    window.expression_input.setText("(x+1)^2")
    window.calculate_button.click()
    _wait_until(lambda: window.reuse_button.isEnabled())
    window.reuse_button.click()
    assert window.expression_input.text() == "x**2 + 2*x + 1"
    assert not window.copy_button.isEnabled()


def test_algebra_substitution_history_restores_controls(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.algebra_nav.click()
    controls = window.algebra_fields
    controls.buttons[Op.SUBSTITUTE].click()
    assert controls.substitution.isVisible()
    controls.variable.setCurrentText("y")
    controls.value.setText("1/3")
    window.expression_input.setText("x+y")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "x + 1/3"
    entry = window._store.entries("history")[0]
    controls.value.setText("")
    assert not window.calculate_button.isEnabled()
    assert not window.copy_button.isEnabled()
    window.calculator_nav.click()
    assert not controls.isVisible()
    window._restore_entry(entry)
    assert controls.substitution.isVisible()
    assert controls.variable.currentText() == "y"
    assert controls.value.text() == "1/3"
    assert window.expression_input.text() == "x+y"
    assert not window.copy_button.isEnabled()
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def test_calculus_point_controls_and_history(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.calculus_nav.click()
    controls = window.calculus_fields
    controls.buttons[Op.DERIVATIVE_AT].click()
    controls.example.click()
    assert controls.point.isVisible()
    assert not controls.order.isVisible()
    assert not controls.direction.isVisible()
    assert window.expression_input.text() == "x^3"
    assert controls.point.text() == "2"
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "12"
    entry = window._store.entries("history")[0]
    controls.point.clear()
    assert not window.calculate_button.isEnabled()
    assert not window.copy_button.isEnabled()
    window._restore_entry(entry)
    assert controls.buttons[Op.DERIVATIVE_AT].isChecked()
    assert controls.point.text() == "2"
    controls.buttons[Op.LIMIT].click()
    controls.point.setText("oo")
    assert not controls.direction.isVisible()
    assert controls.request("1/x", Op.LIMIT).direction == "both"
    controls.point.setText("0")
    assert controls.direction.isVisible()
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def test_calculus_numerical_integral_ui(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.calculus_nav.click()
    controls = window.calculus_fields
    controls.buttons[Op.NUMERIC_DEFINITE_INTEGRAL].click()
    controls.example.click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.status.value == "approximate"
    assert "not a guaranteed error bound" in window.result_note.text()
    controls.upper.clear()
    assert not window.calculate_button.isEnabled()
    assert not window.copy_button.isEnabled()


def test_calculus_graph_transfer_preserves_draft_and_curves(window):
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.rows[0].expression.setText("sin(x)")
    window.calculus_nav.click()
    window.calculus_fields.variable.setCurrentText("t")
    window.expression_input.setText("sin(t)+t^2")
    window.graph_input_button.click()
    assert window._workspace == "graphing"
    assert [row.expression.text() for row in graph.rows if row.expression.text()] == [
        "sin(x)",
        "sin(x)+x^2",
    ]
    window.calculus_nav.click()
    assert window.expression_input.text() == "sin(t)+t^2"
    assert window.calculus_fields.variable.currentText() == "t"
    window.graph_input_button.click()
    assert len([row for row in graph.rows if row.expression.text()]) == 2


def test_equation_modes_examples_and_drafts(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.equations_nav.click()
    fields = window.equation_fields
    fields.variables.setText("t")
    window.expression_input.setText("t^2=4")
    fields.buttons[Op.LINEAR_SYSTEM].click()
    assert fields.variables.text() == "x,y"
    fields.example.click()
    assert fields.count.text() == "2/6 equations"
    assert not window.math_input_tools.isVisible()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert "Unique solution" in window.result_note.text()
    fields.buttons[Op.SOLVE].click()
    assert fields.variables.text() == "t"
    assert window.expression_input.text() == "t^2=4"
    assert window.math_input_tools.isVisible()
    fields.buttons[Op.SOLVE_RATIONAL].click()
    fields.example.click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "{-1}"
    assert not window.graph_input_button.isEnabled()
    entry = window._store.entries("history")[0]
    fields.buttons[Op.LINEAR_SYSTEM].click()
    window._restore_entry(entry)
    assert fields.buttons[Op.SOLVE_RATIONAL].isChecked()
    assert fields.variables.text() == "x"
    assert not window.copy_button.isEnabled()
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def test_polynomial_equation_graph_transfer(window):
    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.rows[0].expression.setText("cos(x)")
    window.equations_nav.click()
    window.equation_fields.variables.setText("t")
    window.expression_input.setText("t^2=4")
    assert not window.graph_input_button.isEnabled()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.graph_input_button.isEnabled()
    window.graph_input_button.click()
    assert window._workspace == "graphing"
    assert [row.expression.text() for row in graph.rows if row.expression.text()] == [
        "cos(x)",
        "(x^2)-(4)",
    ]
    window.equations_nav.click()
    assert window.expression_input.text() == "t^2=4"
    assert window.graph_input_button.isEnabled()
    window.equation_fields.domain.setCurrentText("Complex numbers")
    assert not window.graph_input_button.isEnabled()


def test_linear_system_graph_transfer(window):
    from mathforge.application.calculator import CalculationOperation as Op

    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.rows[0].expression.setText("sin(x)")
    window.equations_nav.click()
    window.equation_fields.buttons[Op.LINEAR_SYSTEM].click()
    window.equation_fields.example.click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.graph_input_button.isEnabled()
    window.graph_input_button.click()
    assert window._workspace == "graphing"
    assert [row.expression.text() for row in graph.rows if row.expression.text()] == [
        "sin(x)",
        "x+y=5",
        "2*x-y=1",
    ]


def test_equation_system_graph_transfer_is_atomic_when_capacity_is_insufficient(window):
    from mathforge.application.calculator import CalculationOperation as Op
    from mathforge.engine.graphing import MAX_GRAPH_FUNCTIONS

    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.rows[0].expression.setText("sin(x)")
    for i in range(1, MAX_GRAPH_FUNCTIONS - 1):
        graph.add_row(f"x+{i}")
    before = [row.expression.text() for row in graph.rows]
    window.equations_nav.click()
    window.equation_fields.buttons[Op.LINEAR_SYSTEM].click()
    window.equation_fields.example.click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_title.text() == "Unique solution"
    window.graph_input_button.click()
    assert window._workspace == "equations"
    assert [row.expression.text() for row in graph.rows] == before
    assert "Graph is full" in window.statusBar().currentMessage()


def test_matrix_workspace_dimensions_and_examples(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.matrices_nav.click()
    picker = window.matrix_picker
    fields = window.matrix_fields
    assert not window.operation_choice.isVisible()
    assert picker.buttons[Op.MATRIX_ADD].isChecked()
    fields.a.columns.setValue(3)
    assert not window.calculate_button.isEnabled()
    assert "identical dimensions" in fields.compatibility.text()
    picker.buttons[Op.MATRIX_MULTIPLY].click()
    assert not window.calculate_button.isEnabled()
    fields.b.rows.setValue(3)
    assert window.calculate_button.isEnabled()
    assert "2 × 2" in fields.compatibility.text()
    picker.category_buttons[1].click()
    assert picker.buttons[Op.DETERMINANT].isChecked()
    assert not fields.b.isVisible()
    assert not window.calculate_button.isEnabled()
    picker.example.click()
    assert window.calculate_button.isEnabled()
    picker.category_buttons[2].click()
    assert picker.buttons[Op.MATRIX_NULLSPACE].isChecked()
    picker.example.click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.matrix_values
    assert "Dimension 2" in window.result_note.text()


def test_matrix_clipboard_and_result_reuse(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.matrices_nav.click()
    fields = window.matrix_fields
    QApplication.clipboard().setText("1\t2\n3\t4")
    fields.a.paste()
    assert fields.a.values() == (("1", "2"), ("3", "4"))
    QApplication.clipboard().setText("1,2\n3")
    fields.a.paste()
    assert fields.a.values() == (("1", "2"), ("3", "4"))
    assert "same number" in fields.a.message.text()
    fields.a.transpose()
    assert fields.a.values() == (("1", "3"), ("2", "4"))
    fields.a.transpose()
    window.matrix_picker.category_buttons[1].click()
    window.matrix_picker.buttons[Op.INVERSE].click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_stack.currentWidget() is window.matrix_result_table
    assert window.matrix_result_table.item(1, 0).text() == "3/2"
    window.matrix_copy_cells.click()
    assert QApplication.clipboard().text() == "-2\t1\n3/2\t-1/2"
    window.matrix_use_b.click()
    assert fields.b.values() == (("-2", "1"), ("3/2", "-1/2"))
    assert not window.copy_button.isEnabled()
    window.matrix_picker.category_buttons[0].click()
    window.matrix_picker.buttons[Op.MATRIX_MULTIPLY].click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.matrix_values == (("1", "0"), ("0", "1"))
    window.matrix_use_a.click()
    assert fields.a.values() == (("1", "0"), ("0", "1"))


def test_matrix_power_history_and_narrow_layout(window):
    from PySide6.QtWidgets import QBoxLayout

    from mathforge.application.calculator import CalculationOperation as Op

    window.matrices_nav.click()
    picker = window.matrix_picker
    fields = window.matrix_fields
    picker.buttons[Op.MATRIX_POWER].click()
    picker.example.click()
    picker.power.setValue(3)
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    entry = window._store.entries("history")[0]
    assert entry.request.order == 3
    assert window._result.matrix_values == (("37", "54"), ("81", "118"))
    picker.power.setValue(4)
    assert not window.copy_button.isEnabled()
    window._restore_entry(entry)
    assert picker.power.value() == 3
    assert picker.buttons[Op.MATRIX_POWER].isChecked()
    picker.buttons[Op.MATRIX_ADD].click()
    fields.a.rows.setValue(6)
    fields.a.columns.setValue(6)
    fields.b.rows.setValue(6)
    fields.b.columns.setValue(6)
    window.resize(760, 480)
    QApplication.processEvents()
    assert fields.editors.direction() == QBoxLayout.Direction.TopToBottom
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def test_matrix_cell_editor_text_fits_and_commits(window):
    from PySide6.QtWidgets import QLineEdit, QStyle, QStyleOptionFrame

    window.matrices_nav.click()
    table = window.matrix_fields.a.table
    table.setCurrentCell(0, 0)
    table.editItem(table.item(0, 0))
    QApplication.processEvents()
    editor = table.findChild(QLineEdit, "matrixCellEditor")
    assert editor is not None
    options = QStyleOptionFrame()
    options.initFrom(editor)
    options.rect = editor.rect()
    options.lineWidth = editor.style().pixelMetric(
        QStyle.PixelMetric.PM_DefaultFrameWidth, options, editor
    )
    content = editor.style().subElementRect(QStyle.SubElement.SE_LineEditContents, options, editor)
    assert content.height() >= editor.fontMetrics().height() + 2
    assert editor.height() >= editor.sizeHint().height()
    editor.selectAll()
    QTest.keyClicks(editor, "89/3")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert table.item(0, 0).text() == "89/3"


def test_advanced_categories_paired_inputs_and_history(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.advanced_nav.click()
    fields = window.advanced_fields
    assert not window.operation_choice.isVisible()
    assert fields.buttons[Op.TAYLOR].isChecked()
    fields.category_buttons[2].click()
    fields.buttons[Op.VECTOR_PROJECT].click()
    fields.example.click()
    assert window.expression_input.text() == "3,4"
    assert fields.secondary.text() == "1,0"
    assert fields.secondary_panel.isVisible()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "Matrix([[3], [0]])"
    entry = window._store.entries("history")[0]
    assert entry.request.expression == "3,4;1,0"
    fields.secondary.clear()
    assert not window.calculate_button.isEnabled()
    assert not window.copy_button.isEnabled()
    fields.category_buttons[0].click()
    assert not fields.secondary_panel.isVisible()
    window._restore_entry(entry)
    assert fields.buttons[Op.VECTOR_PROJECT].isChecked()
    assert fields.secondary.text() == "1,0"
    assert window.expression_input.text() == "3,4"
    assert not window.copy_button.isEnabled()
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def test_advanced_named_statistics_and_invalid_bounds(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.advanced_nav.click()
    fields = window.advanced_fields
    fields.category_buttons[4].click()
    fields.buttons[Op.SAMPLE_STATISTICS].click()
    fields.example.click()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.result_stack.currentWidget() is window.result_output
    assert "Sample variance: 5/2" in window.result_output.toPlainText()
    fields.category_buttons[0].click()
    fields.example.click()
    fields.point.clear()
    assert not window.calculate_button.isEnabled()


def test_advanced_interpolation_and_taylor_graph_transfer(window):
    from mathforge.application.calculator import CalculationOperation as Op

    graph = window.graph_workspace
    graph.live.setChecked(False)
    graph.rows[0].expression.setText("sin(x)")
    window.advanced_nav.click()
    fields = window.advanced_fields
    fields.category_buttons[1].click()
    fields.buttons[Op.POLYNOMIAL_INTERPOLATION].click()
    fields.example.click()
    assert not window.graph_input_button.isEnabled()
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window.graph_input_button.isEnabled()
    window.graph_input_button.click()
    assert window._workspace == "graphing"
    assert [row.expression.text() for row in graph.rows if row.expression.text()] == [
        "sin(x)",
        "x**2+1",
    ]
    window.advanced_nav.click()
    fields.category_buttons[0].click()
    fields.example.click()
    fields.order.setValue(2)
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    window.graph_input_button.click()
    assert window._workspace == "graphing"
    values = [row.expression.text() for row in graph.rows if row.expression.text()]
    assert "exp(x)" in values
    assert "x**2/2+x+1" in values


def test_switch_workspace_commits_active_matrix_editor(window):
    from PySide6.QtWidgets import QLineEdit

    from mathforge.application.calculator import CalculationOperation as Op

    window.matrices_nav.click()
    table = window.matrix_fields.a.table
    table.setCurrentCell(0, 0)
    table.editItem(table.item(0, 0))
    QApplication.processEvents()
    editor = table.findChild(QLineEdit, "matrixCellEditor")
    editor.selectAll()
    QTest.keyClicks(editor, "-89/3")
    window.advanced_nav.click()
    QApplication.processEvents()
    assert table.item(0, 0).text() == "-89/3"
    assert window.advanced_fields.buttons[Op.TAYLOR].isChecked()
    assert window.expression_input.placeholderText() == "e.g. exp(x)"


def test_multi_surface_real_worker_sequential_requests(window):
    window.surface_nav.click()
    surface = window.surface_workspace
    surface.expression.setText("x+y")
    second = surface.add_row("4")
    third = surface.add_row("x^y")
    surface.plot()
    _wait_until(lambda: not surface._busy)
    assert surface.rows[0].mesh is not None and second.mesh is not None
    assert third.mesh is None
    assert len(surface.canvas._layers) == 2
    assert "constant" in third.note.text()
    window.calculator_nav.click()
    assert window._workspace == "calculator"


def test_surface_quality_live_and_scene_restore(window):
    window.surface_nav.click()
    surface = window.surface_workspace
    surface.expression.setText("x+y")
    surface.live.setChecked(True)
    _wait_until(lambda: surface.rows[0].mesh is not None and not surface._busy)
    assert len(surface.rows[0].mesh.values) == 65
    surface.quality.setCurrentIndex(surface.quality.findData(129))
    _wait_until(lambda: surface.rows[0].mesh is not None and not surface._busy)
    assert len(surface.rows[0].mesh.values) == 129
    other = surface.add_row("4")
    other.style.setCurrentIndex(1)
    other.visible_surface.setChecked(False)
    other.opacity.setCurrentIndex(other.opacity.findData(0.5))
    _wait_until(lambda: other.mesh is not None and not surface._busy)
    surface.z_min.setValue(-2)
    surface.z_max.setValue(6)
    surface._apply_z()
    saved = surface.capture()
    window._store.save_preset("3D example", saved)
    entry = window._store.entries("preset")[0]
    surface.expression.setText("x^2")
    window.calculator_nav.click()
    QTest.qWait(350)
    assert not surface._busy
    assert surface.rows[0].mesh is None
    window._restore_entry(entry)
    assert surface.capture() == saved
    assert not surface.live.isChecked()
    assert all(row.mesh is None for row in surface.rows)
    surface.plot()
    _wait_until(lambda: not surface._busy)
    assert all(row.mesh is not None for row in surface.rows)
    assert surface.canvas.get_z_limits() == (-2, 6)


def test_surface_calculus_worker_round_trip(window):
    window.surface_nav.click()
    surface = window.surface_workspace
    surface.expression.setText("x^2+y^2")
    surface.tool_choice.setCurrentText("Calculus")
    surface.calculus_x.setValue(1)
    surface.calculus_y.setValue(2)
    surface.calculus_run.click()
    _wait_until(lambda: not surface._busy)
    assert "Gradient: (2, 4)" in surface.calculus_result.toPlainText()
    assert surface.rows[0].mesh is None
    surface.tool_choice.setCurrentText("Surfaces")
    surface.plot()
    _wait_until(lambda: not surface._busy)
    assert surface.rows[0].mesh is not None


def test_implicit_surface_mixed_scene_worker_round_trip(window):
    from mathforge.engine.surfaces import SurfaceMesh, VolumeMesh

    window.surface_nav.click()
    surface = window.surface_workspace
    surface.expression.setText("x^2+y^2+z^2=a^2")
    second = surface.add_row("1")
    surface.plot()
    _wait_until(lambda: not surface._busy)
    mesh = surface.rows[0].mesh
    assert isinstance(mesh, VolumeMesh)
    assert isinstance(second.mesh, SurfaceMesh)
    assert len(surface.canvas._layers) == 2
    surface.tool_choice.setCurrentText("Analyze")
    assert "Point probe requires" in surface.analysis_result.text()
    surface.analysis_mode.setCurrentIndex(3)
    assert "Approximate mesh curve" in surface.analysis_result.text()
    assert surface.canvas._overlay is not None
    surface.analysis_mode.setCurrentIndex(4)
    assert "require two explicit" in surface.analysis_result.text()
    surface.tool_choice.setCurrentText("Calculus")
    surface.calculus_run.click()
    assert "requires z = f" in surface.calculus_result.toPlainText()
    assert not surface._busy
    surface.tool_choice.setCurrentText("View & quality")
    explicit = second.mesh
    surface.volume_z[0].setValue(-3)
    assert second.mesh is explicit and surface.rows[0].mesh is None
    surface.plot()
    _wait_until(lambda: not surface._busy)
    assert surface.rows[0].mesh.z_bounds == (-3, 5)
    saved = surface.capture()
    surface.restore(saved)
    assert surface.capture() == saved


def test_parametric_worker_scene_analysis_and_restore(window):
    from mathforge.engine.surfaces import ParametricMesh

    window.surface_nav.click()
    w = window.surface_workspace
    w.expression.setText("curve(a*cos(t),sin(t),t/2,0,4*pi)")
    second = w.add_row("param(u,v,u*v,-1,1,-1,1)")
    w.plot()
    _wait_until(lambda: not w._busy)
    assert isinstance(w.rows[0].mesh, ParametricMesh)
    assert isinstance(second.mesh, ParametricMesh)
    assert not w.rows[0].style.isEnabled()
    w.tool_choice.setCurrentText("Analyze")
    w.analysis_mode.setCurrentIndex(5)
    assert "Sampled length" in w.analysis_result.text()
    w.analysis_mode.setCurrentIndex(3)
    w.analysis_x.setValue(1)
    assert "1 sampled plane crossing" in w.analysis_result.text()
    assert w.canvas._overlay is not None
    w.analysis_source.setCurrentIndex(1)
    w.analysis_mode.setCurrentIndex(5)
    assert "Sampled area" in w.analysis_result.text()
    w.tool_choice.setCurrentText("Calculus")
    w.calculus_run.click()
    assert "requires z = f" in w.calculus_result.toPlainText()
    saved = w.capture()
    w.restore(saved)
    assert w.capture() == saved


def test_solution_steps_worker_preserves_answer_and_invalidates_on_edit(window):
    from mathforge.application.calculator import CalculationStatus

    window.calculus_nav.click()
    window.expression_input.setText("x^2*sin(x)")
    window.calculate_button.click()
    for _ in range(300):
        if not window._worker.busy:
            break
        QTest.qWait(30)
    assert window._result.status is CalculationStatus.EXACT
    result = window._result.text
    assert window.steps_button.isVisible()
    window.steps_button.click()
    for _ in range(300):
        if not window._worker.busy:
            break
        QTest.qWait(30)
    assert window.step_viewer.isVisible()
    assert window._result.text == result
    assert window._result.derivation.status == "complete"
    assert window.step_viewer.selector.count() > 2
    window.step_viewer.next.click()
    assert window.step_viewer.selector.currentIndex() == 1
    window.step_viewer.copy.click()
    assert "Product rule" in QApplication.clipboard().text()
    window.expression_input.setText("x")
    assert not window.step_viewer.isVisible()
    assert not window.steps_button.isVisible()


def test_numerical_root_steps_available_and_preserve_approximate_result(window):
    from mathforge.application.calculator import CalculationStatus

    window.advanced_nav.click()
    window.operation_choice.setCurrentText("Numerical root (bisection)")
    window.expression_input.setText("x^2-2")
    window.advanced_fields.lower.setText("0")
    window.advanced_fields.upper.setText("2")
    window.calculate_button.click()
    for _ in range(300):
        if not window._worker.busy:
            break
        QTest.qWait(30)
    assert window._result.status is CalculationStatus.APPROXIMATE
    assert window.steps_button.isVisible()
    before = window._result.text
    window.steps_button.click()
    for _ in range(300):
        if not window._worker.busy:
            break
        QTest.qWait(30)
    assert window.step_viewer.isVisible()
    assert window._result.derivation.status == "approximate"
    assert window._result.text == before
    assert window.step_viewer.selector.count() > 2


def test_rational_identity_steps_worker_keeps_original_domain(window):
    from mathforge.application.calculator import CalculationOperation as Op

    window.equations_nav.click()
    window.equation_fields.buttons[Op.SOLVE_RATIONAL].click()
    window.expression_input.setText("(x^2-1)/(x-1)=x+1")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    before = window._result.text
    assert before == "Union(Interval.open(-oo, 1), Interval.open(1, oo))"
    assert window.steps_button.isVisible()
    window.steps_button.click()
    _wait_until(lambda: not window._worker.busy)
    assert window.step_viewer.isVisible()
    assert window._result.text == before
    assert window._result.derivation.status == "complete"
    assert "identity_domain" in {step.rule for step in window._result.derivation.steps}
    window.step_viewer.selector.setCurrentIndex(window.step_viewer.selector.count() - 1)
    QApplication.processEvents()
    window.step_viewer.copy.click()
    assert "Collect excluded values" in QApplication.clipboard().text()
    window.expression_input.setText("x=1")
    assert not window.step_viewer.isVisible()


def test_calculator_angle_mode_second_keys_and_history(window):
    from mathforge.application.calculator import CalculationOperation as Op

    combo = window.angle_mode_choice
    combo.setCurrentIndex(combo.findData("deg"))
    window.expression_input.setText("sin(30)")
    assert window._capture_math_request().angle_mode == "deg"
    window.calculate_button.click()
    assert not combo.isEnabled()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "1/2"
    assert "DEG" in window.calculator_history.entries.item(0).text()
    combo.setCurrentIndex(combo.findData("grad"))
    assert window._result is None
    assert not window.copy_button.isEnabled()
    window.calculator_history.entries.setCurrentRow(0)
    window.calculator_history.restore_button.click()
    assert combo.currentData() == "deg"
    assert window.expression_input.text() == "sin(30)"
    window.expression_input.clear()
    tools = window.math_input_tools
    tools.second_button.setChecked(True)
    tools.buttons["sin"].click()
    assert window.expression_input.text() == "asin()"
    QTest.keyClicks(window.expression_input, "1/2")
    window.calculate_button.click()
    _wait_until(lambda: window.copy_button.isEnabled())
    assert window._result.text == "30"
    window.calculus_nav.click()
    assert not window.calculator_angle_controls.isVisible()
    window.expression_input.setText("sin(x)")
    request = window._capture_math_request()
    assert request.operation is Op.DERIVATIVE
    assert request.angle_mode == "rad"
    window.calculator_nav.click()
    assert combo.currentData() == "deg"
    assert window._result.text == "30"


def _calculator_result(window, expression, expected):
    window.expression_input.setText(expression)
    window.calculate_button.click()
    _wait_until(lambda: window._result is not None and not window._worker.busy)
    assert window._result.text == expected


def test_c2_ans_exact_history_and_invalid_input(window):
    from mathforge.application.calculator import CalculationStatus

    assert not window.memory_buttons["Ans"].isEnabled()
    window.expression_input.setText("Ans")
    window.calculate_button.click()
    assert "Ans is empty" in window._result.text
    _calculator_result(window, "1/3", "1/3")
    _calculator_result(window, "Ans*3", "1")
    stored = window._store.entries("history")[0]
    assert "ans" not in stored.request.expression.lower()
    _calculator_result(window, "Ans+4", "5")
    window.expression_input.setText("1/0")
    window.calculate_button.click()
    assert window._result.status == CalculationStatus.UNDEFINED
    _calculator_result(window, "Ans^2", "25")
    window._restore_entry(stored)
    assert "ans" not in window.expression_input.text().lower()
    window.calculate_button.click()
    _wait_until(lambda: window._result is not None)
    assert window._result.text == "1"


def test_c2_ans_angle_mode_and_workspace_isolation(window):
    _calculator_result(window, "sin(1)", "sin(1)")
    window.angle_mode_choice.setCurrentIndex(window.angle_mode_choice.findData("deg"))
    _calculator_result(window, "Ans", "sin(1)")
    window.calculus_nav.click()
    assert not window.calculator_memory_controls.isVisible()
    assert not window.calculator_display_controls.isVisible()
    window.calculator_nav.click()
    _calculator_result(window, "Ans-Ans", "0")


def test_c2_memory_exact_and_no_history_side_effects(window):
    buttons = window.memory_buttons
    assert not buttons["MR"].isEnabled()
    _calculator_result(window, "1/3", "1/3")
    buttons["MS"].click()
    assert window._memory == "1/3"
    _calculator_result(window, "1/6", "1/6")
    count = len(window._store.entries("history"))
    buttons["M+"].click()
    _wait_until(lambda: not window._worker.busy and not window._memory_pending)
    assert window._memory == "1/2"
    assert window._result.text == "1/6"
    assert window._answer == "1/6"
    assert len(window._store.entries("history")) == count
    buttons["M-"].click()
    _wait_until(lambda: not window._worker.busy and not window._memory_pending)
    assert window._memory == "1/3"
    window.expression_input.clear()
    buttons["MR"].click()
    assert window.expression_input.text() == "(1/3)"
    buttons["MC"].click()
    assert not buttons["MR"].isEnabled()


def test_c2_decimal_toggle_has_no_calculation_side_effects(window):
    _calculator_result(window, "sqrt(2)", "sqrt(2)")
    result = window._result
    count = len(window._store.entries("history"))
    window.decimal_toggle.click()
    assert window.result_title.text() == "Approximate decimal"
    assert window.result_output.toPlainText() == "1.41421356237"
    window.precision_choice.setCurrentIndex(window.precision_choice.findData(20))
    assert window.result_output.toPlainText() == "1.4142135623730950488"
    window.copy_button.click()
    assert QApplication.clipboard().text() == "1.4142135623730950488"
    assert window._result is result
    assert len(window._store.entries("history")) == count
    assert not window._worker.busy
    window.decimal_toggle.click()
    assert window.result_title.text() == "Exact result"
    assert window.result_output.toPlainText() == "sqrt(2)"
    _calculator_result(window, "Ans^2", "2")
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0


def _choose_calculator_mode(window, mode):
    window.calculator_mode_choice.setCurrentIndex(window.calculator_mode_choice.findData(mode))


def test_c3_complex_modes_decimal_and_memory(window):
    _calculator_result(window, "1/3", "1/3")
    window.memory_buttons["MS"].click()
    _choose_calculator_mode(window, "complex")
    assert not window.calculator_angle_controls.isVisible()
    assert window.math_input_tools.mode_keypads["complex"].isVisible()
    assert not window.memory_buttons["MR"].isEnabled()
    _calculator_result(window, "3+4i", "3 + 4*I")
    assert "Magnitude: 5" in window.result_note.text()
    window.memory_buttons["MS"].click()
    _calculator_result(window, "Ans+1", "4 + 4*I")
    window.memory_buttons["M-"].click()
    _wait_until(lambda: not window._worker.busy and not window._memory_pending)
    assert window._memory == "-1"
    _calculator_result(window, "sqrt(-2)", "sqrt(2)*I")
    window.decimal_toggle.click()
    assert "1.41421356237i" in window.result_output.toPlainText()
    assert "Principal argument" in window.result_note.text()
    window.precision_choice.setCurrentIndex(window.precision_choice.findData(20))
    assert "1.4142135623730950488i" in window.result_output.toPlainText()
    _choose_calculator_mode(window, "scientific")
    assert window._memory == "1/3" and window._answer == "1/3"
    assert window.expression_input.text() == "1/3"
    assert window.calculator_angle_controls.isVisible()


def test_c3_programmer_profile_history_and_keypad(window):
    _choose_calculator_mode(window, "programmer")
    window.word_size_choice.setCurrentIndex(window.word_size_choice.findData(8))
    assert not window.calculator_display_controls.isVisible()
    assert not window.calculator_angle_controls.isVisible()
    _calculator_result(window, "0xFF", "-1")
    window.memory_buttons["MS"].click()
    assert "HEX: 0xFF" in window.result_note.text()
    entry = window._store.entries("history")[0]
    window.signed_choice.setCurrentIndex(window.signed_choice.findData(False))
    assert not window.memory_buttons["MR"].isEnabled()
    _calculator_result(window, "0xFF", "255")
    _calculator_result(window, "Ans+1", "0")
    window.expression_input.clear()
    window.math_input_tools.mode_buttons["programmer"]["^"].click()
    assert window.expression_input.text() == "^"
    and_button = window.math_input_tools.mode_buttons["programmer"]["&"]
    assert and_button.text() == "&&"  # Qt escapes a literal ampersand.
    and_button.click()
    assert window.expression_input.text() == "^&"
    window._restore_entry(entry)
    assert window.word_size_choice.currentData() == 8 and window.signed_choice.currentData()
    assert window._memory == "-1"
    _calculator_result(window, window.expression_input.text(), "-1")
    window.resize(760, 480)
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
    window.calculus_nav.click()
    assert not window.calculator_mode_controls.isVisible()
    window.calculator_nav.click()
    assert window._result.text == "-1"


def test_long_solution_step_tokens_do_not_expand_compact_workspace(window):
    from mathforge.engine.steps.models import Derivation, Step

    window.calculus_nav.click()
    window.resize(760, 480)
    value = "1234567890" * 40
    explanation = f"Verified exact value: {value}"
    note = f"Result: {value}"
    window.step_viewer.show_derivation(
        Derivation("complete", (Step("exact", "Exact value", explanation, "x^2", value),), note)
    )
    QApplication.processEvents()
    assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
    assert window.step_viewer.explanation.text().replace("\u200b", "") == explanation
    assert window.step_viewer.note.text().replace("\u200b", "") == note
    window.step_viewer.copy.click()
    assert explanation in QApplication.clipboard().text()
    assert note in QApplication.clipboard().text()
    assert "\u200b" not in QApplication.clipboard().text()


@pytest.mark.parametrize("point_size", [18, 22])
def test_compact_workbench_reflows_with_large_font_metrics(app, point_size):
    from PySide6.QtGui import QFont

    from mathforge.application.calculator import CalculationOperation as Op
    from mathforge.engine.steps.models import Derivation, Step
    from mathforge.ui.flow_layout import FlowLayout

    original = app.font()
    app.setFont(QFont("DejaVu Sans", point_size))
    widget = MainWindow()
    try:
        widget.show()
        widget.resize(760, 480)

        def assert_fit():
            # A workspace switch queues several nested Qt layout requests.
            QTest.qWait(50)
            assert widget.workspace_scroll.horizontalScrollBar().maximum() == 0
            for flow in widget.workspace_scroll.widget().findChildren(FlowLayout):
                items = [
                    flow.itemAt(i)
                    for i in range(flow.count())
                    if flow.itemAt(i).widget().isVisible()
                ]
                for i, item in enumerate(items):
                    assert flow.parentWidget().rect().contains(item.geometry())
                    if not flow.geometry().isEmpty():
                        assert flow.geometry().contains(item.geometry())
                    assert all(
                        not item.geometry().intersects(other.geometry()) for other in items[i + 1 :]
                    )

        assert_fit()
        for mode in ("complex", "programmer", "scientific"):
            _choose_calculator_mode(widget, mode)
            assert_fit()
        widget.algebra_nav.click()
        widget.algebra_fields.buttons[Op.SUBSTITUTE].click()
        assert_fit()
        widget.calculus_nav.click()
        widget.calculus_fields.buttons[Op.LIMIT].click()
        widget.step_viewer.show_derivation(
            Derivation(
                "complete",
                (Step("exact", "Exact result", "Value: " + "1234567890" * 40, "x^2", "x^2"),),
            )
        )
        assert_fit()
        widget.matrices_nav.click()
        widget.matrix_picker.buttons[Op.MATRIX_POWER].click()
        assert_fit()
        widget.advanced_nav.click()
        widget.advanced_fields.buttons[Op.VECTOR_PROJECT].click()
        assert_fit()
        widget.equations_nav.click()
        assert_fit()
    finally:
        widget.close()
        app.setFont(original)
        app.processEvents()
