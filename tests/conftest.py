"""Shared Qt application for desktop and worker integration tests."""

import pytest
from PySide6.QtWidgets import QApplication

from mathforge.ui.theme import apply_theme


@pytest.fixture(scope="session")
def app():
    application = QApplication.instance() or QApplication([])
    apply_theme(application)
    yield application
