"""Application entry point."""

import sys

from PySide6.QtWidgets import QApplication

from mathforge.ui.main_window import MainWindow
from mathforge.ui.theme import apply_theme


def main() -> int:
    """Create the desktop application and run the Qt event loop."""
    app = QApplication(sys.argv)
    app.setApplicationName("MathForge")
    app.setOrganizationName("MathForge")
    apply_theme(app)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
