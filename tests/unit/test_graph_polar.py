"""Polar paths share the bounded parametric sampler and preserve radial domains."""

import math
from dataclasses import replace

import pytest

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
    calculate,
)
from mathforge.application.protocol import ProtocolError, decode_result, encode_result
from mathforge.engine.graph_analysis import analyze_graph
from mathforge.engine.graphing import GraphSeries, normalize_polar, sample_graph
from mathforge.engine.parsing import InvalidExpression


def test_circle_and_negative_radius():
    positive, negative = sample_graph(("polar(2,0,pi)", "polar(-2,0,pi)"), -3, 3)
    assert positive.relation == negative.relation == "polar"
    assert positive.segments[0][0] == (2, 0)
    assert negative.segments[0][0] == (-2, 0)
    for (x, y), (u, v) in zip(positive.segments[0], negative.segments[0], strict=True):
        assert (x, y) == pytest.approx((-u, -v))
        assert x * x + y * y == pytest.approx(4)


def test_spiral_and_view_independence():
    source = "polar(theta,0,4*pi)"
    (curve,) = sample_graph((source,), -2, 2)
    assert curve == sample_graph((source,), 10, 20, 1, 2)[0]
    path = curve.segments[0]
    radii = [math.hypot(x, y) for x, y in path]
    assert radii[0] == 0 and radii[-1] == pytest.approx(4 * math.pi)
    assert radii == sorted(radii)


def test_rose_and_aliases():
    first, second, third = sample_graph(
        ("polar(cos(5theta),0,2pi)", "polar(cos(5θ),0,2*pi)", "polar(cos(5t),0,2*pi)"), -2, 2
    )
    assert first.segments == second.segments == third.segments
    assert len(first.segments[0]) >= 385  # smooth double-traversed rose
    assert first.segments[0][0] == pytest.approx(first.segments[0][-1], abs=1e-10)
    assert normalize_polar("polar(a cos(θ), 0, b pi)", parameters=True) == "polar(a*cos(t),0,b*pi)"


def test_radial_pole_preserved_despite_cartesian_cancellation():
    (curve,) = sample_graph(("polar(1/cos(theta),0,pi)",), -5, 5)
    assert len(curve.segments) >= 2
    assert all(x == pytest.approx(1) for run in curve.segments for x, _ in run)
    assert all(
        not (min(y for _, y in run) < -1 and max(y for _, y in run) > 1) for run in curve.segments
    )


def test_radial_hole_and_real_domain():
    hole, root = sample_graph(
        ("polar((theta^2-1)/(theta-1),0,2)", "polar(sqrt(theta),-1,1)"), -3, 3
    )
    assert len(hole.segments) == 2
    assert len(root.segments) == 1
    assert root.segments[0][0] == (0, 0)
    assert root.segments[0][-1] == pytest.approx((math.cos(1), math.sin(1)))


def test_constant_zero_and_high_frequency_budget():
    point, unresolved = sample_graph(("polar(0,0,2*pi)", "polar(cos(10000*theta),0,2*pi)"), -2, 2)
    assert point.segments == (((0.0, 0.0),),)
    assert unresolved.underresolved and not unresolved.segments


@pytest.mark.parametrize(
    "source",
    [
        "polar(theta,0)",
        "polar(theta,1,0)",
        "polar(theta,0,0)",
        "polar(theta,0,10001)",
        "polar(theta,0,theta)",
        "polar(x,0,1)",
        "polar(theta,0,0.00001)",
        "polar(__import__(theta),0,1)",
        "polar(theta,0,1)+2",
    ],
)
def test_invalid_polar_grammar_or_range(source):
    with pytest.raises(InvalidExpression):
        sample_graph((source,), -2, 2)


def test_mixed_paths_protocol_and_analysis():
    sources = ("x^2-1", "param(t,t,0,1)", "polar(1,0,2*pi)", "x^2+y^2=4")
    result = calculate(CalculationRequest("", CalculationOperation.GRAPH, graph_functions=sources))
    assert result.status is CalculationStatus.APPROXIMATE
    assert tuple(curve.relation for curve in result.graph_series) == (
        "function",
        "parametric",
        "polar",
        "=",
    )
    assert decode_result(encode_result(result)) == result
    points, partial = analyze_graph(sources, -3, 3)
    assert partial and {point.rows for point in points} == {(0,), (3,), (0, 3)}
    curve = GraphSeries("polar(1,0,1)", (((1, 0), (0, 1)),), relation="polar")
    result = CalculationResult(CalculationStatus.APPROXIMATE, "Sampled", graph_series=(curve,))
    bad = replace(curve, regions=((((0, 0), (1, 0), (1, 1), (0, 0)),),))
    with pytest.raises(ProtocolError):
        encode_result(replace(result, graph_series=(bad,)))
