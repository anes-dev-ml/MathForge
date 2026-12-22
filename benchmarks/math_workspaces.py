"""Measure local calculation versus fresh worker round trips outside graphing."""

import argparse
import json
import math
import platform
import statistics
import subprocess
import sys
from dataclasses import replace
from time import perf_counter

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate
from mathforge.application.protocol import decode_result, encode_request


def timings(action, frames):
    action()
    values = []
    for _ in range(frames):
        start = perf_counter()
        action()
        values.append((perf_counter() - start) * 1000)
    return {
        "p50_ms": round(statistics.median(values), 2),
        "p95_ms": round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 2),
    }


def benchmark(frames, *, steps=False):
    cases = (
        ("arithmetic", CalculationRequest("1/3+1/6")),
        ("scientific", CalculationRequest("sin(pi/6)+sqrt(2)", Op.SCIENTIFIC)),
        ("algebra_factor", CalculationRequest("(x+1)^6-(x-1)^6", Op.FACTOR)),
        ("calculus_derivative", CalculationRequest("x*exp(x^2)", Op.DERIVATIVE)),
        ("calculus_integral", CalculationRequest("x*exp(x^2)", Op.ANTIDERIVATIVE)),
        ("calculus_limit", CalculationRequest("(sin(x)-x)/x^3", Op.LIMIT, point="0")),
        ("equations", CalculationRequest("x^4-5x^2+4=0", Op.SOLVE)),
        (
            "linear_algebra",
            CalculationRequest(
                "",
                Op.DETERMINANT,
                matrix_a=(
                    ("1", "2", "3"),
                    ("4", "5", "6"),
                    ("7", "8", "10"),
                ),
            ),
        ),
        ("advanced_statistics", CalculationRequest("1,2,3,4,5,6,7", Op.STATISTICS)),
    )
    if steps:
        cases = (
            ("derivative_steps", CalculationRequest("x^2*sin(x^2)", Op.DERIVATIVE)),
            ("integration_steps", CalculationRequest("x*exp(2*x)", Op.ANTIDERIVATIVE)),
            ("limit_steps", CalculationRequest("(exp(x)-1-x)/x^2", Op.LIMIT, point="0")),
            ("equation_steps", CalculationRequest("x^2-5*x+6=0", Op.SOLVE)),
            (
                "linear_system_steps",
                CalculationRequest("x+y=4\nx-y=2", Op.LINEAR_SYSTEM, variables="x,y"),
            ),
            ("matrix_steps", CalculationRequest("", Op.INVERSE, matrix_a=(("1", "2"), ("3", "4")))),
        )
    workloads = []
    for name, request in cases:
        plain = request
        if steps:
            request = replace(request, explain=True)
        expected = calculate(request)
        if steps and (
            expected.derivation is None
            or expected.derivation.status != "complete"
            or replace(expected, derivation=None) != calculate(plain)
        ):
            raise RuntimeError(f"Explanation differed or unavailable: {name}")
        if expected.status is not CalculationStatus.EXACT:
            raise RuntimeError(f"Unexpected reference status for {name}: {expected.status}")
        payload = encode_request(request)

        def cold_worker(payload=payload, expected=expected, name=name):
            process = subprocess.run(
                [sys.executable, "-I", "-m", "mathforge", "--worker"],
                input=payload,
                capture_output=True,
                timeout=30,
                check=True,
            )
            if decode_result(process.stdout) != expected:
                raise RuntimeError(f"Worker result differed from local result: {name}")

        row = {
            "workspace": name,
            "status": expected.status.value,
            "in_process": timings(lambda request=request: calculate(request), frames),
        }
        if steps:
            row["step_count"] = len(expected.derivation.steps)
            row["plain_in_process"] = timings(lambda request=plain: calculate(request), frames)
        if request.operation is not Op.ARITHMETIC:
            row["fresh_worker_round_trip"] = timings(cold_worker, frames)
        workloads.append(row)
    return {
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "frames": frames,
        },
        "workloads": workloads,
        "scope": (
            "In-process includes calculation and result formatting. Fresh subprocess includes "
            "startup and IPC, but excludes Qt dispatch/rendering. Arithmetic is synchronous."
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=6, help="measured requests per workload")
    parser.add_argument("--steps", action="store_true", help="measure opt-in derivations")
    args = parser.parse_args()
    if not 1 <= args.frames <= 100:
        parser.error("--frames must be between 1 and 100")
    print(json.dumps(benchmark(args.frames, steps=args.steps), indent=2))
