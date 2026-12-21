"""Parametric curves preserve parameter order, gaps and transport bounds."""

import math

import pytest

from mathforge.application.calculator import (
    CalculationOperation as Op,
)
from mathforge.application.calculator import (
    CalculationRequest,
    CalculationStatus,
    calculate,
)
from mathforge.application.protocol import ProtocolError, decode_result, encode_result
from mathforge.engine.graph_analysis import analyze_graph
from mathforge.engine.graphing import (
    MAX_GRAPH_POINTS,
    GraphSeries,
    normalize_parametric,
    sample_graph,
)
from mathforge.engine.parsing import InvalidExpression


def test_circle_closes_and_preserves_nonmonotonic_x():
    (curve,) = sample_graph(("param(cos(t),sin(t),0,2*pi)",), -1, 1)
    assert curve.relation == "parametric"
    assert not curve.underresolved
    (path,) = curve.segments
    assert path[0] == pytest.approx(path[-1])
    assert all(x * x + y * y == pytest.approx(1) for x, y in path)
    assert min(x for x, _ in path) <= -0.999
    assert max(y for _, y in path) >= 0.999
    assert path[1][0] < path[0][0]


def test_vertical_curve_and_constant_point():
    vertical, constant = sample_graph(("param(2,t,-1,1)", "param(2,3,0,1)"), -10, 10)
    assert all(x == 2 for segment in vertical.segments for x, _ in segment)
    assert vertical.segments[0][0] == (2, -1)
    assert vertical.segments[0][-1] == (2, 1)
    assert constant.segments == (((2.0, 3.0),),)


def test_parametric_interval_independent_of_viewport():
    source = "param(sin(3t),sin(2t),0,2pi)"
    (first,) = sample_graph((source,), -10, 10)
    (second,) = sample_graph((source,), 5, 7, 2, 3)
    assert first == second
    assert first.segments[0][0] == pytest.approx(first.segments[0][-1], abs=1e-10)


@pytest.mark.parametrize(
    "source", ["param(t,1/t,-1,1)", "param(1/t,t,-1,1)", "param(t,(t^2-1)/(t-1),0,2)"]
)
def test_discontinuity_breaks_parameter_path(source):
    (curve,) = sample_graph((source,), -10, 10)
    assert len(curve.segments) >= 2
    if source.startswith("param(t,1/t"):
        assert all(not run[0][0] < 0 < run[-1][0] for run in curve.segments)
    elif source.startswith("param(1/t"):
        assert all(not run[0][1] < 0 < run[-1][1] for run in curve.segments)
    else:
        assert all(not run[0][0] <= 1 <= run[-1][0] for run in curve.segments)


def test_real_domains_must_overlap():
    (curve,) = sample_graph(("param(sqrt(t),sqrt(-t),-1,1)",), -10, 10)
    assert curve.segments == (((0.0, 0.0),),)


@pytest.mark.parametrize(
    "source",
    [
        "param(t,t,0)",
        "param(t,t,1,0)",
        "param(t,t,0,0)",
        "param(t,t,0,10001)",
        "param(x,t,0,1)",
        "param(t,t,0,t)",
        "param(t,t,0,0.00001)",
        "param(__import__(t),t,0,1)",
        "param(t,t,0,1)+2",
    ],
)
def test_invalid_parameter_grammar_or_range(source):
    with pytest.raises(InvalidExpression):
        sample_graph((source,), -10, 10)


def test_high_frequency_is_not_misrepresented_as_a_path():
    (curve,) = sample_graph(("param(cos(10000*t),sin(t),0,2*pi)",), -10, 10)
    assert curve.underresolved
    assert not curve.segments


def test_mixed_rows_roundtrip_and_analysis_exclusion():
    sources = ("x^2-1", "param(cos(t),sin(t),0,2*pi)", "x^2+y^2=4")
    req = CalculationRequest("", Op.GRAPH, graph_functions=sources)
    result = calculate(req)
    assert result.status is CalculationStatus.APPROXIMATE
    assert tuple(curve.relation for curve in result.graph_series) == ("function", "parametric", "=")
    assert decode_result(encode_result(result)) == result
    landmarks, partial = analyze_graph(sources, -10, 10)
    assert partial
    assert {landmark.rows for landmark in landmarks} == {(0,), (2,), (0, 2)}
    assert len(result.graph_series[1].segments[0]) <= MAX_GRAPH_POINTS


def test_parameter_normalization_and_canvas_coordinate_budget():
    assert (
        normalize_parametric("param(2t, a sin(t), -π, 2π)", parameters=True)
        == "param(2*t,a*sin(t),-pi,2*pi)"
    )
    (curve,) = sample_graph(("param(10001+t,t,0,1)",), -10, 10)
    assert not curve.segments
    assert "out-of-range" in curve.note


def test_parametric_protocol_rejects_regions_and_accepts_descending_coordinates():
    from mathforge.application.calculator import CalculationResult

    curve = GraphSeries("param(-t,t,0,1)", (((0, 0), (-1, 1)),), relation="parametric")
    result = CalculationResult(CalculationStatus.APPROXIMATE, "Sampled", graph_series=(curve,))
    assert decode_result(encode_result(result)) == result
    from dataclasses import replace

    bad = replace(curve, regions=((((0, 0), (1, 0), (1, 1), (0, 0)),),))
    with pytest.raises(ProtocolError):
        encode_result(replace(result, graph_series=(bad,)))


def test_parametric_coordinate_values_follow_parameter():
    (curve,) = sample_graph(("param(exp(t),t,0,2)",), -10, 10)
    assert all(x == pytest.approx(math.exp(y)) for run in curve.segments for x, y in run)
