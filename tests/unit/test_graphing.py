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
from mathforge.engine.graphing import MAX_GRAPH_FUNCTIONS, MAX_GRAPH_POINTS, sample_graph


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
    if expression == "sin(1/x)":
        # A bounded sampler can deliberately leave unresolved gaps near the pole.
        assert len(series.segments) >= 2
        assert "Underresolved" in series.note
    else:
        assert len(series.segments) == 2
    assert any(segment[-1][0] < pole for segment in series.segments)
    assert any(segment[0][0] > pole for segment in series.segments)
    assert all(not segment[0][0] <= pole <= segment[-1][0] for segment in series.segments)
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
        (("x",) * (MAX_GRAPH_FUNCTIONS + 1), -1, 1, Status.LIMIT),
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


def test_ten_curves_fit_protocol_budget():
    request = CalculationRequest(
        "",
        Op.GRAPH,
        graph_functions=(
            "sin(x)",
            "cos(x)",
            "tan(x)",
            "exp(x)",
            "x",
            "x^2",
            "sqrt(x)",
            "1/x",
            "abs(x)",
            "log(x)",
        ),
    )
    result = calculate(request)
    assert result.status is Status.APPROXIMATE
    assert len(result.graph_series) == 10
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
    assert result.status is Status.APPROXIMATE
    assert result.graph_series[0].segments
    assert "Unknown name" in result.graph_series[1].error
    assert not result.graph_series[1].segments
    assert decode_result(encode_result(result)) == result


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


def test_v1_alias_counterexample_resolves_full_amplitude_and_interpolation():
    (series,) = sample_graph(("sin(192*pi*x)",), -1, 1)
    assert not series.underresolved
    assert len(series.segments) == 1
    assert max(y for _, y in points(series)) == pytest.approx(1, abs=1e-10)
    assert min(y for _, y in points(series)) == pytest.approx(-1, abs=1e-10)
    for (a, ya), (b, yb) in zip(series.segments[0], series.segments[0][1:], strict=False):
        midpoint = (a + b) / 2
        assert abs(math.sin(192 * math.pi * midpoint) - (ya + yb) / 2) <= 0.02


def test_excessive_frequency_is_omitted_not_drawn_as_false_line():
    result = calculate(
        CalculationRequest(
            "",
            Op.GRAPH,
            graph_functions=("sin(100000*pi*x)", "x"),
            graph_lower=-1,
            graph_upper=1,
        )
    )
    unresolved, ordinary = result.graph_series
    assert unresolved.underresolved and not unresolved.segments
    assert "narrower" in unresolved.note
    assert "could not be resolved" in result.note
    assert ordinary.segments and not ordinary.underresolved
    assert decode_result(encode_result(result)) == result


def test_zoom_recovers_a_frequency_limited_curve():
    (series,) = sample_graph(("sin(100000*pi*x)",), 0, 0.001)
    assert not series.underresolved
    assert max(y for _, y in points(series)) == pytest.approx(1, abs=1e-5)
    assert min(y for _, y in points(series)) == pytest.approx(-1, abs=1e-5)


@pytest.mark.parametrize(
    ("expr", "oracle", "span"),
    [
        ("sin(x)", math.sin, 2),
        ("x^2", lambda x: x * x, 16),
        ("abs(x)", abs, 4),
        ("exp(x)", math.exp, math.exp(4) - math.exp(-4)),
    ],
)
def test_smooth_curve_chords_match_independent_midpoint_oracle(expr, oracle, span):
    (series,) = sample_graph((expr,), -4, 4)
    assert not series.underresolved
    for (a, ya), (b, yb) in zip(series.segments[0], series.segments[0][1:], strict=False):
        assert abs(oracle((a + b) / 2) - (ya + yb) / 2) <= 0.01 * span


def test_evaluation_and_point_budgets_are_bounded(monkeypatch):
    from mathforge.engine import graphing

    count = 0
    original = graphing._value

    def tracked(*args):
        nonlocal count
        count += 1
        return original(*args)

    monkeypatch.setattr(graphing, "_value", tracked)
    (series,) = sample_graph(("sin(1/x)",), -3, 3)
    assert count <= graphing.MAX_EVALUATIONS
    assert len(points(series)) <= MAX_GRAPH_POINTS
    assert series.underresolved


def test_narrow_peak_does_not_bridge_unresolved_interval():
    (series,) = sample_graph(("exp(-1000000*(x-0.123)^2)",), -1, 1)
    assert series.underresolved
    assert all(not segment[0][0] < 0.123 < segment[-1][0] for segment in series.segments)


def test_maximum_ten_curve_payload_fits_transport_budget():
    from mathforge.application.calculator import CalculationResult
    from mathforge.engine.graphing import GraphSeries

    segment = tuple(
        (i * 0.000123456789123, (-1) ** i * 123456789.12345679) for i in range(MAX_GRAPH_POINTS)
    )
    curves = tuple(GraphSeries(f"x+{i}", (segment,)) for i in range(MAX_GRAPH_FUNCTIONS))
    result = CalculationResult(Status.APPROXIMATE, "Sampled graph", graph_series=curves)
    payload = encode_result(result)
    assert len(payload) < MAX_RESPONSE_BYTES
    assert decode_result(payload) == result


def test_repeated_continuity_guards_are_checked_once(monkeypatch):
    from sympy import Symbol, tan

    from mathforge.engine import functions

    x = Symbol("x", real=True)
    parsed = functions.ParsedFunction(tan(x), (tan(x), tan(x)))
    original = functions.continuous_domain
    calls = []

    def tracked(expression, variable, domain):
        calls.append(expression)
        return original(expression, variable, domain)

    monkeypatch.setattr(functions, "continuous_domain", tracked)
    domain = functions.real_continuous_domain(parsed, x, Interval(-4, 4))
    assert calls == [tan(x)]
    assert domain == original(tan(x), x, Interval(-4, 4))
