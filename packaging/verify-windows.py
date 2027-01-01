"""Validate real frozen binaries from a Python-based build harness."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from mathforge.application.calculator import CalculationOperation, CalculationRequest, calculate
from mathforge.application.protocol import (
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    decode_graph_frame,
    decode_result,
    encode_graph_frame,
    encode_request,
)


def verify_bundled_docs(bundle: Path) -> None:
    """Ensure the bundled README links and project license survive packaging."""
    root = Path(__file__).resolve().parents[1]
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
        actual = bundle / relative
        if not actual.is_file() or actual.read_bytes() != (root / relative).read_bytes():
            raise RuntimeError(f"Windows distribution is missing or has modified {relative}.")


def main() -> None:
    bundle = Path(sys.argv[1]).resolve()
    version = sys.argv[2]
    verify_bundled_docs(bundle)
    executable = bundle / "MathForge.exe"
    worker = bundle / "worker" / "MathForgeWorker.exe"
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    # Deliberately supply conflicting settings: both the frozen entry and the
    # GUI supervisor must enforce the worker policy, not depend on the runner.
    env.update(OPENBLAS_NUM_THREADS="16", OMP_NUM_THREADS="16")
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
            (CalculationRequest("3+4i", CalculationOperation.CALCULATOR_COMPLEX), "3 + 4*I"),
            (
                CalculationRequest("0xFF", CalculationOperation.PROGRAMMER, word_size=8),
                "-1",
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

        graph_requests = (
            CalculationRequest(
                "",
                CalculationOperation.GRAPH,
                graph_functions=("sin(x)", "x^2+y^2=5"),
            ),
            CalculationRequest("sin(x)", CalculationOperation.GRAPH_DERIVATIVE),
            CalculationRequest("sin(x)*cos(y)", CalculationOperation.SURFACE),
        )
        graph_response = subprocess.run(
            [str(worker), "--graph-worker"],
            input=b"".join(
                encode_graph_frame(i, encode_request(request), MAX_REQUEST_BYTES)
                for i, request in enumerate(graph_requests, 1)
            ),
            capture_output=True,
            timeout=40,
            cwd=directory,
            env=env,
            check=True,
        )
        frames = graph_response.stdout.splitlines(keepends=True)
        if len(frames) != len(graph_requests):
            raise RuntimeError("Frozen graph worker returned an unexpected frame count.")
        for i, (frame, request) in enumerate(zip(frames, graph_requests, strict=True), 1):
            result = decode_result(decode_graph_frame(frame, i, MAX_RESPONSE_BYTES))
            if result != calculate(request):
                raise RuntimeError("Frozen graph worker returned an unexpected result.")
        print("Reusable frozen graph worker: passed", flush=True)

        for renderer in ("fast", "matplotlib"):
            if report.exists():
                report.unlink()
            print(f"Frozen GUI ({renderer}):", flush=True)
            verify_gui(executable, report, version, {**env, "MATHFORGE_GRAPH_RENDERER": renderer})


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
    memory = result["worker_memory"]
    if (
        not 0
        < max(memory["peak_rss_bytes"], memory["peak_private_bytes"])
        <= memory["budget_bytes"]
    ):
        raise RuntimeError(f"Invalid or excessive sampled worker memory: {memory}")


if __name__ == "__main__":
    main()
