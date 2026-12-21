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
