"""Desktop entry point and isolated worker dispatch."""

import sys


def main() -> int:
    """Dispatch worker mode before importing Qt; otherwise launch the desktop."""
    if sys.argv[1:] == ["--worker"]:
        from mathforge.application.worker import main as worker_main

        return worker_main()

    from pathlib import Path

    from PySide6.QtCore import QStandardPaths
    from PySide6.QtWidgets import QApplication

    from mathforge.storage.local_store import LocalStore, StorageError
    from mathforge.ui.main_window import MainWindow
    from mathforge.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName("MathForge")
    app.setOrganizationName("MathForge")
    apply_theme(app)

    warning = ""
    try:
        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation
        )
        if not location:
            raise StorageError("No writable local data location.")
        store = LocalStore(Path(location) / "mathforge.sqlite3")
    except StorageError:
        store = LocalStore(":memory:")
        warning = (
            "Local database unavailable. This session is temporary; existing data was not replaced."
        )
    window = MainWindow(store, warning)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
