import pytest
from PySide6.QtWidgets import QDialog

from mathforge.ui.parameter_animation import AnimationDialog, AnimationSettings


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("Once", [5, 10, 12]),
        ("Loop", [5, 10, 12, 0, 5, 10]),
        ("Ping-pong", [5, 10, 12, 7, 2, 0, 5]),
    ],
)
def test_playback_boundary_sequence(mode, expected):
    config = AnimationSettings(0, 12, 5, 50, mode)
    value, direction = 0, 1
    for frame in expected:
        value, direction = config.advance(value, direction)
        assert value == frame
    if mode == "Once":
        assert config.advance(value, direction) is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"minimum": 100},
        {"minimum": -10001},
        {"maximum": 10001},
        {"step": 0},
        {"step": 201},
        {"delay": 49},
        {"delay": 2001},
        {"mode": "Unknown"},
    ],
)
def test_invalid_settings(kwargs):
    with pytest.raises(ValueError):
        AnimationSettings(**kwargs)


def test_dialog_rejects_then_accepts_valid_settings(app):
    dialog = AnimationDialog("a", AnimationSettings())
    dialog.minimum.setValue(1)
    dialog.maximum.setValue(0)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.error.text()
    dialog.maximum.setValue(3)
    dialog.step.setValue(0.3)
    dialog.delay.setValue(150)
    dialog.mode.setCurrentText("Loop")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.settings == AnimationSettings(10, 30, 3, 150, "Loop")
