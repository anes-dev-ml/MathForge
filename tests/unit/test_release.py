"""Source-mode release checks: Windows CI additionally tests the frozen build."""

import json
import os
import runpy
import shutil
import subprocess
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest
from PIL import Image


def test_release_dependency_pins_match_project():
    root = Path(__file__).resolve().parents[2]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    release_lines = (root / "requirements/windows-release.txt").read_text(encoding="utf-8")
    release = {
        line.strip()
        for line in release_lines.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    expected = (
        project["build-system"]["requires"]
        + project["project"]["dependencies"]
        + project["project"]["optional-dependencies"]["dev"]
    )
    missing = set(expected) - release
    assert not missing, f"Project dependency pins missing from the Windows release: {missing}"


def test_packaging_verifier_checks_bundled_docs(tmp_path):
    root = Path(__file__).resolve().parents[2]
    verifier = runpy.run_path(str(root / "packaging/verify-windows.py"))
    for relative in (
        "LICENSE",
        "README.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "docs/USAGE.md",
        "docs/BENCHMARKS.md",
        "docs/screenshots/graphing-3d.webp",
        "docs/screenshots/graphing-2d.webp",
        "docs/screenshots/calculator.webp",
        "docs/screenshots/differentiation.webp",
        "docs/screenshots/integration.webp",
        "packaging/RELEASE.md",
    ):
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / relative, destination)
    verifier["verify_bundled_docs"](tmp_path)
    screenshot = tmp_path / "docs/screenshots/graphing-3d.webp"
    screenshot.unlink()
    with pytest.raises(RuntimeError, match="docs/screenshots/graphing-3d.webp"):
        verifier["verify_bundled_docs"](tmp_path)
    screenshot.write_bytes(b"incorrect image")
    with pytest.raises(RuntimeError, match="docs/screenshots/graphing-3d.webp"):
        verifier["verify_bundled_docs"](tmp_path)
    shutil.copy2(root / "docs/screenshots/graphing-3d.webp", screenshot)
    usage = tmp_path / "docs/USAGE.md"
    usage.unlink()
    with pytest.raises(RuntimeError, match="docs/USAGE.md"):
        verifier["verify_bundled_docs"](tmp_path)
    usage.write_text("incorrect content", encoding="utf-8")
    with pytest.raises(RuntimeError, match="docs/USAGE.md"):
        verifier["verify_bundled_docs"](tmp_path)


def test_notice_index_tracks_installed_qt_versions(tmp_path):
    from PySide6.QtCore import qVersion

    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        [sys.executable, str(root / "packaging/collect-notices.py"), str(tmp_path)],
        check=True,
        timeout=30,
    )
    index = (tmp_path / "INDEX.txt").read_text(encoding="utf-8")
    qt = qVersion()
    series = ".".join(qt.split(".")[:2])
    assert f"/qt/{series}/{qt}/single/" in index
    assert f"/pyside6/PySide6-{version('PySide6_Essentials')}-src/" in index
    assert "pillow " in index.lower()


def test_application_icon_has_windows_sizes():
    path = Path(__file__).resolve().parents[2] / "src/mathforge/assets/mathforge.ico"
    with Image.open(path) as icon:
        assert icon.format == "ICO"
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.ico.sizes()
        for size in ((16, 16), (32, 32), (256, 256)):
            frame = icon.ico.getimage(size).convert("RGBA")
            assert frame.getpixel((0, 0))[3] == 0
            assert frame.getchannel("A").getextrema() == (0, 255)


