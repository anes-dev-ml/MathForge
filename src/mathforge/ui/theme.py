"""Shared visual design; widgets refer to styles by object name."""

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

COLORS = {
    "background": "#10141E",
    "panel": "#171D29",
    "input": "#1C2230",
    "border": "#303747",
    "accent": "#A5A6FF",
    "selected": "#292D49",
    "text": "#E9EDF7",
    "muted": "#A0AABD",
    "success": "#6ED6A0",
    "error": "#FF818B",
}


def apply_theme(app: QApplication) -> None:
    """Use a consistent Qt style and palette, then apply shared widget styles."""
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))

    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: "background",
        QPalette.ColorRole.WindowText: "text",
        QPalette.ColorRole.Base: "input",
        QPalette.ColorRole.AlternateBase: "panel",
        QPalette.ColorRole.Text: "text",
        QPalette.ColorRole.Button: "panel",
        QPalette.ColorRole.ButtonText: "text",
        QPalette.ColorRole.Highlight: "accent",
        QPalette.ColorRole.HighlightedText: "background",
        QPalette.ColorRole.PlaceholderText: "muted",
        QPalette.ColorRole.ToolTipBase: "panel",
        QPalette.ColorRole.ToolTipText: "text",
    }
    for role, color_name in roles.items():
        palette.setColor(role, QColor(COLORS[color_name]))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet())


def stylesheet() -> str:
    """Build all QSS from one palette so future pages remain consistent."""
    return f"""
    QMainWindow, QWidget#workspace {{
        background: {COLORS["background"]};
        color: {COLORS["text"]};
    }}
    QFrame#sidebar {{
        background: {COLORS["panel"]};
        border-right: 1px solid {COLORS["border"]};
    }}
    QLabel#brand {{
        color: {COLORS["accent"]};
        font-size: 22px;
        font-weight: 700;
    }}
    QLabel#pageTitle {{
        font-size: 28px;
        font-weight: 700;
    }}
    QLabel#muted {{
        color: {COLORS["muted"]};
    }}
    QPushButton#navigationButton {{
        text-align: left;
        background: transparent;
        border: 1px solid transparent;
        padding: 12px;
    }}
    QPushButton#navigationButton:checked {{

        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
        border-radius: 8px;
        padding: 12px;
        font-weight: 600;
    }}
    QFrame#card {{
        background: {COLORS["panel"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 12px;
    }}
    QLabel#fieldLabel {{
        font-weight: 600;
        color: {COLORS["text"]};
    }}
    QLineEdit {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 12px;
        font-size: 18px;
        selection-background-color: {COLORS["accent"]};
        selection-color: {COLORS["background"]};
    }}
    QLineEdit:focus, QPushButton:focus {{
        border: 1px solid {COLORS["accent"]};
    }}
    QPushButton {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 10px 16px;
    }}
    QPushButton:hover {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
    }}
    QPushButton:disabled {{
        color: {COLORS["muted"]};
    }}
    QPushButton#primaryButton {{
        background: {COLORS["accent"]};
        color: {COLORS["background"]};
        font-weight: 600;
    }}
    QPushButton#primaryButton:hover {{
        background: #BFC0FF;
    }}
    QPushButton#primaryButton:focus {{
        border: 2px solid {COLORS["text"]};
        padding: 9px 15px;
    }}
    QPushButton#primaryButton:disabled {{
        background: {COLORS["selected"]};
        color: {COLORS["muted"]};
    }}
    QLineEdit#graphFunctionInput {{
        padding: 7px 10px;
        font-size: 15px;
    }}
    QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        min-height: 32px;
        padding: 4px 12px;
    }}
    QScrollArea#workspaceScroll {{
        border: none;
        background: {COLORS["background"]};
    }}
    QScrollArea#mathView {{
        background: {COLORS["input"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
    }}
    QScrollArea#mathView QWidget {{
        background: {COLORS["input"]};
    }}
    QPlainTextEdit#resultOutput, QPlainTextEdit#libraryDetails {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 10px;
        selection-background-color: {COLORS["accent"]};
        selection-color: {COLORS["background"]};
    }}
    QPlainTextEdit#resultOutput:focus {{
        border: 1px solid {COLORS["accent"]};
    }}
    QTabWidget::pane {{
        background: {COLORS["panel"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
    }}
    QTabBar::tab {{
        background: {COLORS["input"]};
        color: {COLORS["muted"]};
        padding: 10px 16px;
        margin-right: 4px;
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
    }}
    QTabBar::tab:selected {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
        font-weight: 600;
    }}
    QTableWidget#libraryTable {{
        border: 1px solid {COLORS["border"]};
        gridline-color: {COLORS["border"]};
        background: {COLORS["input"]};
        alternate-background-color: {COLORS["panel"]};
    }}
    QHeaderView::section {{
        background: {COLORS["selected"]};
        color: {COLORS["text"]};
        border: none;
        padding: 6px;
    }}
    QStatusBar {{
        background: {COLORS["panel"]};
        border-top: 1px solid {COLORS["border"]};
        color: {COLORS["muted"]};
    }}
    """
