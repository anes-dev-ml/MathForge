"""Bounded parameter playback configuration; values use integer tenths."""

from dataclasses import dataclass, field

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
)


@dataclass(frozen=True, slots=True)
class AnimationSettings:
    minimum: int = -100
    maximum: int = 100
    step: int = 5
    delay: int = 200
    mode: str = "Ping-pong"

    def __post_init__(self):
        if not -10000 <= self.minimum < self.maximum <= 10000:
            raise ValueError("Choose increasing bounds between -1000 and 1000.")
        if not 1 <= self.step <= self.maximum - self.minimum:
            raise ValueError("Step must be positive and no larger than the range.")
        if not 50 <= self.delay <= 2000 or self.mode not in ("Once", "Loop", "Ping-pong"):
            raise ValueError("Invalid playback settings.")

    def advance(self, value: int, direction: int) -> tuple[int, int] | None:
        """Visit both endpoints, without overshooting or repeating a boundary."""
        if direction > 0 and value >= self.maximum:
            if self.mode == "Once":
                return None
            if self.mode == "Loop":
                return self.minimum, 1
            direction = -1
        elif direction < 0 and value <= self.minimum:
            direction = 1
        return max(self.minimum, min(self.maximum, value + direction * self.step)), direction


@dataclass(slots=True)
class ParameterState:
    """One independent set of coefficient values and animation settings."""

    values: dict[str, int] = field(default_factory=lambda: {"a": 10, "b": 10, "c": 0})
    settings: dict[str, AnimationSettings] = field(
        default_factory=lambda: {name: AnimationSettings() for name in "abc"}
    )

    def copy(self):
        return ParameterState(self.values.copy(), self.settings.copy())


class AnimationDialog(QDialog):
    def __init__(self, name, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Parameter {name} · Playback settings")
        layout = QFormLayout(self)
        self.minimum = self._decimal(settings.minimum, -1000, 1000)
        self.maximum = self._decimal(settings.maximum, -1000, 1000)
        self.step = self._decimal(settings.step, 0.1, 2000)
        self.delay = QSpinBox()
        self.delay.setRange(50, 2000)
        self.delay.setSingleStep(50)
        self.delay.setSuffix(" ms")
        self.delay.setValue(settings.delay)
        self.mode = QComboBox()
        self.mode.addItems(["Once", "Loop", "Ping-pong"])
        self.mode.setCurrentText(settings.mode)
        for label, widget in (
            ("Minimum", self.minimum),
            ("Maximum", self.maximum),
            ("Frame step", self.step),
            ("Delay after frame", self.delay),
            ("Playback mode", self.mode),
        ):
            layout.addRow(label, widget)
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        self.settings = settings

    @staticmethod
    def _decimal(value, minimum, maximum):
        box = QDoubleSpinBox()
        box.setDecimals(1)
        box.setRange(minimum, maximum)
        box.setSingleStep(0.1)
        box.setValue(value / 10)
        return box

    def accept(self):
        try:
            self.settings = AnimationSettings(
                round(self.minimum.value() * 10),
                round(self.maximum.value() * 10),
                round(self.step.value() * 10),
                self.delay.value(),
                self.mode.currentText(),
            )
        except ValueError as error:
            self.error.setText(str(error))
            return
        super().accept()
