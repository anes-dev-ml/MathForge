"""Regression tests for strict and bounded interprocess messages."""

import json
import subprocess
import sys
from dataclasses import asdict

import pytest

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
)
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.application.protocol import (
    MAX_REQUEST_BYTES,
    MAX_RESPONSE_BYTES,
    PROTOCOL_VERSION,
    ProtocolError,
    ProtocolLimit,
    decode_request,
    decode_result,
    encode_request,
    encode_result,
)


def test_protocol_round_trips_unicode_and_result_fields():
    request = CalculationRequest("sin(π*x)", CalculationOperation.LIMIT, point="∞")
    result = CalculationResult(Status.EXACT, "1/2", "½", r"\frac{1}{2}", "Note")
    assert decode_request(encode_request(request)) == request
    assert decode_result(encode_result(result)) == result


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"null",
        b"[]",
        b"\xff",
        b"{}",
        b'{"version":true,"request":{}}',
        b'{"version":2,"request":{}}',
        b'{"version":1,"version":1,"request":{}}',
        b'{"version":1,"request":{"expression":NaN}}',
        b"[" * 1200 + b"]" * 1200,
    ],
)
def test_invalid_envelopes(raw):
    with pytest.raises(ProtocolError):
        decode_request(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("expression", 5),
        ("variable", []),
        ("direction", None),
        ("order", True),
        ("order", 0),
        ("operation", "nope"),
    ],
)
def test_invalid_request_types(field, value):
    data = asdict(CalculationRequest("2"))
    data[field] = value
    with pytest.raises(ProtocolError):
        decode_request(json.dumps({"version": PROTOCOL_VERSION, "request": data}).encode())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("text", ""),
        ("text", []),
        ("formatted", None),
        ("status", "wrong"),
        ("latex", 5),
        ("note", {"a": 1}),
    ],
)
def test_invalid_result_fields(field, value):
    data = asdict(CalculationResult(Status.EXACT, "1"))
    data[field] = value
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


def test_field_and_byte_limits():
    with pytest.raises(ProtocolLimit):
        encode_request(CalculationRequest("1" * 513))
    with pytest.raises(ProtocolLimit):
        decode_request(b" " * (MAX_REQUEST_BYTES + 1))
    with pytest.raises(ProtocolLimit):
        decode_result(b" " * (MAX_RESPONSE_BYTES + 1))
    with pytest.raises(ProtocolLimit):
        encode_result(CalculationResult(Status.EXACT, "x", latex="x" * 16385))


def test_worker_cli_uses_versioned_json_without_desktop():
    result = subprocess.run(
        [sys.executable, "-m", "mathforge", "--worker"],
        input=encode_request(CalculationRequest("1/3 + 1/6")),
        capture_output=True,
        timeout=10,
        check=True,
    )
    assert decode_result(result.stdout).text == "1/2"
    assert not result.stderr


def test_worker_cli_rejects_bad_message():
    result = subprocess.run(
        [sys.executable, "-m", "mathforge", "--worker"],
        input=b'{"unexpected":true}',
        capture_output=True,
        timeout=10,
        check=True,
    )
    assert decode_result(result.stdout).status is Status.INVALID


@pytest.mark.parametrize("matrix", ["bad", [1], [[1]], [["1"] * 7], [["1" * 97]]])
def test_bad_matrix_payload_rejected(matrix):
    data = asdict(CalculationRequest(""))
    data["matrix_a"] = matrix
    with pytest.raises(ProtocolError):
        decode_request(json.dumps({"version": PROTOCOL_VERSION, "request": data}).encode())
