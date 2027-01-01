"""Collect available upstream license/notice files and package metadata."""

import shutil
import sys
from importlib.metadata import distributions, version
from pathlib import Path

from PySide6.QtCore import qVersion


def main() -> None:
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    qt = qVersion()
    pyside = version("PySide6_Essentials")
    qt_series = ".".join(qt.split(".")[:2])
    index = [
        "Third-party components in the pinned build environment",
        "Includes build tools not necessarily distributed with MathForge.",
        "Qt/PySide6: https://doc.qt.io/qtforpython-6/licenses.html",
        f"Qt source: https://download.qt.io/official_releases/qt/{qt_series}/{qt}/single/",
        "PySide6/Shiboken source: https://download.qt.io/official_releases/QtForPython/"
        f"pyside6/PySide6-{pyside}-src/",
        "Qt libraries are separate DLLs; do not restrict replacement or debugging.",
        "",
    ]
    for dist in sorted(distributions(), key=lambda item: item.metadata["Name"].lower()):
        name = dist.metadata["Name"]
        if name.lower() == "mathforge":
            continue
        legacy = dist.metadata.get("License", "").strip()
        short_license = legacy if len(legacy) <= 120 and "\n" not in legacy else ""
        license_name = (
            dist.metadata.get("License-Expression")
            or short_license
            or next(
                (c for c in dist.metadata.get_all("Classifier", []) if c.startswith("License ::")),
                "License not declared in standardized metadata; review upstream.",
            )
        )
        index.append(f"{name} {dist.version} - {license_name}")
        homepage = dist.metadata.get("Home-page")
        if homepage:
            index.append(f"  {homepage}")
        for item in dist.files or ():
            filename = item.name.upper()
            if filename.startswith(("LICENSE", "COPYING", "NOTICE", "COPYRIGHT")) or (
                "LICENSE" in filename and item.suffix.lower() in (".txt", ".md", ".rst")
            ):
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
