"""Calculator C3 arithmetic, transport, frozen history and domain boundaries."""

import json
from dataclasses import replace

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import (
    CalculationRequest,
    calculate,
)
from mathforge.application.calculator import (
    CalculationStatus as Status,
)
from mathforge.application.protocol import (
    ProtocolError,
    decode_request,
    decode_result,
    encode_request,
    encode_result,
)
from mathforge.engine.programmer import resolve_programmer_answer
from mathforge.engine.scientific import decimal_representation
from mathforge.storage.codec import SavedRequestError, decode_saved_request, encode_saved_request
from mathforge.storage.local_store import PreviewStore, workspace_for


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("3+4i", "3 + 4*I"),
        ("(3+4i)/(1-i)", "-1/2 + 7*I/2"),
        ("i^2", "-1"),
        ("sqrt(-2)", "sqrt(2)*I"),
        ("conj(3+4i)", "3 - 4*I"),
        ("re(3+4i)", "3"),
        ("im(3+4i)", "4"),
        ("abs(3+4i)", "5"),
        ("arg(-1)", "pi"),
        ("exp(i*pi)", "-1"),
        ("ln(-1)", "I*pi"),
        ("sin(i)", "I*sinh(1)"),
        ("sqrt(1+i)^2", "1 + I"),
    ],
)
def test_complex_calculator_exact_and_reuse(source, expected):
    request = CalculationRequest(source, Op.CALCULATOR_COMPLEX)
    result = calculate(request)
    assert result.status == Status.EXACT
    assert result.text == expected
    assert len(result.complex_parts) == 4
    assert decode_result(encode_result(result)) == result
    if result.reuse_expression:
        assert calculate(replace(request, expression=result.reuse_expression)).text == result.text


@pytest.mark.parametrize("source", ["arg(0)", "ln(0)", "1/(i-i)", "0^0", "tan(pi/2)"])
def test_complex_undefined(source):
    assert calculate(CalculationRequest(source, Op.CALCULATOR_COMPLEX)).status == Status.UNDEFINED


def test_complex_modes_are_isolated_and_polar_is_explicit():
    assert calculate(CalculationRequest("sqrt(-1)", Op.SCIENTIFIC)).status == Status.UNDEFINED
    assert calculate(CalculationRequest("sqrt(-1)", Op.COMPLEX)).status == Status.INVALID
    result = calculate(CalculationRequest("3+4i", Op.CALCULATOR_COMPLEX))
    assert "Magnitude: 5" in result.note and "atan(4/3)" in result.note
    result = calculate(CalculationRequest("0", Op.CALCULATOR_COMPLEX))
    assert "undefined" in result.note
    assert calculate(CalculationRequest("i^33", Op.CALCULATOR_COMPLEX)).status == Status.INVALID


@pytest.mark.parametrize(
    ("source", "bits", "signed", "expected"),
    [
        ("0xFF+1", 8, False, "0"),
        ("127+1", 8, True, "-128"),
        ("0xFF", 8, True, "-1"),
        ("0xFF", 8, False, "255"),
        ("~0", 16, False, "65535"),
        ("0xA ^ 0b1100", 8, False, "6"),
        ("0xF0 & 0b10101111", 8, False, "160"),
        ("0o10 | 0b1", 8, True, "9"),
        ("1 << 7", 8, True, "-128"),
        ("0x80 >> 1", 8, True, "-64"),
        ("0x80 >> 1", 8, False, "64"),
        ("-7/3", 32, True, "-2"),
        ("-7%3", 32, True, "-1"),
        ("-128/-1", 8, True, "-128"),
        ("0xffffffffffffffff+1", 64, False, "0"),
        ("0x8000000000000000>>63", 64, True, "-1"),
    ],
)
def test_programmer_arithmetic(source, bits, signed, expected):
    request = CalculationRequest(source, Op.PROGRAMMER, word_size=bits, signed=signed)
    result = calculate(request)
    assert result.status == Status.EXACT
    assert result.text == expected
    assert "HEX: 0x" in result.note and "OCT: 0o" in result.note and "BIN: 0b" in result.note
    assert calculate(replace(request, expression=result.reuse_expression)).text == expected
    assert decode_result(encode_result(result)) == result


@pytest.mark.parametrize(
    ("source", "status"),
    [
        ("1/0", Status.UNDEFINED),
        ("1%0", Status.UNDEFINED),
        ("1<<8", Status.INVALID),
        ("1>>-1", Status.INVALID),
        ("256", Status.LIMIT),
        ("0x100", Status.LIMIT),
        ("2**3", Status.INVALID),
        ("1.5", Status.INVALID),
        ("__import__('os')", Status.INVALID),
        ("0xff.__class__", Status.INVALID),
        ("True", Status.INVALID),
        ("1<2", Status.INVALID),
    ],
)
def test_programmer_invalid(source, status):
    assert calculate(CalculationRequest(source, Op.PROGRAMMER, word_size=8)).status == status


def test_programmer_answer_and_scientific_power_are_distinct():
    assert resolve_programmer_answer("Ans ^ 1", "15") == "(15) ^ 1"
    assert calculate(CalculationRequest("2^3")).text == "8"
    assert calculate(CalculationRequest("2^3", Op.PROGRAMMER)).text == "1"


@pytest.mark.parametrize(
    "calculation",
    [
        CalculationRequest("sqrt(-2)", Op.CALCULATOR_COMPLEX),
        CalculationRequest("0xff", Op.PROGRAMMER, word_size=8, signed=False),
    ],
)
def test_modes_history_document_and_transport(calculation):
    request = calculation
    assert workspace_for(request.operation) == "calculator"
    assert decode_request(encode_request(request)) == request
    raw = encode_saved_request(request)
    assert json.loads(raw)["document_version"] == 18
    assert decode_saved_request(raw) == request
    with pytest.raises(SavedRequestError):
        encode_saved_request(request, legacy=True)
    store = PreviewStore(":memory:")
    try:
        store.record(request, calculate(request))
        assert store.entries("history")[0].request == request
        store.save_preset("Example", request)
        assert store.entries("preset")[0].request == request
    finally:
        store.close()


def test_word_validation_and_legacy_documents_unchanged():
    for invalid in (
        CalculationRequest("1", Op.PROGRAMMER, word_size=31),
        CalculationRequest("1", Op.PROGRAMMER, signed=1),
        CalculationRequest("1", Op.SCIENTIFIC, word_size=8),
    ):
        assert calculate(invalid).status == Status.INVALID
        with pytest.raises(ProtocolError):
            decode_request(encode_request(invalid))
        with pytest.raises(SavedRequestError):
            encode_saved_request(invalid)
    raw = json.loads(encode_saved_request(CalculationRequest("1")))
    assert raw["document_version"] == 1
    assert "word_size" not in raw["calculation"]
    assert "signed" not in raw["calculation"]


def test_notation_uses_exact_or_cached_values():
    assert decimal_representation("12345", "", 6, "scientific") == ("1.2345E+4", False)
    assert decimal_representation("12345", "", 6, "engineering") == ("12.345E+3", False)
    assert decimal_representation("1/3000", "", 6, "engineering") == ("333.333E-6", True)
    assert decimal_representation("0", "", 12, "engineering") == ("0E+0", False)
