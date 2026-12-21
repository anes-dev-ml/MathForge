"""Real calculus correctness, safe grammar and conservative domain handling."""

import pytest

from mathforge.application.calculator import (
    CalculationOperation as Op,
)
from mathforge.application.calculator import (
    CalculationRequest,
    CalculationStatus,
    calculate,
)


@pytest.mark.parametrize(
    ("expression", "operation", "options", "expected"),
    [
        ("x^3", Op.DERIVATIVE, {}, "3*x**2"),
        ("sin(x)", Op.DERIVATIVE, {}, "cos(x)"),
        ("cos(x)", Op.DERIVATIVE, {"order": 2}, "-cos(x)"),
        ("t^4", Op.DERIVATIVE, {"variable": "t", "order": 3}, "24*t"),
        ("exp(x^2)", Op.DERIVATIVE, {}, "2*x*exp(x**2)"),
        ("ln(x)", Op.DERIVATIVE, {}, "1/x"),
        ("sqrt(x)", Op.DERIVATIVE, {}, "1/(2*sqrt(x))"),
        ("x^x", Op.DERIVATIVE, {}, "x**x*(log(x) + 1)"),
        ("0.1*x^2", Op.DERIVATIVE, {}, "x/5"),
        ("x*exp(x^2)", Op.ANTIDERIVATIVE, {}, "C + exp(x**2)/2"),
        ("1/x", Op.ANTIDERIVATIVE, {}, "C + log(Abs(x))"),
        ("sin(x)", Op.ANTIDERIVATIVE, {}, "C - cos(x)"),
        ("x^2", Op.DEFINITE_INTEGRAL, {"lower": "0", "upper": "1"}, "1/3"),
        ("sin(x)", Op.DEFINITE_INTEGRAL, {"lower": "0", "upper": "pi"}, "2"),
        ("cos(x)", Op.DEFINITE_INTEGRAL, {"lower": "pi/2", "upper": "0"}, "-1"),
        ("x^2", Op.DEFINITE_INTEGRAL, {"lower": "2", "upper": "2"}, "0"),
        ("sin(x)/x", Op.LIMIT, {"point": "0"}, "1"),
        ("tan(x)/x", Op.LIMIT, {"point": "0"}, "1"),
        ("(x^2-1)/(x-1)", Op.LIMIT, {"point": "1"}, "2"),
        ("1/x", Op.LIMIT, {"point": "oo"}, "0"),
        ("exp(x)", Op.LIMIT, {"point": "-oo"}, "0"),
        ("sqrt(x)", Op.LIMIT, {"point": "0", "direction": "right"}, "0"),
    ],
)
def test_exact_calculus(expression, operation, options, expected):
    result = calculate(CalculationRequest(expression, operation, **options))
    assert result.status is CalculationStatus.EXACT, result
    assert result.text == expected
    assert result.note and result.latex


@pytest.mark.parametrize(
    ("expression", "options", "expected"),
    [
        ("1/x", {"point": "0", "direction": "left"}, "-oo"),
        ("1/x", {"point": "0", "direction": "right"}, "oo"),
        ("1/x^2", {"point": "0"}, "oo"),
        ("tan(x)", {"point": "pi/2", "direction": "left"}, "oo"),
    ],
)
def test_unbounded_limits(expression, options, expected):
    result = calculate(CalculationRequest(expression, Op.LIMIT, **options))
    assert result.status is CalculationStatus.DIVERGENT
    assert result.text == expected


@pytest.mark.parametrize(
    ("expression", "options"),
    [
        ("1/x", {"point": "0"}),
        ("sqrt(x)", {"point": "0", "direction": "left"}),
        ("sin(x)", {"point": "oo"}),
    ],
)
def test_nonexistent_real_limits(expression, options):
    assert calculate(CalculationRequest(expression, Op.LIMIT, **options)).status is (
        CalculationStatus.UNDEFINED
    )


@pytest.mark.parametrize(
    ("expression", "lower", "upper"),
    [
        ("1/x", "-1", "1"),
        ("x/x", "-1", "1"),
        ("1/sqrt(x)", "0", "1"),
        ("tan(x)", "0", "pi"),
        ("x^(1/3)", "-2", "-1"),
        ("sqrt(x)^2", "-1", "1"),
    ],
)
def test_unverified_continuity_never_returns_a_finite_value(expression, lower, upper):
    result = calculate(
        CalculationRequest(expression, Op.DEFINITE_INTEGRAL, lower=lower, upper=upper)
    )
    assert result.status is CalculationStatus.UNEVALUATED
    assert "Continuity" in result.note


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os')",
        "x.real",
        "x(x)",
        "sin(x, y)",
        "gamma(x)",
        "x+y",
        "2x",
        "sin(x=2)",
        "1//2",
        "[x]",
        "1e5",
        "unknown(x)",
    ],
)
def test_restricted_function_grammar(expression):
    assert (
        calculate(CalculationRequest(expression, Op.DERIVATIVE)).status is CalculationStatus.INVALID
    )


