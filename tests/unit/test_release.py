"""Source-mode release checks: Windows CI additionally tests the frozen build."""

import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest
from PIL import Image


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
        env={**os.environ, "MATHFORGE_GRAPH_RENDERER": renderer},
        capture_output=True,
        timeout=100,
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    assert process.returncode == 0, (data, process.stderr)
    assert data["ok"]
    assert data["version"] == version("mathforge")
    assert len(data["checks"]) == 15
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
    import runpy

    import pytest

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
        verifier["verify_gui"](tmp_path / "MathForge.exe", report, "1.0.0", {})
    assert "Math rendering failed" in capsys.readouterr().out


@pytest.mark.parametrize(("value", "fast"), [(None, True), ("fast", True), ("matplotlib", False)])
def test_startup_renderer_policy(monkeypatch, value, fast):
    from mathforge.__main__ import prefer_fast_graph

    if value is None:
        monkeypatch.delenv("MATHFORGE_GRAPH_RENDERER", raising=False)
    else:
        monkeypatch.setenv("MATHFORGE_GRAPH_RENDERER", value)
    assert prefer_fast_graph() is fast
