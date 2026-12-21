"""Desktop entry point and isolated worker dispatch."""

import json
import os
import sys
import traceback
from pathlib import Path

import mathforge


def application_icon_path() -> Path:
    # PyInstaller places the entry script at the bundle root, not in the package.
    return Path(mathforge.__file__).resolve().parent / "assets" / "mathforge.ico"


def prefer_fast_graph() -> bool:
    """Use the qualified Qt raster backend unless Matplotlib is explicitly requested."""
    return os.environ.get("MATHFORGE_GRAPH_RENDERER", "fast").strip().lower() != "matplotlib"


def main() -> int:
    """Dispatch worker mode before importing Qt; otherwise launch the desktop."""
    if sys.argv[1:] in (["--worker"], ["--graph-worker"]):
        from mathforge.application.worker import main as worker_main

        return worker_main()

    smoke_report = (
        Path(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test" else None
    )
    try:
        return _launch_desktop(smoke_report)
    except Exception as exc:
        if smoke_report is None:
            raise
        # Report startup/import failures even when the GUI has no console.
        smoke_report.write_text(
            json.dumps(
                {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "traceback": traceback.format_exc(),
                    "checks": [],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return 1


def _launch_desktop(smoke_report: Path | None) -> int:
    from importlib.metadata import version

    from PySide6.QtCore import QStandardPaths
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from mathforge.storage.local_store import PreviewStore, StorageError
    from mathforge.ui.main_window import MainWindow
    from mathforge.ui.theme import apply_theme

    app = QApplication([sys.argv[0]] if smoke_report else sys.argv)
    app.setApplicationName("MathForge V2 Preview")
    app.setOrganizationName("MathForge")
    app.setApplicationVersion(version("mathforge"))
    app.setWindowIcon(QIcon(str(application_icon_path())))
    apply_theme(app)

    if smoke_report is not None:
        from mathforge.ui.release_smoke import run_smoke

        return run_smoke(app, smoke_report, prefer_fast_graph=prefer_fast_graph())

    warning = ""
    try:
        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation
        )
        if not location:
            raise StorageError("No writable local data location.")
        store = PreviewStore(Path(location) / "mathforge.sqlite3")
    except StorageError:
        store = PreviewStore(":memory:")
        warning = (
            "Local database unavailable. This session is temporary; existing data was not replaced."
        )
    window = MainWindow(
        store,
        warning,
        prefer_gpu=os.environ.get("MATHFORGE_SURFACE_RENDERER") == "gpu",
        prefer_fast_graph=prefer_fast_graph(),
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
