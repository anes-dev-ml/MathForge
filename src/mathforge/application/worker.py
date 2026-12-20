"""Single-request local process entry point. No Qt or desktop imports."""

import sys

from mathforge.application.calculator import CalculationResult, CalculationStatus, calculate
from mathforge.application.protocol import (
    MAX_REQUEST_BYTES,
    ProtocolError,
    ProtocolLimit,
    decode_request,
    encode_result,
)


def main() -> int:
    try:
        request = decode_request(sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1))
        response = encode_result(calculate(request))
    except ProtocolLimit as error:
        response = encode_result(CalculationResult(CalculationStatus.LIMIT, str(error)))
    except ProtocolError:
        response = encode_result(
            CalculationResult(CalculationStatus.INVALID, "Invalid calculation request.")
        )
    except MemoryError:
        response = encode_result(
            CalculationResult(CalculationStatus.LIMIT, "Calculation exhausted memory.")
        )
    sys.stdout.buffer.write(response)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
