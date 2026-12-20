"""Graph sampling, numerical validity and discontinuity regression tests."""

import math

import pytest
from sympy import Interval, Union

from mathforge.application.calculator import (
    CalculationOperation as Op,
)
from mathforge.application.calculator import CalculationRequest, calculate
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.application.protocol import MAX_RESPONSE_BYTES, decode_result, encode_result
from mathforge.engine.graphing import MAX_GRAPH_POINTS, sample_graph


def points(series):
    return [point for segment in series.segments for point in segment]


@pytest.mark.parametrize(
    ("expression", "function"),
    [
        ("x^2-2*x+1", lambda x: x * x - 2 * x + 1),
        ("sin(x)", math.sin),
        ("cos(x)", math.cos),
        ("exp(x)", math.exp),
        ("2/3", lambda x: 2 / 3),
        ("sqrt(x^2+1)", lambda x: math.sqrt(x * x + 1)),
    ],
)
def test_graph_samples_match_independent_math(expression, function):
    (series,) = sample_graph((expression,), -4, 4)
    assert len(series.segments) == 1
    assert points(series)[0][0] == -4
    assert points(series)[-1][0] == 4
    assert all(y == pytest.approx(function(x)) for x, y in points(series))


@pytest.mark.parametrize(
    ("expression", "pole"),
    [
        ("1/x", 0),
        ("1/(x-0.123)", 0.123),
        ("(x^2-1)/(x-1)", 1),
        ("x/x", 0),
        ("1/x-1/x", 0),
        ("sin(1/x)", 0),
    ],
)
def test_graph_does_not_connect_across_poles_or_cancelled_holes(expression, pole):
    (series,) = sample_graph((expression,), -3, 3)
    assert len(series.segments) == 2
    assert series.segments[0][-1][0] < pole < series.segments[1][0][0]
    assert all(x != pole for x, _ in points(series))


def test_periodic_poles_are_separated():
    (series,) = sample_graph(("tan(x)",), -10, 10)
    assert len(series.segments) == 7
    for pole in (math.pi / 2 + k * math.pi for k in range(-3, 3)):
        assert all(not segment[0][0] < pole < segment[-1][0] for segment in series.segments)


@pytest.mark.parametrize(
    ("expression", "boundary", "closed"),
    [
        ("sqrt(x)", 0, True),
        ("log(x)", 0, False),
        ("x^(1/3)", 0, True),
    ],
)
def test_real_domain_bounds(expression, boundary, closed):
    (series,) = sample_graph((expression,), -4, 4)
    assert len(series.segments) == 1
    assert all(x >= boundary if closed else x > boundary for x, _ in points(series))
    if closed:
        assert points(series)[0][0] == boundary


def test_original_complex_guard_is_independently_sampled():
    (series,) = sample_graph(("sqrt(-x^2)-sqrt(-x^2)",), -4, 4)
    assert points(series) == [(0.0, 0.0)]
    assert series.note


def test_restricted_domain_can_have_no_visible_points():
    (series,) = sample_graph(("sqrt(x)",), -5, -1)
    assert not series.segments
    assert "No finite real" in series.note


def test_disconnected_real_domain():
    (series,) = sample_graph(("sqrt(x^2-1)",), -3, 3)
    assert len(series.segments) == 2
    assert series.segments[0][-1][0] == -1
    assert series.segments[1][0][0] == 1


@pytest.mark.parametrize(
    ("functions", "lower", "upper", "status"),
    [
        ((), -1, 1, Status.INVALID),
        (("x",) * 5, -1, 1, Status.LIMIT),
        (("x+y",), -1, 1, Status.INVALID),
        (("open(x)",), -1, 1, Status.INVALID),
        (("x",), 1, -1, Status.INVALID),
        (("x",), 0, 0.00001, Status.INVALID),
        (("x",), -10001, 1, Status.INVALID),
        (("x",), -1, float("inf"), Status.INVALID),
        (("x",), float("nan"), 1, Status.INVALID),
        (("x",), True, 5, Status.INVALID),
        (("1/0",), -1, 1, Status.UNDEFINED),
    ],
)
def test_graph_rejections(functions, lower, upper, status):
    result = calculate(
        CalculationRequest(
            "", Op.GRAPH, graph_functions=functions, graph_lower=lower, graph_upper=upper
        )
    )
    assert result.status is status
    assert not result.graph_series


def test_four_curves_fit_protocol_budget():
    request = CalculationRequest(
        "", Op.GRAPH, graph_functions=("sin(x)", "cos(x)", "tan(x)", "exp(x)")
    )
    result = calculate(request)
    assert result.status is Status.APPROXIMATE
    assert len(result.graph_series) == 4
    payload = encode_result(result)
    assert len(payload) < MAX_RESPONSE_BYTES
    assert decode_result(payload) == result
    for series in result.graph_series:
        assert len(points(series)) <= MAX_GRAPH_POINTS


def test_graph_limits_large_ordinates():
    (series,) = sample_graph(("exp(x)",), 50, 60)
    assert not series.segments
    assert series.note


def test_error_identifies_function():
    result = calculate(CalculationRequest("", Op.GRAPH, graph_functions=("x", "y")))
    assert result.status is Status.INVALID
    assert "Function 2" in result.text


def test_minimum_width_allows_decimal_roundoff():
    (series,) = sample_graph(("x",), 1, 1.001)
    assert points(series)


def test_component_budget(monkeypatch):
    # Exercise the bound directly without running an expensive symbolic solve
    # in the test process (the real graph worker has a deadline).
    from mathforge.engine import graphing

    domain = Union(*(Interval(index / 10, index / 10 + 0.01) for index in range(49)))
    monkeypatch.setattr(graphing, "real_continuous_domain", lambda *_args: domain)
    result = calculate(CalculationRequest("", Op.GRAPH, graph_functions=("x",)))
    assert result.status is Status.LIMIT
    assert "Too many domain components" in result.text
