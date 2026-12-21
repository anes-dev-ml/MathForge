"""Mathematical and wire-format regressions for transient visual calculus."""

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import (
    CalculationRequest,
    calculate,
)
from mathforge.application.calculator import (
    CalculationStatus as Status,
)
from mathforge.application.protocol import decode_result, encode_result
from mathforge.engine.graph_calculus import GraphCalculusOperation as Mode
from mathforge.engine.graph_calculus import visual_calculus
from mathforge.engine.parsing import InvalidExpression, UndefinedExpression


def test_derivative_symbolic_samples_and_hole():
    result = visual_calculus("(x^2-1)/(x-1)", Mode.DERIVATIVE, -3, 3)
    assert "Derivative (order 1):" in result.text
    series = result.series[0]
    assert len(series.segments) == 2
    assert all(not segment[0][0] <= 1 <= segment[-1][0] for segment in series.segments)
    assert all(y == pytest.approx(1) for segment in series.segments for _, y in segment)
    result = visual_calculus("y=x^3", Mode.DERIVATIVE, -3, 3, order=2)
    assert result.text.endswith("6*x")
    assert all(
        y == pytest.approx(6 * x) for segment in result.series[0].segments for x, y in segment
    )


def test_tangent_exact_rational_and_anchor():
    result = visual_calculus("x^2", Mode.TANGENT, -3, 3, point="1/2")
    assert "f(x) = 1/4; slope = 1; tangent y = x - 1/4" in result.text
    line, anchor = result.series
    assert anchor.segments == (((0.5, 0.25),),)
    assert all(y == pytest.approx(x - 0.25) for segment in line.segments for x, y in segment)


@pytest.mark.parametrize(
    ("source", "point"), [("abs(x)", "0"), ("sqrt(x)", "0"), ("(x^2-1)/(x-1)", "1"), ("1/x", "0")]
)
def test_tangent_rejects_nondifferentiable_or_undefined_points(source, point):
    with pytest.raises(UndefinedExpression):
        visual_calculus(source, Mode.TANGENT, -3, 3, point=point)


def test_tangent_outside_view_is_retained_and_implicit_rejected():
    result = visual_calculus("x^2", Mode.TANGENT, -3, 3, point="4")
    line, anchor = result.series
    assert anchor.segments == (((4.0, 16.0),),)
    assert all(y == pytest.approx(8 * x - 16) for segment in line.segments for x, y in segment)
    with pytest.raises(InvalidExpression):
        visual_calculus("x^2+y^2=1", Mode.DERIVATIVE, -3, 3)


def test_signed_integral_and_shading_clipping():
    result = visual_calculus("x", Mode.INTEGRAL, -1, 1, lower="-2", upper="2")
    assert result.text == "Signed integral: 0"
    positive, negative = result.series
    assert positive.expression == "Positive integrand"
    assert negative.expression == "Negative integrand"
    for series, sign in ((positive, 1), (negative, -1)):
        for polygon in series.regions:
            ring = polygon[0]
            assert ring[0] == ring[-1]
            assert all(-1 <= x <= 1 and sign * y >= 0 for x, y in ring)
    reversed_result = visual_calculus("x^2", Mode.INTEGRAL, -3, 3, lower="2", upper="0")
    assert reversed_result.text == "Signed integral: -8/3"
    assert "Reversed" in reversed_result.note


@pytest.mark.parametrize("source", ["1/x", "(x^2-1)/(x-1)", "tan(x)"])
def test_improper_or_discontinuous_integral_refused(source):
    with pytest.raises(UndefinedExpression):
        visual_calculus(source, Mode.INTEGRAL, -3, 3, lower="-2", upper="2")


@pytest.mark.parametrize(
    ("op", "kwargs"),
    [
        (Op.GRAPH_DERIVATIVE, {"order": 3}),
        (Op.GRAPH_TANGENT, {"point": "1"}),
        (Op.GRAPH_INTEGRAL, {"lower": "-2", "upper": "3"}),
    ],
)
def test_visual_calculus_transport(op, kwargs):
    request = CalculationRequest("x^3", op, **kwargs)
    result = calculate(request)
    assert result.status is Status.APPROXIMATE
    assert result.graph_series
    assert decode_result(encode_result(result)) == result


