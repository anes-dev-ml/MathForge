"""Collect available upstream license/notice files and package metadata."""

import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path


def main() -> None:
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    index = [
        "Third-party components in the pinned build environment",
        "Includes build tools not necessarily distributed with MathForge.",
        "Qt/PySide6: https://doc.qt.io/qtforpython-6/licenses.html",
        "Qt source: https://download.qt.io/official_releases/qt/6.8/6.8.3/",
        "PySide6 source: https://download.qt.io/official_releases/QtForPython/",
        "Qt libraries are separate DLLs; do not restrict replacement or debugging.",
        "",
    ]
    for dist in sorted(distributions(), key=lambda item: item.metadata["Name"].lower()):
        name = dist.metadata["Name"]
        if name.lower() == "mathforge":
            continue
        index.append(f"{name} {dist.version} - {dist.metadata.get('Home-page', '')}")
        for item in dist.files or ():
            if item.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "COPYRIGHT")):
                source = Path(dist.locate_file(item))
                if source.is_file():
                    destination = target / name / item
                    # Ignore paths escaping a distribution's relative root.
                    if ".." in item.parts or item.is_absolute():
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
    (target / "INDEX.txt").write_text("\n".join(index) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