@pytest.mark.parametrize("expression", ["log(0)", "sqrt(-1)", "1/0", "(-2)^x", "0^0"])
def test_undefined_functions(expression):
    assert calculate(CalculationRequest(expression, Op.DERIVATIVE)).status is (
        CalculationStatus.UNDEFINED
    )


@pytest.mark.parametrize("expression", ["2^129", "x^(1/129)", "1" * 513, "2^(2^20)"])
def test_function_limits(expression):
    assert (
        calculate(CalculationRequest(expression, Op.DERIVATIVE)).status is CalculationStatus.LIMIT
    )


def test_unevaluated_antiderivative_is_not_called_exact():
    result = calculate(CalculationRequest("exp(x^x)", Op.ANTIDERIVATIVE))
    assert result.status is CalculationStatus.UNEVALUATED
    assert "Integral" in result.text
    assert "C +" not in result.text


@pytest.mark.parametrize(
    ("operation", "options"),
    [
        (Op.DERIVATIVE, {"order": 11}),
        (Op.DERIVATIVE, {"order": True}),
        (Op.DERIVATIVE, {"variable": "q"}),
        (Op.LIMIT, {"point": "x"}),
        (Op.LIMIT, {"point": "0", "direction": "unknown"}),
        (Op.DEFINITE_INTEGRAL, {"lower": "0", "upper": "oo"}),
    ],
)
def test_invalid_parameters(operation, options):
    result = calculate(CalculationRequest("x", operation, **options))
    assert result.status in (CalculationStatus.INVALID, CalculationStatus.UNDEFINED)


def test_higher_derivative_at_nonsmooth_point_is_not_reported_as_classical():
    result = calculate(CalculationRequest("abs(x)", Op.DERIVATIVE, order=2))
    assert result.status is CalculationStatus.UNEVALUATED
    assert "distributional" in result.note
    assert "DiracDelta" not in result.text
    first = calculate(CalculationRequest("abs(x)", Op.DERIVATIVE))
    assert first.status is CalculationStatus.CONDITIONAL
    assert "cusp" in first.note
    assert first.text == "sign(x)"


def test_conditional_antiderivative_keeps_arbitrary_constant():
    result = calculate(CalculationRequest("abs(x)", Op.ANTIDERIVATIVE))
    assert result.status is CalculationStatus.CONDITIONAL
    assert "Piecewise" in result.text and "C" in result.text
    assert "arbitrary constant" in result.note


@pytest.mark.parametrize(
    ("expression", "restriction"),
    [
        ("x/x", "x != 0"),
        ("sqrt(x)^2", "x >= 0"),
        ("ln(x)", "x > 0"),
    ],
)
def test_calculus_note_retains_original_domain_restrictions(expression, restriction):
    for operation in (Op.DERIVATIVE, Op.ANTIDERIVATIVE):
        result = calculate(CalculationRequest(expression, operation))
        assert restriction in result.note


@pytest.mark.parametrize(
    ("expression", "point", "expected"),
    [
        ("x^3", "2", "12"),
        ("abs(x)", "-2", "-1"),
        ("abs(x)", "2", "1"),
        ("sin(x)", "pi/2", "0"),
    ],
)
def test_derivative_at_point(expression, point, expected):
    result = calculate(CalculationRequest(expression, Op.DERIVATIVE_AT, point=point))
    assert result.status is CalculationStatus.EXACT
    assert result.text == expected
    assert "difference-quotient" in result.note


@pytest.mark.parametrize("expression", ["abs(x)", "x/x", "sqrt(x)", "sqrt(x)^2"])
def test_derivative_at_cusp_hole_or_boundary(expression):
    result = calculate(CalculationRequest(expression, Op.DERIVATIVE_AT, point="0"))
    assert result.status is CalculationStatus.UNDEFINED


@pytest.mark.parametrize("options", [{"point": "oo"}, {"point": "2", "order": 2}])
def test_derivative_at_invalid_options(options):
    assert (
        calculate(CalculationRequest("x^2", Op.DERIVATIVE_AT, **options)).status
        is CalculationStatus.INVALID
    )


@pytest.mark.parametrize(
    ("expression", "lower", "upper", "expected"),
    [
        ("exp(-x^2)", "0", "1", 0.746824132812427),
        ("x^2", "1", "0", -1 / 3),
        ("x^2", "2", "2", 0),
    ],
)
def test_numeric_definite_integral(expression, lower, upper, expected):
    result = calculate(
        CalculationRequest(expression, Op.NUMERIC_DEFINITE_INTEGRAL, lower=lower, upper=upper)
    )
    assert result.status is CalculationStatus.APPROXIMATE
    assert float(result.text) == pytest.approx(expected)
    assert "not a guaranteed error bound" in result.note


@pytest.mark.parametrize("expression", ["1/x", "x/x"])
def test_numeric_integral_rejects_real_domain_holes(expression):
    result = calculate(
        CalculationRequest(expression, Op.NUMERIC_DEFINITE_INTEGRAL, lower="-1", upper="1")
    )
    assert result.status is CalculationStatus.UNEVALUATED
    assert "Continuity" in result.note
