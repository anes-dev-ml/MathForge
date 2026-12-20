"""Validate real frozen binaries from a Python-based build harness."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from mathforge.application.calculator import CalculationOperation, CalculationRequest
from mathforge.application.protocol import decode_result, encode_request


def main() -> None:
    bundle = Path(sys.argv[1]).resolve()
    version = sys.argv[2]
    executable = bundle / "MathForge.exe"
    worker = bundle / "worker" / "MathForgeWorker.exe"
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    with tempfile.TemporaryDirectory(prefix="MathForge smoke ") as directory:
        report = Path(directory) / "report.json"
        cases = (
            (CalculationRequest("1/3+1/6"), "1/2"),
            (
                CalculationRequest(
                    "(sin(x)-x)/x^3", CalculationOperation.LIMIT_LHOPITAL, point="0"
                ),
                "-1/6",
            ),
        )
        for request, expected in cases:
            response = subprocess.run(
                [str(worker)],
                input=encode_request(request),
                capture_output=True,
                timeout=40,
                cwd=directory,
                env=env,
            )
            if response.returncode != 0:
                raise RuntimeError(
                    f"Standalone worker {request.operation} exited {response.returncode}: "
                    f"{response.stderr.decode('utf-8', errors='replace')}"
                )
            result = decode_result(response.stdout)
            if result.text != expected:
                raise RuntimeError(f"Standalone worker {request.operation} failed: {result}")
            print(f"Standalone worker {request.operation}: passed", flush=True)

        verify_gui(executable, report, version, env)


def verify_gui(executable: Path, report: Path, version: str, env: dict[str, str]) -> None:
    """Print the diagnostic report even when the GUI returns a nonzero status."""
    response = subprocess.run(
        [str(executable), "--smoke-test", str(report)],
        capture_output=True,
        timeout=100,
        cwd=report.parent,
        env=env,
    )
    if not report.is_file():
        stderr = response.stderr.decode("utf-8", errors="replace")
        stdout = response.stdout.decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GUI exited {response.returncode} without a smoke report. "
            f"stdout={stdout!r}; stderr={stderr!r}"
        )
    result = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(result, indent=2), flush=True)
    if response.returncode != 0 or not result["ok"] or result.get("version") != version:
        raise RuntimeError(f"GUI smoke test failed (exit {response.returncode}): {result}")


if __name__ == "__main__":
    main()
