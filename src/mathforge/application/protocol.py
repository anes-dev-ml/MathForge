"""Versioned, bounded JSON protocol between the desktop and local worker."""

import json
from dataclasses import asdict, fields

from mathforge.application.calculator import (
    MAX_FORMATTED,
    MAX_LATEX,
    MAX_NOTE,
    MAX_RESULT_TEXT,
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)

PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 128 * 1024
MAX_STDERR_BYTES = 32 * 1024
MAX_REQUEST_FIELD = 512


class ProtocolError(ValueError):
    """Invalid message structure, encoding or data type."""


class ProtocolLimit(ProtocolError):
    """Message exceeds a configured transport or field budget."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError("Duplicate JSON key.")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ProtocolError("Nonstandard JSON constant.")


def _decode(raw: bytes, kind: str, budget: int) -> dict:
    if len(raw) > budget:
        raise ProtocolLimit("Worker message exceeds its byte budget.")
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ProtocolError("Invalid worker JSON message.") from error
    if (
        not isinstance(data, dict)
        or set(data) != {"version", kind}
        or type(data["version"]) is not int
        or data["version"] != PROTOCOL_VERSION
        or not isinstance(data[kind], dict)
    ):
        raise ProtocolError("Unsupported worker protocol envelope.")
    return data[kind]


def _encode(kind: str, payload: dict, budget: int) -> bytes:
    try:
        raw = json.dumps(
            {"version": PROTOCOL_VERSION, kind: payload},
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as error:
        raise ProtocolError("Worker message is not serializable.") from error
    if len(raw) > budget:
        raise ProtocolLimit("Worker message exceeds its byte budget.")
    return raw


def _check_text(value: object, limit: int, field: str) -> None:
    if not isinstance(value, str):
        raise ProtocolError(f"{field} must be text.")
    if len(value) > limit:
        raise ProtocolLimit(f"{field} exceeds its {limit}-character limit.")


def _request(data: dict) -> CalculationRequest:
    if set(data) != {field.name for field in fields(CalculationRequest)}:
        raise ProtocolError("Unexpected or missing request fields.")
    for name in ("expression", "variable", "lower", "upper", "point", "direction"):
        _check_text(data[name], MAX_REQUEST_FIELD, name)
    if type(data["order"]) is not int or not 1 <= data["order"] <= 10:
        raise ProtocolError("Order must be an integer from 1 to 10.")
    try:
        op = CalculationOperation(data["operation"])
    except (ValueError, TypeError) as error:
        raise ProtocolError("Unknown operation.") from error
    return CalculationRequest(**{**data, "operation": op})


def _result(data: dict) -> CalculationResult:
    if set(data) != {field.name for field in fields(CalculationResult)}:
        raise ProtocolError("Unexpected or missing result fields.")
    for name, budget in (
        ("text", MAX_RESULT_TEXT),
        ("formatted", MAX_FORMATTED),
        ("latex", MAX_LATEX),
        ("note", MAX_NOTE),
    ):
        _check_text(data[name], budget, name)
    if not data["text"].strip():
        raise ProtocolError("Result text must not be empty.")
    try:
        status = CalculationStatus(data["status"])
    except (ValueError, TypeError) as error:
        raise ProtocolError("Unknown calculation status.") from error
    return CalculationResult(**{**data, "status": status})


def encode_request(request: CalculationRequest) -> bytes:
    payload = asdict(_request(asdict(request)))
    return _encode("request", payload, MAX_REQUEST_BYTES)


def decode_request(raw: bytes) -> CalculationRequest:
    return _request(_decode(raw, "request", MAX_REQUEST_BYTES))


def encode_result(result: CalculationResult) -> bytes:
    return _encode("result", asdict(_result(asdict(result))), MAX_RESPONSE_BYTES)


def decode_result(raw: bytes) -> CalculationResult:
    return _result(_decode(raw, "result", MAX_RESPONSE_BYTES))
