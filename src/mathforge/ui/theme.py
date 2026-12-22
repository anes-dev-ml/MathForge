"""Shared visual design; widgets refer to styles by object name."""

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

COLORS = {
    "background": "#101218",
    "panel": "#1B202A",
    "sidebar": "#171A22",
    "focus": "#F4CE80",
    "ink": "#15171E",
    "input": "#232936",
    "border": "#373E4D",
    "accent": "#D4B16A",
    "selected": "#352E23",
    "text": "#F2F3F7",
    "muted": "#AAB3C2",
    "success": "#6ED6A0",
    "warning": "#F5BE76",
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
        background: {COLORS["sidebar"]};
        border-right: 1px solid {COLORS["border"]};
    }}
    QLabel#brand {{
        color: {COLORS["accent"]};
        font-size: 22px;
        font-weight: 700;
    }}
    QLabel#pageTitle {{
        font-size: 24px;
        font-weight: 700;
    }}
    QLabel#decimalPreview {{
        color: {COLORS["muted"]};
        font-size: 14px;
    }}
    QLabel#muted {{
        color: {COLORS["muted"]};
    }}
    QPushButton#navigationButton {{
        text-align: left;
        background: transparent;
        border: 1px solid transparent;
        padding: 9px 6px;
    }}
    QPushButton#navigationButton:checked {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
        border-radius: 8px;
        padding: 9px 6px;
        font-weight: 600;
    }}
    QPushButton#graphSmallButton {{
        padding: 5px 8px;
    }}
    QPushButton#mathKey {{
        padding: 5px 8px;
        min-height: 22px;
    }}
    QWidget#calculatorKeypad QPushButton#mathKey {{
        min-height: 28px;
        font-size: 15px;
        font-weight: 500;
    }}
    QWidget#calculatorKeypad QPushButton#mathKey[keyRole="number"] {{
        background: {COLORS["input"]};
    }}
    QWidget#calculatorKeypad QPushButton#mathKey[keyRole="operator"] {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
    }}
    QWidget#calculatorKeypad QPushButton#mathKey:hover {{
        background: {COLORS["selected"]};
        color: {COLORS["focus"]};
    }}
    QPushButton#calculatorSecondKey:checked {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
        border-color: {COLORS["accent"]};
    }}
    QLabel#calculatorSectionTitle {{
        font-size: 15px;
        font-weight: 600;
    }}
    QListWidget#calculatorHistory {{
        background: {COLORS["input"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 1px;
    }}
    QListWidget#calculatorHistory::item {{
        padding: 5px 8px;
        border-bottom: 1px solid {COLORS["border"]};
    }}
    QListWidget#calculatorHistory::item:selected {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
    }}
    QLabel#algebraDomain {{
        color: {COLORS["accent"]};
        font-weight: 500;
    }}
    QPushButton#algebraOperation {{
        padding: 7px 8px;
        min-height: 25px;
        font-weight: 500;
    }}
    QPushButton#algebraOperation:checked {{
        background: {COLORS["selected"]};
        color: {COLORS["accent"]};
        border-color: {COLORS["accent"]};
    }}
    QPushButton#mathQuickKey, QPushButton#resultPresentation {{
        padding: 5px 9px;
        min-height: 20px;
        font-size: 13px;
    }}
    QPushButton#keypadToggle {{
        padding: 4px 8px;
        color: {COLORS["muted"]};
    }}
    QPushButton#railToggle {{
        background: transparent;
        color: {COLORS["muted"]};
        padding: 6px;
        border: 1px solid transparent;
    }}
    QPushButton#railToggle:focus, QPushButton#navigationButton:focus {{
        border: 1px solid {COLORS["focus"]};
    }}
    QTabBar#workspaceTabs {{
        background: {COLORS["sidebar"]};
        padding: 6px 8px 0 8px;
    }}
    QTabBar#workspaceTabs::tab {{
        min-height: 22px;
        border: 1px solid {COLORS["border"]};
        padding: 7px 13px;
    }}
    QTabBar#workspaceTabs::tab:selected {{
        border-bottom: 2px solid {COLORS["accent"]};
    }}
    QTabBar#workspaceTabs::tab:focus {{
        border: 1px solid {COLORS["focus"]};
    }}
    QFrame#card {{
        background: {COLORS["panel"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 12px;
    }}
    QFrame#matrixEditor {{
        background: {COLORS["panel"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 10px;
    }}
    QTableWidget#matrixInput, QTableWidget#matrixResult {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        gridline-color: {COLORS["border"]};
        selection-background-color: {COLORS["selected"]};
        selection-color: {COLORS["accent"]};
        font-size: 16px;
    }}
    QTableWidget#matrixInput QHeaderView::section,
    QTableWidget#matrixResult QHeaderView::section {{
        background: {COLORS["sidebar"]};
        color: {COLORS["muted"]};
        border: 1px solid {COLORS["border"]};
        padding: 3px;
    }}
    QLabel#matrixCompatibility {{
        color: {COLORS["muted"]};
    }}
    QLabel#matrixCompatibility[compatible="false"] {{
        color: {COLORS["accent"]};
        font-weight: 600;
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
    QLineEdit#matrixCellEditor {{
        padding: 2px 6px;
        font-size: 16px;
        border-radius: 4px;
        border: 1px solid {COLORS["border"]};
    }}
    QLineEdit#matrixCellEditor:focus {{
        border: 1px solid {COLORS["focus"]};
    }}
    QLineEdit:focus, QPushButton:focus {{
        border: 1px solid {COLORS["focus"]};
    }}
    QPushButton {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 8px 12px;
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
        color: {COLORS["ink"]};
        font-weight: 600;
    }}
    QPushButton#primaryButton:hover {{
        background: {COLORS["focus"]};
    }}
    QPushButton#primaryButton:focus {{
        border: 2px solid {COLORS["text"]};
        padding: 7px 11px;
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
    QFrame#graphCalculusPanel QLineEdit, QFrame#graphAnalysisPanel QLineEdit {{
        padding: 5px 8px;
        font-size: 13px;
    }}
    QFrame#graphCalculusPanel QComboBox, QFrame#graphCalculusPanel QSpinBox,
    QFrame#graphAnalysisPanel QComboBox {{
        min-height: 20px;
        padding: 3px 8px;
        font-size: 13px;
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
    QPlainTextEdit#resultOutput, QPlainTextEdit#libraryDetails, QPlainTextEdit#systemInput,
    QPlainTextEdit#stepText {{
        background: {COLORS["input"]};
        color: {COLORS["text"]};
        border: 1px solid {COLORS["border"]};
        border-radius: 8px;
        padding: 10px;
        selection-background-color: {COLORS["accent"]};
        selection-color: {COLORS["background"]};
    }}
    QPlainTextEdit#systemInput {{
        font-size: 16px;
    }}
    QPlainTextEdit#resultOutput:focus, QPlainTextEdit#systemInput:focus {{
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
        padding: 8px 12px;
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
