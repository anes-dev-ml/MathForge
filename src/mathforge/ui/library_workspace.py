"""Browse local history, favorites, saved presets and preferences."""

from dataclasses import replace
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from mathforge.storage.local_store import (
    WORKSPACES,
    Entry,
    LocalStore,
    Preferences,
    StorageError,
    request_summary,
)


class LibraryWorkspace(QWidget):
    restore_requested = Signal(object)
    preferences_changed = Signal(object)

    def __init__(self, store: LocalStore, preferences: Preferences, warning: str = "") -> None:
        super().__init__()
        self.setObjectName("workspace")
        self.store = store
        self.preferences = preferences
        self._entries: list[Entry] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 16, 36, 16)
        layout.setSpacing(12)
        title = QLabel("Local library")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.warning = QLabel(warning)
        self.warning.setTextFormat(Qt.TextFormat.PlainText)
        self.warning.setWordWrap(True)
        self.warning.setObjectName("muted")
        self.warning.setVisible(bool(warning))
        layout.addWidget(self.warning)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_entries(), "History and presets")
        self.tabs.addTab(self._build_preferences(), "Preferences")
        layout.addWidget(self.tabs, 1)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setObjectName("muted")
        layout.addWidget(self.message)
        self.refresh()

    def _build_entries(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        filters = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("History", "history")
        self.mode.addItem("Favorites", "favorites")
        self.mode.addItem("Saved presets", "preset")
        self.mode.setAccessibleName("Library category")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search inputs, results or names")
        self.search.setAccessibleName("Search library")
        self.search.setMaxLength(512)
        filters.addWidget(self.mode)
        filters.addWidget(self.search, 1)
        layout.addLayout(filters)
        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName("Saved calculations")
        self.table.setObjectName("libraryTable")
        self.table.setHorizontalHeaderLabels(["Date", "Operation / name", "Input", "Result"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMinimumHeight(180)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.restore_button = QPushButton("Restore inputs")
        self.restore_button.setObjectName("primaryButton")
        self.favorite_button = QPushButton("Favorite")
        self.delete_button = QPushButton("Delete")
        self.clear_button = QPushButton("Clear history")
        for button in (
            self.restore_button,
            self.favorite_button,
            self.delete_button,
            self.clear_button,
        ):
            actions.addWidget(button)
        layout.addLayout(actions)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setObjectName("libraryDetails")
        self.detail.setAccessibleName("Saved item details")
        self.detail.setPlaceholderText("Select a saved item to inspect it.")
        self.detail.setFixedHeight(110)
        layout.addWidget(self.detail)
        self.copy_button = QPushButton("Copy saved result")
        layout.addWidget(self.copy_button)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self._populate)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._restore())
        self.restore_button.clicked.connect(self._restore)
        self.favorite_button.clicked.connect(self._favorite)
        self.delete_button.clicked.connect(self._delete)
        self.clear_button.clicked.connect(self._clear)
        self.copy_button.clicked.connect(self._copy)
        return page

    def _build_preferences(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        card = QFrame()
        card.setObjectName("card")
        fields = QVBoxLayout(card)
        self.history_enabled = QCheckBox("Record successful calculations automatically")
        self.history_enabled.setChecked(self.preferences.record_history)
        fields.addWidget(self.history_enabled)
        self.remember_size = QCheckBox("Remember window size")
        self.remember_size.setChecked(self.preferences.remember_size)
        fields.addWidget(self.remember_size)
        fields.addWidget(QLabel("Startup workspace"))
        self.startup = QComboBox()
        for workspace in WORKSPACES:
            self.startup.addItem(workspace.capitalize(), workspace)
        self.startup.setCurrentIndex(self.startup.findData(self.preferences.startup_workspace))
        fields.addWidget(self.startup)
        self.save_preferences_button = QPushButton("Save preferences")
        self.save_preferences_button.setObjectName("primaryButton")
        self.save_preferences_button.clicked.connect(self._save_preferences)
        fields.addWidget(self.save_preferences_button)
        layout.addWidget(card)
        path = QLabel(
            "Database: " + self.store.path
            if self.store.path != ":memory:"
            else "Database: session memory (not saved after closing)"
        )
        path.setTextFormat(Qt.TextFormat.PlainText)
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path.setWordWrap(True)
        path.setObjectName("muted")
        layout.addWidget(path)
        privacy = QLabel(
            "Local only. Disabling history stops future automatic recording; "
            "existing entries remain until deleted."
        )
        privacy.setWordWrap(True)
        privacy.setObjectName("muted")
        layout.addWidget(privacy)
        layout.addStretch()
        return page

    def refresh(self, *_args) -> None:
        mode = self.mode.currentData()
        try:
            self._entries = self.store.entries(
                "preset" if mode == "preset" else "history", favorites_only=mode == "favorites"
            )
            self.message.setText(f"{len(self._entries)} saved items.")
        except StorageError as error:
            self._entries = []
            self.message.setText(str(error))
        self._populate()

    def _populate(self, *_args) -> None:
        query = self.search.text().strip().casefold()
        self._visible = [
            entry
            for entry in self._entries
            if not query
            or query
            in " ".join(
                (
                    entry.title,
                    entry.request.operation.value,
                    request_summary(entry.request),
                    entry.result,
                    entry.note,
                )
            ).casefold()
        ]
        self.table.clearContents()
        self.table.setRowCount(len(self._visible))
        for row, entry in enumerate(self._visible):
            try:
                date = (
                    datetime.fromisoformat(entry.created_at).astimezone().strftime("%Y-%m-%d %H:%M")
                )
            except (ValueError, TypeError):
                date = "Unknown"
            title = entry.title or entry.request.operation.value.replace("_", " ").capitalize()
            if entry.favorite:
                title = "★ " + title
            values = (
                date,
                title,
                request_summary(entry.request).replace("\n", " · "),
                entry.result.replace("\n", " ") or "Preset",
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                self.table.setItem(row, col, item)
        self.table.clearSelection()
        self._selection_changed()

    def _selected(self) -> Entry | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        index = rows[0].row()
        return self._visible[index] if 0 <= index < len(self._visible) else None

    def _selection_changed(self) -> None:
        entry = self._selected()
        self.restore_button.setEnabled(entry is not None)
        self.delete_button.setEnabled(entry is not None)
        self.favorite_button.setEnabled(entry is not None and entry.kind == "history")
        self.clear_button.setEnabled(
            self.mode.currentData() == "history"
            and any(not item.favorite for item in self._entries)
        )
        self.copy_button.setEnabled(entry is not None and bool(entry.result))
        self.favorite_button.setText("Unfavorite" if entry and entry.favorite else "Favorite")
        self.favorite_button.setToolTip(
            "Unfavoriting an old item makes it eligible for history pruning."
            if entry and entry.favorite
            else "Keep this calculation beyond normal history retention."
        )
        if entry is None:
            self.detail.clear()
        else:
            content = request_summary(entry.request)
            if entry.result:
                content += f"\n\n{entry.status.capitalize()}: {entry.result}"
                if entry.note:
                    content += f"\n{entry.note}"
            self.detail.setPlainText(content)

    def _restore(self) -> None:
        if entry := self._selected():
            self.restore_requested.emit(entry)

    def _favorite(self) -> None:
        if entry := self._selected():
            try:
                self.store.set_favorite(entry.id, not entry.favorite)
                self.refresh()
            except StorageError as error:
                self.message.setText(str(error))

    def _delete(self) -> None:
        if (entry := self._selected()) and QMessageBox.question(
            self,
            "Delete saved item",
            "Delete this saved item from local storage?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            try:
                self.store.delete(entry.id)
                self.refresh()
            except StorageError as error:
                self.message.setText(str(error))

    def _clear(self) -> None:
        if (
            QMessageBox.question(
                self,
                "Clear history",
                "Delete all non-favorite history? Favorites and presets remain.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            try:
                self.store.clear_history()
                self.refresh()
            except StorageError as error:
                self.message.setText(str(error))

    def _copy(self) -> None:
        if (entry := self._selected()) and entry.result:
            QApplication.clipboard().setText(entry.result)
            self.message.setText("Saved result copied.")

    def _save_preferences(self) -> None:
        updated = replace(
            self.preferences,
            record_history=self.history_enabled.isChecked(),
            remember_size=self.remember_size.isChecked(),
            startup_workspace=self.startup.currentData(),
        )
        try:
            self.store.save_preferences(updated)
        except StorageError as error:
            self.message.setText(str(error))
            return
        self.preferences = updated
        self.preferences_changed.emit(updated)
        self.message.setText("Preferences saved.")