def test_integral_outside_view_reports_value_without_shading():
    result = visual_calculus("x^2", Mode.INTEGRAL, -3, -1, lower="0", upper="2")
    assert result.text == "Signed integral: 8/3"
    assert not result.series
    assert "No nonzero visible interval" in result.note


@pytest.mark.parametrize(
    ("first", "second", "lower", "upper", "expected", "regions"),
    [
        ("x", "x^2", "0", "1", "1/6", 1),
        ("x", "0", "-1", "1", "1", 2),
        ("x", "0", "1", "-1", "1", 2),
        ("sin(x)", "0", "-pi", "pi", "4", 2),
        ("x^2", "2", "-2", "2", "-8/3 + 16*sqrt(2)/3", 3),
        ("x^2", "0", "-1", "1", "2/3", 2),
        ("x", "x", "-1", "1", "0", 0),
        ("x", "0", "1", "1", "0", 0),
    ],
)
def test_geometric_area_exact_and_intersection_regions(
    first, second, lower, upper, expected, regions
):
    result = visual_calculus(first, Mode.AREA, -4, 4, second=second, lower=lower, upper=upper)
    assert result.text == f"Area between curves: {expected}"
    assert sum(len(curve.regions) for curve in result.series) == regions
    for curve in result.series:
        for (ring,) in curve.regions:
            assert ring[0] == ring[-1]
            n = (len(ring) - 1) // 2
            top, bottom = ring[:n], tuple(reversed(ring[n:-1]))
            assert all(x == u and y >= v for (x, y), (u, v) in zip(top, bottom, strict=True))


def test_area_nonzero_baseline_and_view_clipping():
    result = visual_calculus("x+5", Mode.AREA, 0.25, 0.75, second="5", lower="0", upper="1")
    assert result.text == "Area between curves: 1/2"
    assert all(
        0.25 <= x <= 0.75 and 5 <= y <= 6 for (ring,) in result.series[0].regions for x, y in ring
    )


@pytest.mark.parametrize("source", ["1/x", "(x^2-1)/(x-1)", "sqrt(x)"])
def test_area_rejects_domain_break_in_either_curve(source):
    for first, second in ((source, "0"), ("0", source)):
        with pytest.raises(UndefinedExpression):
            visual_calculus(first, Mode.AREA, -2, 2, second=second, lower="-2", upper="2")


def test_area_rejects_implicit_second_curve_and_missing_second_request():
    with pytest.raises(InvalidExpression):
        visual_calculus("x", Mode.AREA, -2, 2, second="x^2+y^2=1", lower="0", upper="1")
    assert calculate(CalculationRequest("x", Op.GRAPH_AREA)).status is Status.INVALID


def test_area_protocol_and_outside_view():
    request = CalculationRequest("x", Op.GRAPH_AREA, graph_functions=("x^2",), lower="0", upper="1")
    result = calculate(request)
    assert result.status is Status.APPROXIMATE
    assert result.text == "Area between curves: 1/6"
    assert decode_result(encode_result(result)) == result
    outside = visual_calculus("x", Mode.AREA, 2, 3, second="x^2", lower="0", upper="1")
    assert outside.text == result.text
    assert not outside.series


def test_area_over_intersection_budget_has_no_false_result_or_shading():
    result = visual_calculus("sin(100*x)", Mode.AREA, -2, 2, second="0", lower="-2", upper="2")
    assert result.text == "Area not evaluated exactly."
    assert not result.series
    assert "intersections" in result.note


def test_area_preserves_exact_result_if_shading_cannot_be_resolved(monkeypatch):
    import mathforge.engine.graph_calculus as engine

    def fail_sampling(*args, **kwargs):
        raise InvalidExpression("Sampling unavailable")

    monkeypatch.setattr(engine, "sample_parsed_function", fail_sampling)
    result = visual_calculus("x", Mode.AREA, -2, 2, second="0", lower="-1", upper="1")
    assert result.text == "Area between curves: 1"
    assert not result.series
    assert "Shading omitted" in result.note


def test_area_does_not_invent_exact_result_on_symbolic_integration_failure(monkeypatch):
    from sympy import Integral

    import mathforge.engine.graph_calculus as engine

    monkeypatch.setattr(engine, "integrate", lambda f, limits: Integral(f, limits))
    result = visual_calculus("x", Mode.AREA, -2, 2, second="0", lower="-1", upper="1")
    assert result.text == "Area not evaluated exactly."
    assert result.series
