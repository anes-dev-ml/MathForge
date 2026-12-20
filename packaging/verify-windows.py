"""Validate real frozen binaries from a Python-based build harness."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from mathforge.application.calculator import CalculationRequest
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
        response = subprocess.run(
            [str(worker)],
            input=encode_request(CalculationRequest("1/3+1/6")),
            capture_output=True,
            check=True,
            timeout=40,
            cwd=directory,
            env=env,
        )
        if decode_result(response.stdout).text != "1/2":
            raise RuntimeError("Standalone worker arithmetic failed.")
        subprocess.run(
            [str(executable), "--smoke-test", str(report)],
            check=True,
            timeout=100,
            cwd=directory,
            env=env,
        )
        result = json.loads(report.read_text(encoding="utf-8"))
        if not result["ok"] or result["version"] != version:
            raise RuntimeError(f"GUI smoke test failed: {result}")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
