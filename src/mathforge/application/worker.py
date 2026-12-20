"""Single-request local process entry point. Protocol: bounded JSON over stdio."""

import json
import sys
from dataclasses import asdict

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
    calculate,
)


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read(8193))
        if not isinstance(data["expression"], str):
            raise ValueError("Expression must be text.")
        request = CalculationRequest(data["expression"], CalculationOperation(data["operation"]))
        result = calculate(request)
    except (ValueError, KeyError, TypeError):
        result = CalculationResult(CalculationStatus.INVALID, "Invalid calculation request.")
    print(json.dumps(asdict(result)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
