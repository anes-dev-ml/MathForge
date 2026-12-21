"""Isolated local calculation entry points. No Qt or desktop imports."""

import sys

from mathforge.application.calculator import CalculationResult, CalculationStatus, calculate
from mathforge.application.protocol import (
    GRAPH_FRAME_OVERHEAD,
    GRAPH_WORKER_MAX_JOBS,
    GRAPH_WORKER_OPERATIONS,
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    ProtocolError,
    ProtocolLimit,
    decode_graph_frame,
    decode_request,
    encode_graph_frame,
    encode_result,
)


def respond(payload: bytes, *, graph_only=False) -> bytes:
    try:
        request = decode_request(payload)
        if graph_only and request.operation not in GRAPH_WORKER_OPERATIONS:
            raise ProtocolError("Unsupported graph worker operation.")
        return encode_result(calculate(request))
    except ProtocolLimit as error:
        return encode_result(CalculationResult(CalculationStatus.LIMIT, str(error)))
    except ProtocolError:
        return encode_result(
            CalculationResult(CalculationStatus.INVALID, "Invalid calculation request.")
        )
    except MemoryError:
        return encode_result(
            CalculationResult(CalculationStatus.LIMIT, "Calculation exhausted memory.")
        )


def graph_main() -> int:
    """Sequential graph-only session; EOF or a bounded job count ends the child."""
    source, destination = sys.stdin.buffer, sys.stdout.buffer
    for sequence in range(1, GRAPH_WORKER_MAX_JOBS + 1):
        frame = source.readline(MAX_REQUEST_BYTES + GRAPH_FRAME_OVERHEAD + 1)
        if not frame:
            return 0
        try:
            payload = decode_graph_frame(frame, sequence, MAX_REQUEST_BYTES)
        except ProtocolError:
            return 2  # Never continue after loss of framing.
        response = respond(payload, graph_only=True)
        destination.write(encode_graph_frame(sequence, response, MAX_RESPONSE_BYTES))
        destination.flush()
    return 0


def main() -> int:
    if sys.argv[1:] == ["--graph-worker"]:
        return graph_main()
    response = respond(sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1))
    sys.stdout.buffer.write(response)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
