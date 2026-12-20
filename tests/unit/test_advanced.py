"""Exact advanced operations, numerical distinction and real domain checks."""

import math

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationResult, calculate
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.application.protocol import decode_result, encode_result


@pytest.mark.parametrize(
    ("expression", "point", "direction", "expected"),
    [
        ("(sin(x)-x)/x^3", "0", "both", "-1/6"),
        ("(exp(x)-1-x)/x^2", "0", "both", "1/2"),
        ("(1-cos(x))/x^2", "0", "both", "1/2"),
        ("log(x)/x", "oo", "both", "0"),
        ("(3*x^2+1)/(2*x^2+1)", "oo", "both", "3/2"),
        ("(sqrt(1+x)-1)/x", "0", "both", "1/2"),
        ("sinh(x)/x", "0", "both", "1"),
        ("(x^2+sin(x))/(exp(x)-1)", "oo", "both", "0"),
    ],
)
def test_checked_lhopital(expression, point, direction, expected):
    result = calculate(
        CalculationRequest(expression, Op.LIMIT_LHOPITAL, point=point, direction=direction)
    )
    assert result.status is Status.EXACT, result
    assert result.text == expected
    assert "L'Hôpital" in result.note


@pytest.mark.parametrize(
    ("expression", "point", "direction", "expected"),
    [
        ("(sin(x)/x)^(1/x^2)", "0", "both", "exp(-1/6)"),
        ("(1+1/x)^x", "oo", "both", "E"),
        ("x*sin(1/x)", "0", "both", "0"),
        ("(tan(x)-sin(x))/x^3", "0", "both", "1/2"),
        ("x*log(x)", "0", "right", "0"),
        ("sqrt(x^2+x)-x", "oo", "both", "1/2"),
        ("sinh(x)/x", "0", "both", "1"),
    ],
)
def test_advanced_automatic_limits(expression, point, direction, expected):
    result = calculate(CalculationRequest(expression, Op.LIMIT, point=point, direction=direction))
    assert (result.status, result.text) == (Status.EXACT, expected)


@pytest.mark.parametrize(
    ("expression", "point", "direction"),
    [
        ("sqrt(-x^2)", "0", "both"),
        ("sqrt(-x^2)-sqrt(-x^2)", "0", "right"),
        ("log(x)", "0", "left"),
        ("abs(x)/x", "0", "both"),
        ("1/x", "0", "both"),
    ],
)
def test_false_real_limits_rejected(expression, point, direction):
    assert (
        calculate(CalculationRequest(expression, Op.LIMIT, point=point, direction=direction)).status
        is Status.UNDEFINED
    )


@pytest.mark.parametrize("expression", ["1/x", "x^2", "x*log(x)"])
def test_lhopital_not_applied_to_nonquotient_or_nonindeterminate(expression):
    result = calculate(
        CalculationRequest(expression, Op.LIMIT_LHOPITAL, point="0", direction="right")
    )
    assert result.status is Status.UNEVALUATED
    assert "conditions" in result.note


def test_repeated_rule_step_count():
    result = calculate(CalculationRequest("(sin(x)-x)/x^3", Op.LIMIT_LHOPITAL, point="0"))
    assert "3, 3" in result.note


@pytest.mark.parametrize(
    ("expression", "operation", "options", "expected"),
    [
        ("exp(x)", Op.TAYLOR, {"point": "0", "order": 3}, "x**3/6 + x**2/2 + x + 1"),
        ("x^2", Op.SEQUENCE, {"lower": "1", "upper": "4"}, "(1, 4, 9, 16)"),
        ("x^2", Op.SUMMATION, {"lower": "1", "upper": "10"}, "385"),
        ("1,2,3;4,5,6", Op.VECTOR_DOT, {}, "32"),
        ("1,0,0;0,1,0", Op.VECTOR_CROSS, {}, "Matrix([[0], [0], [1]])"),
        ("3,4", Op.VECTOR_NORM, {}, "5"),
        ("(1+2*i)/(3-i)", Op.COMPLEX, {}, "1/10 + 7*I/10"),
        ("i^2", Op.COMPLEX, {}, "-1"),
        ("10,3", Op.COMBINATIONS, {}, "120"),
        ("10,3", Op.PERMUTATIONS, {}, "720"),
        ("1,2,3,4,5", Op.STATISTICS, {}, "(5, 3, 3, 2, sqrt(2), 1, 5)"),
    ],
)
def test_exact_advanced_tools(expression, operation, options, expected):
    result = calculate(CalculationRequest(expression, operation, **options))
    assert (result.status, result.text) == (Status.EXACT, expected)


@pytest.mark.parametrize(
    ("expression", "operation", "options"),
    [
        ("sqrt(x^2)", Op.TAYLOR, {"point": "0", "order": 3}),
        ("sqrt(-x^2)", Op.TAYLOR, {"point": "0", "order": 3}),
        ("x/x", Op.SUMMATION, {"lower": "-1", "upper": "1"}),
        ("2,1;3", Op.VECTOR_DOT, {}),
        ("1,2;3,4", Op.VECTOR_CROSS, {}),
        ("1/0", Op.COMPLEX, {}),
        ("i^(1/2)", Op.COMPLEX, {}),
        ("__import__('os')", Op.COMPLEX, {}),
        ("2,3", Op.COMBINATIONS, {}),
        ("1,,2", Op.STATISTICS, {}),
        ("x", Op.SUMMATION, {"lower": "1", "upper": "201"}),
        ("1/x", Op.NUMERIC_INTEGRAL, {"lower": "-1", "upper": "1"}),
        ("x/x", Op.NUMERIC_ROOT, {"lower": "-1", "upper": "1"}),
        ("x^2+1", Op.NUMERIC_ROOT, {"lower": "-1", "upper": "1"}),
        ("1/x", Op.NUMERIC_ROOT, {"lower": "-1", "upper": "1"}),
    ],
)
def test_advanced_invalid_or_unverified(expression, operation, options):
    result = calculate(CalculationRequest(expression, operation, **options))
    assert result.status in (Status.INVALID, Status.UNDEFINED, Status.LIMIT), result


def test_numerical_integral_and_root_labeled_approximate():
    integral = calculate(CalculationRequest("exp(-x^2)", Op.NUMERIC_INTEGRAL, lower="0", upper="1"))
    root = calculate(CalculationRequest("cos(x)-x", Op.NUMERIC_ROOT, lower="0", upper="1"))
    assert integral.status is Status.APPROXIMATE
    assert float(integral.text) == pytest.approx(0.746824132812427, abs=1e-12)
    assert root.status is Status.APPROXIMATE
    assert math.cos(float(root.text)) == pytest.approx(float(root.text), abs=1e-9)
    for result in (integral, root):
        assert decode_result(encode_result(result)) == result
        assert not result.graph_series


def test_invalid_canceled_domain_definite_integral():
    result = calculate(
        CalculationRequest("sqrt(-x^2)-sqrt(-x^2)", Op.DEFINITE_INTEGRAL, lower="-1", upper="1")
    )
    assert result.status is Status.UNEVALUATED


def test_approximate_scalar_protocol():
    result = CalculationResult(Status.APPROXIMATE, "0.123")
    assert decode_result(encode_result(result)) == result


def test_five_repeated_lhopital_applications():
    result = calculate(
        CalculationRequest("(exp(x)-1-x-x^2/2-x^3/6-x^4/24)/x^5", Op.LIMIT_LHOPITAL, point="0")
    )
    assert (result.status, result.text) == (Status.EXACT, "1/120")
    assert "5, 5" in result.note
