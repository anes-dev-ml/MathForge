"""Presentation and fallback behavior shared by all solution-step workspaces."""

from PySide6.QtGui import QPixmap
from sympy import Matrix, Symbol

from mathforge.engine.steps.models import Builder, Derivation
from mathforge.ui.step_viewer import StepViewer


def test_matrix_text_is_readable_and_preserves_both_matrices():
    builder = Builder()
    builder.add(
        "swap",
        "Swap rows",
        "Swap the rows.",
        Matrix([[1, 2], [3, 4]]),
        Matrix([[3, 4], [1, 2]]),
        relation=r"\longrightarrow",
    )
    lines = builder.steps[0].text.splitlines()
    assert len(lines) == 3
    assert lines[1].count("→") == 1
    assert "1" in lines[0] and "3" in lines[0]
    assert "3" in lines[2] and "1" in lines[2]


def test_formula_view_and_selectable_fallback(app, monkeypatch):
    builder = Builder()
    builder.add("one", "Expression", "The first formula.", Symbol("x"), 2)
    builder.add("two", "Matrix", "A matrix.", Symbol("A"), Matrix([[1, 2], [3, 4]]))
    pixmap = QPixmap(30, 25)
    pixmap.fill()
    monkeypatch.setattr(
        "mathforge.ui.step_viewer.render_math",
        lambda formula: None if "matrix" in formula else pixmap,
    )
    viewer = StepViewer()
    viewer.show_derivation(Derivation("complete", tuple(builder.steps)))
    app.processEvents()
    assert viewer.formula.isVisible()
    assert not viewer.text.isVisible()
    assert viewer.text_toggle.isVisible()
    viewer.text_toggle.click()
    assert viewer.text.isVisible()
    viewer.text_toggle.click()
    assert not viewer.text.isVisible()

    viewer.next.click()
    app.processEvents()
    assert not viewer.formula.isVisible()
    assert viewer.text.isVisible()
    assert not viewer.text_toggle.isVisible()
    assert viewer.text.font().pointSize() == 12
    assert viewer.text.lineWrapMode() == viewer.text.LineWrapMode.NoWrap
    assert viewer.text.height() >= viewer.text.fontMetrics().lineSpacing() * 3
    viewer.previous.click()
    assert viewer.formula.isVisible()
    assert not viewer.text.isVisible()
    viewer.close()


def test_wide_rendered_formula_can_scroll_at_narrow_window_width(app, monkeypatch):
    builder = Builder()
    builder.add("wide", "Wide formula", "Read the full formula.", Symbol("x"), 2)
    pixmap = QPixmap(500, 25)
    pixmap.fill()
    monkeypatch.setattr("mathforge.ui.step_viewer.render_math", lambda formula: pixmap)
    viewer = StepViewer()
    viewer.resize(450, 240)
    viewer.show_derivation(Derivation("complete", tuple(builder.steps)))
    app.processEvents()
    assert viewer.formula_scroll.horizontalScrollBar().maximum() > 0
    assert viewer.formula.minimumWidth() >= 500
    viewer.close()
