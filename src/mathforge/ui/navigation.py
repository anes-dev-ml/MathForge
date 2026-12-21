"""Workspace navigation: a rail opens sessions, tabs switch between open sessions."""

from pathlib import Path

from PySide6.QtCore import QObject, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QTabBar, QVBoxLayout

WORKSPACE_LABELS = {
    "calculator": ("Calculator", "Calc"),
    "algebra": ("Algebra", "Alg"),
    "calculus": ("Calculus", "∫"),
    "equations": ("Equations", "Eq"),
    "linear algebra": ("Linear algebra", "Mat"),
    "graphing": ("Graphing", "Plot"),
    "surface": ("3D graphing", "3D"),
    "advanced": ("Advanced", "Adv"),
    "library": ("Library", "Lib"),
}


class WorkspaceNavigation(QObject):
    requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.layout = QVBoxLayout(self.sidebar)
        self.layout.setContentsMargins(12, 16, 12, 16)
        self.layout.setSpacing(4)
        self.brand = QLabel("MathForge")
        self.brand.setObjectName("brand")
        self.brand.setMinimumWidth(0)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        self.brand_icon = QLabel()
        icon_path = Path(__file__).resolve().parents[1] / "assets" / "mathforge.ico"
        self.brand_icon.setPixmap(QIcon(str(icon_path)).pixmap(32, 32))
        self.brand_icon.setAccessibleName("MathForge")
        brand_row.addWidget(self.brand_icon)
        brand_row.addWidget(self.brand, 1)
        self.layout.addLayout(brand_row)
        self.toggle = QPushButton("Collapse sidebar")
        self.toggle.setObjectName("railToggle")
        self.toggle.setAccessibleName("Collapse sidebar")
        self.toggle.clicked.connect(self._toggle)
        self.layout.addWidget(self.toggle)
        self.buttons = {}
        for key, (label, _) in WORKSPACE_LABELS.items():
            if key == "library":
                self.layout.addStretch()
            button = QPushButton(label)
            button.setObjectName("navigationButton")
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, name=key: self.requested.emit(name))
            self.layout.addWidget(button)
            self.buttons[key] = button

        self.tabs = QTabBar()
        self.tabs.setObjectName("workspaceTabs")
        self.tabs.setAccessibleName("Open workspaces")
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setDrawBase(False)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._manual_collapsed = False
        self._compact = False
        self._apply_rail()

    def _tab_changed(self, index: int) -> None:
        if index >= 0:
            self.requested.emit(self.tabs.tabData(index))

    def focus_workspace(self, name: str) -> None:
        with QSignalBlocker(self.tabs):
            index = next((i for i in range(self.tabs.count()) if self.tabs.tabData(i) == name), -1)
            if index < 0:
                index = self.tabs.addTab(WORKSPACE_LABELS[name][0])
                self.tabs.setTabData(index, name)
            self.tabs.setCurrentIndex(index)
        for key, button in self.buttons.items():
            button.setChecked(key == name)

    def set_busy(self, busy: bool) -> None:
        self.tabs.setEnabled(not busy)
        for button in self.buttons.values():
            button.setEnabled(not busy)

    def cycle(self, offset: int) -> None:
        if self.tabs.isEnabled() and self.tabs.count() > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + offset) % self.tabs.count())

    def resize_for_window(self, width: int) -> None:
        compact = width < 1000
        if compact != self._compact:
            self._compact = compact
            self._apply_rail()

    def _toggle(self) -> None:
        self._manual_collapsed = not self._manual_collapsed
        self._apply_rail()

    def _apply_rail(self) -> None:
        collapsed = self._compact or self._manual_collapsed
        self.sidebar.setFixedWidth(76 if collapsed else 208)
        self.layout.setContentsMargins(6 if collapsed else 12, 16, 6 if collapsed else 12, 12)
        self.brand.setVisible(not collapsed)
        self.brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toggle.setText("›" if collapsed else "‹  Collapse sidebar")
        self.toggle.setAccessibleName("Expand sidebar" if collapsed else "Collapse sidebar")
        self.toggle.setToolTip("Expand sidebar" if collapsed else "Collapse sidebar")
        # At compact widths the rail is forced closed, so don't offer a no-op toggle.
        self.toggle.setVisible(not self._compact)
        for key, button in self.buttons.items():
            label, short = WORKSPACE_LABELS[key]
            button.setText(short if collapsed else label)
