"""Implicit geometry is independent from the renderer and expression input safety."""

import json
from dataclasses import asdict

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate
from mathforge.application.protocol import (
    PROTOCOL_VERSION,
    ProtocolError,
    decode_result,
    encode_result,
)
from mathforge.engine.graphing import sample_graph


@pytest.mark.parametrize("source", ["x^2+y^2=25", "x^2/9+y^2/4=1", "x^2-y^2=1", "x=2"])
def test_contour_satisfies_equation(source):
    (curve,) = sample_graph((source,), -10, 10)
    assert curve.relation == "="
    assert curve.segments and not curve.regions
    for segment in curve.segments:
        for x, y in segment:
            if source == "x^2+y^2=25":
                assert x * x + y * y == pytest.approx(25, abs=0.02)
            elif source == "x^2/9+y^2/4=1":
                assert x * x / 9 + y * y / 4 == pytest.approx(1, abs=0.002)
            elif source == "x^2-y^2=1":
                assert x * x - y * y == pytest.approx(1, abs=0.02)
            else:
                assert x == pytest.approx(2)


def signed_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False)) / 2


def test_shaded_interior_and_exterior_preserve_holes():
    inside, outside, line = sample_graph(("x^2+y^2<=25", "x^2+y^2>=25", "y>0"), -10, 10)
    assert len(inside.regions) == 1 and len(inside.regions[0]) == 1
    outer, hole = outside.regions[0]
    assert signed_area(outer) * signed_area(hole) < 0
    assert abs(signed_area(outer) + signed_area(hole)) == pytest.approx(400 - 25 * 3.14159, abs=0.2)
    assert abs(signed_area(line.regions[0][0])) == pytest.approx(200)


def test_mixed_rows_unicode_and_alias_and_analysis():
    request = CalculationRequest(
        "", Op.GRAPH, graph_functions=("y=sin(x)", "y≤2x", "x^2+y^2=4", "1/x+y=0")
    )
    result = calculate(request)
    assert result.status is CalculationStatus.APPROXIMATE
    assert [s.relation for s in result.graph_series] == ["function", "<=", "=", "function"]
    assert result.graph_series[-1].error
    assert decode_result(encode_result(result)) == result
    analysis = calculate(
        CalculationRequest("", Op.GRAPH_ANALYSIS, graph_functions=request.graph_functions)
    )
    assert "Partial" in analysis.note
    assert {p.rows for p in analysis.graph_landmarks} == {(0,), (2,), (0, 2)}


@pytest.mark.parametrize(
    "source",
    [
        "x+y<1<2",
        "x^7+y=1",
        "1/x+y=0",
        "x/(x-x+1)+y=0",
        "sin(x)+y^2=2",
        "__import__(x)=y",
        "x^(-1)+y=0",
    ],
)
def test_unsupported_relations_do_not_break_other_rows(source):
    good, bad = sample_graph(("x", source), -2, 2)
    assert good.segments
    assert bad.error and not bad.segments and not bad.regions


def test_y_viewport_and_constant_regions():
    (curve,) = sample_graph(("x^2+y^2=25",), -10, 10, 0, 6)
    assert all(0 <= y <= 6 for segment in curve.segments for _, y in segment)
    full, empty = sample_graph(("1<=1", "1<1"), -2, 2, -3, 3)
    assert abs(signed_area(full.regions[0][0])) == pytest.approx(24)
    assert not empty.regions


@pytest.mark.parametrize(
    "value", [[], [[[0, 0], [1, 0], [1, 1], [0, 1]]], [[[0, 0], [1, 0], [1, 1], [0, True]]]]
)
def test_invalid_region_ring_rejected(value):
    result = calculate(CalculationRequest("", Op.GRAPH, graph_functions=("y>0",)))
    payload = asdict(result)
    payload["graph_series"][0]["regions"] = [value]
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": payload}).encode())


def test_coordinate_product_shorthand():
    (curve,) = sample_graph(("xy=1",), -3, 3)
    assert curve.relation == "="
    assert all(
        x * y == pytest.approx(1, abs=0.025) for segment in curve.segments for x, y in segment
    )


def test_rearranged_polynomial_is_explicit_without_changing_original_label():
    line, parabola, vertical, hyperbola = sample_graph(("x-y=2", "2y=x^2+1", "x=2", "xy=1"), -5, 5)
    assert line.expression == "x-y=2" and line.relation == "function"
    assert parabola.relation == "function"
    assert vertical.relation == hyperbola.relation == "="
    for curve, expected in ((line, lambda x: x - 2), (parabola, lambda x: (x * x + 1) / 2)):
        assert all(y == pytest.approx(expected(x)) for run in curve.segments for x, y in run)
