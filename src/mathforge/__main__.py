"""Desktop entry point and isolated worker dispatch."""

import sys


def main() -> int:
    """Dispatch worker mode before importing Qt; otherwise launch the desktop."""
    if sys.argv[1:] == ["--worker"]:
        from mathforge.application.worker import main as worker_main

        return worker_main()

    from PySide6.QtWidgets import QApplication

    from mathforge.ui.main_window import MainWindow
    from mathforge.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName("MathForge")
    app.setOrganizationName("MathForge")
    apply_theme(app)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
