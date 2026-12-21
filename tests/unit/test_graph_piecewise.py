"""Restricted interval branches, endpoint geometry, and worker transport."""

from dataclasses import replace

import pytest

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationStatus,
    calculate,
)
from mathforge.application.protocol import ProtocolError, decode_result, encode_result
from mathforge.engine.graph_analysis import analyze_graph
from mathforge.engine.graphing import sample_graph
from mathforge.engine.parsing import CalculationLimit, InvalidExpression
from mathforge.engine.piecewise import normalize_piecewise


def test_jump_open_and_closed_endpoints():
    (curve,) = sample_graph(("piece(x^2,x<0;x+1,x>=0)",), -2, 2)
    assert curve.relation == "piecewise"
    assert curve.endpoints == ((0, 0, False), (0, 1, True))
    left, right = curve.segments
    assert all(x < 0 and y == pytest.approx(x * x) for x, y in left)
    assert all(x >= 0 and y == pytest.approx(x + 1) for x, y in right)
    assert right[0] == (0, 1)


def test_chain_gap_and_point_value():
    (curve,) = sample_graph(("piece(x,0<=x<1;5,x=1;x^2,2<x<=3)",), -4, 4)
    assert curve.endpoints == (
        (0, 0, True),
        (1, 1, False),
        (1, 5, True),
        (2, 4, False),
        (3, 9, True),
    )
    assert len(curve.segments) == 3
    assert curve.segments[1] == ((1, 5),)
    assert all(not 1 < x <= 2 for segment in curve.segments for x, _ in segment)


def test_shared_continuous_endpoint_filled_once():
    (curve,) = sample_graph(("piece(x,x<1;x^2,x>=1)",), -2, 2)
    assert curve.endpoints == ((1, 1, True),)


def test_reversed_comparison_and_unicode():
    assert (
        normalize_piecewise("piece(2x, -π≤x< a; 5, x=a)", parameters=True)
        == "piece(2*x,-pi<=x<a;5,x=a)"
    )
    (curve,) = sample_graph(("piece(x,0>x;1,0<=x)",), -2, 2)
    assert curve.endpoints == ((0, 0, False), (0, 1, True))


def test_no_false_marker_at_pole_and_hole():
    pole, hole = sample_graph(("piece(1/x,x<0;2,x>=0)", "piece((x^2-1)/(x-1),x<=1;1,x>1)"), -3, 3)
    assert pole.endpoints == ((0, 2, True),)
    assert hole.endpoints == ((1, 1, False), (1, 2, False))


def test_undefined_point_and_viewport_clipping():
    (curve,) = sample_graph(("piece(1/x,x=0;x^2,1<=x<=4)",), 2, 3)
    assert not curve.endpoints
    assert curve.segments[0][0] == (2, 4)
    assert curve.segments[0][-1] == (3, 9)


@pytest.mark.parametrize(
    "source",
    [
        "piece(x,x<=0;2,x>=0)",
        "piece(x,0<x<0)",
        "piece(x,x<0;x,x<-1)",
        "piece(x,x<1;2,x=0)",
        "piece(x,x+1<0)",
        "piece(x,0<x<y)",
        "piece(x,x==x)",
        "piece(x,0=x<2)",
        "piece(x,x<0)+1",
        "piece(__import__(x),x<0)",
        "piece(x,x<0;2)",
    ],
)
def test_unsupported_or_overlapping_conditions(source):
    with pytest.raises(InvalidExpression):
        sample_graph((source,), -2, 2)


def test_branch_count_budget():
    with pytest.raises(CalculationLimit):
        sample_graph(("piece(" + ";".join(f"x,x={i}" for i in range(9)) + ")",), -2, 2)


def test_worker_roundtrip_and_landmark_exclusion():
    sources = ("piece(x,x<0;2,x>=0)", "x^2-1", "polar(1,0,2*pi)")
    result = calculate(CalculationRequest("", CalculationOperation.GRAPH, graph_functions=sources))
    assert result.status is CalculationStatus.APPROXIMATE
    assert decode_result(encode_result(result)) == result
    points, partial = analyze_graph(sources, -2, 2)
    assert partial and {point.rows for point in points} == {(1,)}
    curve = result.graph_series[0]
    for endpoints in (((0, 0, 1),), ((0, 1e20, True),), ((0, 1, True), (0, 1, False))):
        with pytest.raises(ProtocolError):
            encode_result(replace(result, graph_series=(replace(curve, endpoints=endpoints),)))
    with pytest.raises(ProtocolError):
        encode_result(replace(result, graph_series=(replace(curve, relation="function"),)))


def test_point_only_and_negative_domain():
    (curve,) = sample_graph(("piece(7,x=0;sqrt(-x),x<0)",), -2, 2)
    assert curve.endpoints == ((0, 0, False), (0, 7, True))
    assert curve.segments[-1] == ((0, 7),)
