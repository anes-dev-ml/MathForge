"""Compact, renderer-independent inspection of already computed graph landmarks."""

from itertools import combinations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QLabel, QLineEdit


class GraphAnalysisPanel(QFrame):
    filters_changed = Signal()
    selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("graphAnalysisPanel")
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.scope = self._combo("Analysis expression or pair", 12)
        self.scope.addItem("All expressions", "")
        self.kind = self._combo("Analysis landmark type", 9)
        for label, value in (
            ("All types", ""),
            ("Roots", "root"),
            ("Intersections", "intersection"),
            ("Minima", "minimum"),
            ("Maxima", "maximum"),
        ):
            self.kind.addItem(label, value)
        self.precision = self._combo("Analysis precision", 8)
        for label, value in (
            ("All precision", ""),
            ("Exact", "exact"),
            ("Estimates", "approximate"),
        ):
            self.precision.addItem(label, value)
        self.landmarks = self._combo("Analyzed graph landmarks", 16)
        self.detail = QLineEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Selected landmark details")
        self.detail.setPlaceholderText("Select a result to inspect its coordinates")
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)

        layout.addWidget(self.scope, 0, 0)
        layout.addWidget(self.kind, 0, 1)
        layout.addWidget(self.precision, 0, 2)
        layout.addWidget(self.landmarks, 1, 0, 1, 3)
        layout.addWidget(self.detail, 2, 0, 1, 3)
        layout.addWidget(self.status, 3, 0, 1, 3)
        layout.setColumnStretch(0, 2)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 1)
        self.landmarks.hide()
        self.detail.hide()
        self._sources = ()
        for widget in (self.scope, self.kind, self.precision):
            widget.currentIndexChanged.connect(self.filters_changed)
        self.landmarks.currentIndexChanged.connect(self.selected)

    @staticmethod
    def _combo(name, minimum):
        combo = QComboBox()
        combo.setAccessibleName(name)
        combo.setMinimumContentsLength(minimum)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        return combo

    def set_sources(self, rows):
        """Rows carry stable keys, display numbers, and short source descriptions."""
        rows = tuple(rows)
        if self._sources == rows:
            return
        self._sources = rows
        previous = self.scope.currentData()
        with QSignalBlocker(self.scope):
            self.scope.clear()
            self.scope.addItem("All expressions", "")
            for key, number, expression in rows:
                self.scope.addItem(f"f{number}: {expression[:24]}", str(key))
            for (a, an, _), (b, bn, _) in combinations(rows, 2):
                self.scope.addItem(f"f{an} ∩ f{bn}", f"{a},{b}")
            self.scope.setCurrentIndex(max(0, self.scope.findData(previous)))

    def filtered(self, points, keys):
        scope = self.scope.currentData()
        wanted = tuple(int(key) for key in scope.split(",")) if scope else ()
        kind, precision = self.kind.currentData(), self.precision.currentData()
        return tuple(
            (point, label)
            for point, label in points
            if (not kind or point.kind == kind)
            and (not precision or point.approximate == (precision == "approximate"))
            and (not wanted or all(key in tuple(keys[row] for row in point.rows) for key in wanted))
        )

    def reset_filters(self):
        for combo in (self.scope, self.kind, self.precision):
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)

    def replace_points(self, points, selected_index):
        with QSignalBlocker(self.landmarks):
            self.landmarks.clear()
            if points:
                self.landmarks.addItem(f"{len(points)} landmarks · select to inspect")
                for _, label in points:
                    self.landmarks.addItem(label)
                self.landmarks.setCurrentIndex(selected_index + 1)
        self.landmarks.setVisible(bool(points))
        self.detail.setVisible(bool(points))
        self.show_details(selected_index + 1)

    def show_details(self, index):
        label = self.landmarks.itemText(index) if index > 0 else ""
        self.landmarks.setToolTip(label)
        self.detail.setText(label)
        self.detail.setToolTip(label)

    def show_status(self, count, total, *, partial=False, pending=False, note="", error=""):
        if error:
            text = f"Analysis unavailable: {error}"
            if total:
                text += f" · showing {count} of {total} previously known landmarks"
        elif pending:
            text = f"{count} of {total} known landmarks · updating analysis…"
        elif total:
            text = f"{count} of {total} landmarks in the analyzed x range"
            if not count:
                text += " · no matching results"
        else:
            text = "No isolated landmarks found in this x range"
        if partial:
            text += " · partial analysis (some results may be missing)"
        self.status.setText(text)
        self.status.setToolTip(note)
