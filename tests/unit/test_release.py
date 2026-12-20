"""Source-mode release checks: Windows CI additionally tests the frozen build."""

import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from PIL import Image


def test_application_icon_has_windows_sizes():
    path = Path(__file__).resolve().parents[2] / "src/mathforge/assets/mathforge.ico"
    with Image.open(path) as icon:
        assert icon.format == "ICO"
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.ico.sizes()


def test_release_smoke_uses_source_worker_and_temporary_storage(tmp_path):
    report = tmp_path / "report.json"
    process = subprocess.run(
        [sys.executable, "-m", "mathforge", "--smoke-test", str(report)],
        cwd=tmp_path,
        capture_output=True,
        timeout=100,
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    assert process.returncode == 0, (data, process.stderr)
    assert data["ok"]
    assert data["version"] == version("mathforge")
    assert len(data["checks"]) == 5
    assert list(tmp_path.iterdir()) == [report]
