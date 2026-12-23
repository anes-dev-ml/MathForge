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
from mathforge.engine.graphing import MAX_GRAPH_FUNCTIONS, MAX_GRAPH_POINTS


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


def test_graph_request_round_trip():
    request = CalculationRequest(
        "",
        CalculationOperation.GRAPH,
        graph_functions=("sin(x)", "1/x"),
        graph_lower=-3.5,
        graph_upper=1.125,
    )
    assert decode_request(encode_request(request)) == request


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("graph_functions", "x"),
        ("graph_functions", ["x"] * (MAX_GRAPH_FUNCTIONS + 1)),
        ("graph_functions", [123]),
        ("graph_lower", True),
        ("graph_upper", -11),
        ("graph_lower", -10001),
    ],
)
def test_bad_graph_requests(field, value):
    data = asdict(CalculationRequest(""))
    data[field] = value
    with pytest.raises(ProtocolError):
        decode_request(json.dumps({"version": PROTOCOL_VERSION, "request": data}).encode())


@pytest.mark.parametrize(
    "segments",
    [
        [[[0, 0], [0, 1]]],
        [[[1, 2], [0, 1]]],
        [[[0, 0], [2, 2]], [[1, 1], [3, 3]]],
        [[[0, "1"]]],
        [[[0, 1e20]]],
        [[[20000, 1]]],
        [[[False, 0]]],
        [[[0, 1]]] * (MAX_GRAPH_POINTS + 1),
        [[]],
        "bad",
    ],
)
def test_bad_graph_result_segments(segments):
    data = asdict(CalculationResult(Status.APPROXIMATE, "Sampled graph"))
    data["graph_series"] = [
        {
            "expression": "x",
            "note": "",
            "error": "",
            "segments": segments,
            "underresolved": False,
            "relation": "function",
            "regions": [],
            "endpoints": [],
        }
    ]
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


def test_old_protocol_rejected():
    data = asdict(CalculationRequest("2"))
    with pytest.raises(ProtocolError):
        decode_request(json.dumps({"version": PROTOCOL_VERSION - 1, "request": data}).encode())


def test_invalid_graph_resolution_flag():
    data = asdict(CalculationResult(Status.APPROXIMATE, "Sampled graph"))
    data["graph_series"] = [
        {
            "expression": "x",
            "note": "",
            "error": "",
            "segments": [[[0, 0]]],
            "underresolved": "false",
            "relation": "function",
            "regions": [],
            "endpoints": [],
        }
    ]
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("rows", [0, 0]),
        ("rows", [True]),
        ("rows", [10]),
        ("kind", "unknown"),
        ("x", 10001),
        ("y", True),
        ("exact_x", ""),
        ("exact_y", "x" * 161),
        ("approximate", "true"),
    ],
)
def test_invalid_graph_landmark(field, value):
    item = {
        "kind": "root",
        "rows": [0],
        "x": 0,
        "y": 0,
        "exact_x": "0",
        "exact_y": "0",
        "approximate": False,
    }
    item[field] = value
    data = asdict(CalculationResult(Status.APPROXIMATE, "Graph landmarks"))
    data["graph_landmarks"] = [item]
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


def test_graph_session_cli_framing_operation_allowlist_and_eof():
    from mathforge.application.calculator import calculate
    from mathforge.application.protocol import (
        MAX_REQUEST_BYTES,
        MAX_RESPONSE_BYTES,
        decode_graph_frame,
        encode_graph_frame,
    )

    requests = (
        CalculationRequest("", CalculationOperation.GRAPH, graph_functions=("x",)),
        CalculationRequest("x^2", CalculationOperation.GRAPH_DERIVATIVE),
        CalculationRequest("2+3"),
    )
    input_bytes = b"".join(
        encode_graph_frame(i, encode_request(request), MAX_REQUEST_BYTES)
        for i, request in enumerate(requests, 1)
    )
    process = subprocess.run(
        [sys.executable, "-I", "-m", "mathforge", "--graph-worker"],
        input=input_bytes,
        capture_output=True,
        timeout=10,
        check=True,
    )
    frames = process.stdout.splitlines(keepends=True)
    assert len(frames) == 3
    results = [
        decode_result(decode_graph_frame(frame, i, MAX_RESPONSE_BYTES))
        for i, frame in enumerate(frames, 1)
    ]
    assert results[:2] == [calculate(request) for request in requests[:2]]
    assert results[2].status is Status.INVALID
    assert not process.stderr


def test_graph_session_rejects_invalid_sequence_and_oversized_frame():
    from mathforge.application.protocol import MAX_REQUEST_BYTES

    for bad in (b"2:{}\n", b"1:" + b"x" * (MAX_REQUEST_BYTES + 1) + b"\n"):
        process = subprocess.run(
            [sys.executable, "-I", "-m", "mathforge", "--graph-worker"],
            input=bad,
            capture_output=True,
            timeout=10,
        )
        assert process.returncode == 2
        assert not process.stdout


@pytest.mark.parametrize(
    "cells",
    [
        [["1", "2"], ["3"]],
        [["1/0"]],
        [["__import__('os')"]],
        [["tau0"]],
        [["1"]] * 7,
        [["2"]],  # last has valid shape but contradicts text
    ],
)
def test_invalid_exact_matrix_result_cells(cells):
    data = asdict(CalculationResult(Status.EXACT, "Matrix([[1]])"))
    data["matrix_values"] = cells
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


def test_matrix_result_requires_exact_status():
    result = CalculationResult(Status.APPROXIMATE, "Matrix([[1]])", matrix_values=(("1",),))
    with pytest.raises(ProtocolError):
        encode_result(result)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "1e99999999", "1/3", "1" * 129, 1])
def test_invalid_decimal_cache(value):
    data = asdict(CalculationResult(Status.EXACT, "sqrt(2)"))
    data["decimal"] = value
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())
