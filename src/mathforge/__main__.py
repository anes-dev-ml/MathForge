"""Desktop entry point and isolated worker dispatch."""

import sys


def main() -> int:
    """Dispatch worker mode before importing Qt; otherwise launch the desktop."""
    if sys.argv[1:] == ["--worker"]:
        from mathforge.application.worker import main as worker_main

        return worker_main()

    from importlib.metadata import version
    from pathlib import Path

    from PySide6.QtCore import QStandardPaths
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from mathforge.storage.local_store import LocalStore, StorageError
    from mathforge.ui.main_window import MainWindow
    from mathforge.ui.theme import apply_theme

    smoke_report = (
        Path(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test" else None
    )
    app = QApplication([sys.argv[0]] if smoke_report else sys.argv)
    app.setApplicationName("MathForge")
    app.setOrganizationName("MathForge")
    app.setApplicationVersion(version("mathforge"))
    app.setWindowIcon(QIcon(str(Path(__file__).parent / "assets" / "mathforge.ico")))
    apply_theme(app)

    if smoke_report is not None:
        from mathforge.ui.release_smoke import run_smoke

        return run_smoke(app, smoke_report)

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
