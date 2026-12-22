"""Surface sampling, validated mesh transport and domain gaps."""

import json
from dataclasses import asdict, replace

import pytest

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationStatus,
    calculate,
)
from mathforge.application.protocol import (
    PROTOCOL_VERSION,
    ProtocolError,
    decode_request,
    decode_result,
    encode_request,
    encode_result,
)
from mathforge.engine.parsing import InvalidExpression
from mathforge.engine.surfaces import SURFACE_SIZE, sample_surface


@pytest.mark.parametrize(
    ("source", "center"),
    [
        ("sin(x)*cos(y)", 0),
        ("z = x^2-y^2", 0),
        ("3", 3),
        ("exp(-(x^2+y^2))", 1),
        ("2xy+1", 1),
        ("sqrt(x^2+y^2)", 0),
    ],
)
def test_surface_values(source, center):
    mesh = sample_surface(source, -4, 4, -4, 4)
    assert mesh.values[SURFACE_SIZE // 2][SURFACE_SIZE // 2] == pytest.approx(center)
    assert sum(map(sum, mesh.cells)) == (SURFACE_SIZE - 1) ** 2


@pytest.mark.parametrize(
    "source", ["1/(x-y)", "(x-y)/(x-y)", "sqrt(4-x^2-y^2)", "tan(x)", "log(x)"]
)
def test_surface_omits_domain_gaps(source):
    mesh = sample_surface(source, -4, 4, -4, 4)
    assert 0 < sum(map(sum, mesh.cells)) < (SURFACE_SIZE - 1) ** 2
    if "x-y" in source:
        assert all(not mesh.cells[i][i] for i in range(SURFACE_SIZE - 1))
        assert mesh.values[SURFACE_SIZE // 2][SURFACE_SIZE // 2] is None


def test_surface_omits_pole_between_grid_points():
    mesh = sample_surface("1/(x-0.01)", -4, 4, -4, 4)
    assert all(not row[32] for row in mesh.cells)


@pytest.mark.parametrize("source", ["z+x", "x=y", "x^y", "sqrt(-1)", "1/0", "__import__(x)"])
def test_invalid_surface_requests(source):
    with pytest.raises(InvalidExpression):
        sample_surface(source, -4, 4, -4, 4)


def test_surface_protocol_roundtrip_and_safety():
    request = CalculationRequest("1/(x-y)", CalculationOperation.SURFACE)
    assert decode_request(encode_request(request)) == request
    result = calculate(request)
    assert result.status is CalculationStatus.APPROXIMATE
    assert decode_result(encode_result(result)) == result
    with pytest.raises(ProtocolError):
        encode_result(replace(result, status=CalculationStatus.EXACT))
    for field, value in (("cells", [[True]]), ("values", [[1]]), ("bounds", [0, 0, 0, 1])):
        data = asdict(result)
        data["surface"][field] = value
        raw = json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode()
        with pytest.raises(ProtocolError):
            decode_result(raw)
    data = asdict(result)
    data["surface"]["cells"] = [list(row) for row in data["surface"]["cells"]]
    data["surface"]["cells"][32][32] = True
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


@pytest.mark.parametrize("size", [65, 129, 257])
def test_surface_quality_transport_and_domain(size):
    request = CalculationRequest("1/(x-0.01)", CalculationOperation.SURFACE, surface_size=size)
    assert decode_request(encode_request(request)) == request
    result = calculate(request)
    assert result.status is CalculationStatus.APPROXIMATE
    mesh = result.surface
    assert len(mesh.values) == size
    assert len(mesh.cells) == size - 1
    assert all(not row[(size - 1) // 2] for row in mesh.cells)
    assert decode_result(encode_result(result)) == result


@pytest.mark.parametrize("size", [True, 0, 66, 513, 129.0])
def test_surface_rejects_unbounded_or_noninteger_quality(size):
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("x", CalculationOperation.SURFACE, surface_size=size))
    with pytest.raises((InvalidExpression, ValueError)):
        sample_surface("x", -5, 5, -5, 5, size=size)


def test_other_operations_cannot_request_high_surface_quality():
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("1", surface_size=129))


def test_surface_parameter_bindings_preserve_original_expression_and_domains():
    from mathforge.engine.surfaces import surface_parameter_names

    source = "z = a*x + b*y + c"
    assert surface_parameter_names(source) == frozenset("abc")
    request = CalculationRequest(
        source, CalculationOperation.SURFACE, surface_parameters=(20, -30, 45)
    )
    assert decode_request(encode_request(request)) == request
    result = calculate(request)
    assert result.surface.expression == source
    assert result.surface.values[32][32] == 4.5
    assert result.surface.values[-1][-1] == -5.5
    first = sample_surface("1/(x-a)", -2, 2, -2, 2, parameters=(5, 10, 0))
    assert all(not row[40] for row in first.cells)
    with pytest.raises(ProtocolError):
        encode_request(replace(request, surface_parameters=(True, 0, 0)))
    with pytest.raises(ProtocolError):
        encode_request(replace(request, surface_parameters=(10001, 0, 0)))
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("1", surface_parameters=(20, 0, 0)))