@pytest.mark.parametrize("renderer", ["fast", "matplotlib"])
def test_release_smoke_uses_source_worker_and_temporary_storage(tmp_path, renderer):
    report = tmp_path / "report.json"
    process = subprocess.run(
        [sys.executable, "-m", "mathforge", "--smoke-test", str(report)],
        cwd=tmp_path,
        env={
            **os.environ,
            "MATHFORGE_GRAPH_RENDERER": renderer,
            "OPENBLAS_NUM_THREADS": "16",
            "OMP_NUM_THREADS": "16",
        },
        capture_output=True,
        timeout=100,
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    assert process.returncode == 0, (data, process.stderr)
    assert data["ok"]
    assert data["version"] == version("mathforge")
    assert len(data["checks"]) == 18
    memory = data["worker_memory"]
    assert 0 < max(memory["peak_rss_bytes"], memory["peak_private_bytes"]) <= memory["budget_bytes"]
    assert "GPU renderer dependencies" in data["checks"]
    assert "complex calculator and polar representation" in data["checks"]
    assert "programmer calculator and word size" in data["checks"]
    assert list(tmp_path.iterdir()) == [report]


def test_icon_resolves_relative_to_package_not_frozen_entry(monkeypatch, tmp_path):
    import mathforge
    from mathforge import __main__ as entry

    package_path = tmp_path / "_internal" / "mathforge"
    monkeypatch.setattr(mathforge, "__file__", str(package_path / "__init__.py"))
    monkeypatch.setattr(entry, "__file__", str(tmp_path / "_internal" / "__main__.py"))
    assert entry.application_icon_path() == package_path / "assets" / "mathforge.ico"


def test_smoke_reports_startup_errors(monkeypatch, tmp_path):
    from mathforge import __main__ as entry

    def fail(_report):
        raise RuntimeError("startup failed")

    report = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["mathforge", "--smoke-test", str(report)])
    monkeypatch.setattr(entry, "_launch_desktop", fail)
    assert entry.main() == 1
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["ok"] is False
    assert result["error"] == "RuntimeError: startup failed"
    assert "Traceback" in result["traceback"]


def test_packaging_verifier_exposes_failed_gui_report(monkeypatch, tmp_path, capsys):
    verifier = runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "packaging/verify-windows.py")
    )
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps({"ok": False, "checks": ["startup"], "error": "Math rendering failed."}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 1, b"", b"")
    )
    with pytest.raises(RuntimeError, match="Math rendering failed"):
        verifier["verify_gui"](tmp_path / "MathForge.exe", report, version("mathforge"), {})
    assert "Math rendering failed" in capsys.readouterr().out


@pytest.mark.parametrize(("value", "fast"), [(None, True), ("fast", True), ("matplotlib", False)])
def test_startup_renderer_policy(monkeypatch, value, fast):
    from mathforge.__main__ import prefer_fast_graph

    if value is None:
        monkeypatch.delenv("MATHFORGE_GRAPH_RENDERER", raising=False)
    else:
        monkeypatch.setenv("MATHFORGE_GRAPH_RENDERER", value)
    assert prefer_fast_graph() is fast


@pytest.mark.parametrize(
    ("value", "platform", "gpu"),
    [
        (None, "windows", True),
        ("GPU", "windows", True),
        (" matplotlib ", "windows", False),
        (None, "offscreen", False),
        (None, "minimal", False),
    ],
)
def test_startup_surface_renderer_policy(monkeypatch, value, platform, gpu):
    from mathforge.__main__ import prefer_gpu_surface

    if value is None:
        monkeypatch.delenv("MATHFORGE_SURFACE_RENDERER", raising=False)
    else:
        monkeypatch.setenv("MATHFORGE_SURFACE_RENDERER", value)
    assert prefer_gpu_surface(platform) is gpu


def test_v2_database_path_preserves_existing_library_and_product_identity(
    app, monkeypatch, tmp_path
):
    from PySide6.QtCore import QCoreApplication, QStandardPaths

    from mathforge.__main__ import v2_database_path
    from mathforge.application.calculator import CalculationRequest, calculate
    from mathforge.storage.local_store import LocalStore, V2Store

    name = app.applicationName()
    org = app.organizationName()
    app.setApplicationName("MathForge")
    app.setOrganizationName("MathForge")
    try:
        monkeypatch.setattr(
            QStandardPaths,
            "writableLocation",
            lambda _: str(tmp_path / QCoreApplication.applicationName()),
        )
        v1 = tmp_path / "MathForge" / "mathforge.sqlite3"
        prior = tmp_path / "MathForge V2 Preview" / "mathforge.sqlite3"
        original = LocalStore(v1)
        original.close()
        original_bytes = v1.read_bytes()
        existing = V2Store(prior)
        request = CalculationRequest("1+2")
        existing.record(request, calculate(request))
        existing.close()
        assert v2_database_path() == prior
        assert app.applicationName() == "MathForge"
        reopened = V2Store(v2_database_path())
        try:
            assert reopened.entries("history")[0].result == "3"
        finally:
            reopened.close()
        assert v1.read_bytes() == original_bytes
        monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: "")
        from mathforge.storage.local_store import StorageError

        with pytest.raises(StorageError):
            v2_database_path()
        assert app.applicationName() == "MathForge"
    finally:
        app.setApplicationName(name)
        app.setOrganizationName(org)
