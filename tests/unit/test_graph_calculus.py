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


def test_tangent_outside_view_and_implicit_rejected():
    with pytest.raises(InvalidExpression):
        visual_calculus("x^2", Mode.TANGENT, -3, 3, point="4")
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
