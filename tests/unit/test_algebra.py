"""Polynomial algebra correctness, domain preservation and input limits."""

import pytest
from sympy import Mul, Rational, Symbol, expand

from mathforge.application.calculator import (
    CalculationOperation,
    CalculationRequest,
    CalculationStatus,
    calculate,
)
from mathforge.engine.algebra import AlgebraOperation, evaluate_algebra

x, y = Symbol("x"), Symbol("y")


@pytest.mark.parametrize(
    ("expression", "operation", "expected"),
    [
        ("2*x+3*x", AlgebraOperation.SIMPLIFY, 5 * x),
        ("(x+2)^2", AlgebraOperation.EXPAND, x**2 + 4 * x + 4),
        ("(x+y)*(x-y)", AlgebraOperation.EXPAND, x**2 - y**2),
        ("x^2-1", AlgebraOperation.FACTOR, (x - 1) * (x + 1)),
        ("x^2+4*x+4", AlgebraOperation.FACTOR, (x + 2) ** 2),
        ("0.1*x+0.2*x", AlgebraOperation.SIMPLIFY, Rational(3, 10) * x),
        ("x/2+x/3", AlgebraOperation.SIMPLIFY, Rational(5, 6) * x),
        ("x-(x+2)", AlgebraOperation.SIMPLIFY, -2),
        ("(1/2)^-2*x", AlgebraOperation.EXPAND, 4 * x),
        ("2*x+2", AlgebraOperation.SIMPLIFY, Mul(2, x + 1, evaluate=False)),
        ("x^2+x*y", AlgebraOperation.FACTOR, x * (x + y)),
    ],
)
def test_algebra(expression, operation, expected):
    result = evaluate_algebra(expression, operation)
    assert expand(result - expected) == 0
    assert result == expected


@pytest.mark.parametrize(
    "expression",
    [
        "x/x",
        "x^-1",
        "sqrt(x)",
        "sin(x)",
        "2x",
        "x^(1/2)",
        "x^y",
        "x.__class__",
        "__import__('os')",
        "x(x)",
        "q+1",
        "x//2",
        "x%2",
    ],
)
def test_unsupported_or_unsafe_input(expression):
    result = calculate(CalculationRequest(expression, CalculationOperation.FACTOR))
    assert result.status is CalculationStatus.INVALID


@pytest.mark.parametrize("expression", ["x/0", "1/(x-x)", "0^0", "(x-x)^-1"])
def test_undefined(expression):
    assert calculate(CalculationRequest(expression, CalculationOperation.EXPAND)).status is (
        CalculationStatus.UNDEFINED
    )


@pytest.mark.parametrize(
    "expression",
    [
        "x^13",
        "(x^7)*(x^6)",
        "x+y+z+t",
        "(x+y+z+1)^12",
        "9999999999999999999999999999999999999999999999999999999999999999^3",
    ],
)
def test_limits(expression):
    assert calculate(CalculationRequest(expression, CalculationOperation.EXPAND)).status is (
        CalculationStatus.LIMIT
    )


def test_result_has_exact_text_unicode_and_latex():
    result = calculate(CalculationRequest("x^2-1", CalculationOperation.FACTOR))
    assert result.status is CalculationStatus.EXACT
    assert result.text == "(x - 1)*(x + 1)"
    assert result.formatted
    assert result.latex


@pytest.mark.parametrize(
    ("source", "expected", "conditions"),
    [
        ("(x^2-1)/(x-1)", "x + 1", ("(x - 1) != 0",)),
        ("x/x", "1", ("(x) != 0",)),
        ("0/x", "0", ("(x) != 0",)),
        ("1/(1/x)", "x", ("(x) != 0",)),
        ("(x/y)/(x/y)", "1", ("(x) != 0", "(y) != 0")),
        ("(x/x)^0", "1", ("(x) != 0",)),
        ("x^0", "1", ("(x) != 0",)),
        ("(x+1)^-2", "1/(x**2 + 2*x + 1)", ("(x + 1) != 0",)),
        ("x/2+x/3", "5*x/6", ()),
    ],
)
def test_rational_simplification_retains_original_domain(source, expected, conditions):
    result = calculate(CalculationRequest(source, CalculationOperation.CANCEL_RATIONAL))
    assert result.text == expected
    assert result.status is (
        CalculationStatus.CONDITIONAL if conditions else CalculationStatus.EXACT
    )
    assert all(condition in result.note for condition in conditions)


@pytest.mark.parametrize(
    ("source", "status"),
    [
        ("1/(x-x)", CalculationStatus.UNDEFINED),
        ("(x-x)^0", CalculationStatus.UNDEFINED),
        ("x^(1/2)", CalculationStatus.INVALID),
        ("x^y", CalculationStatus.INVALID),
        ("sin(x)", CalculationStatus.INVALID),
        ("__import__('os')", CalculationStatus.INVALID),
        ("x^13", CalculationStatus.LIMIT),
        ("x+y+z+t", CalculationStatus.LIMIT),
    ],
)
def test_rational_simplification_rejects_invalid_or_excessive_input(source, status):
    assert (
        calculate(CalculationRequest(source, CalculationOperation.CANCEL_RATIONAL)).status is status
    )


@pytest.mark.parametrize(
    ("expression", "variable", "value", "expected"),
    [
        ("x^2+y", "x", "1/2", "y + 1/4"),
        ("x^2+y", "y", "-2", "x**2 - 2"),
        ("x+y", "x", "0.1", "y + 1/10"),
        ("x+1", "y", "2", "x + 1"),
    ],
)
def test_polynomial_substitution_is_exact(expression, variable, value, expected):
    result = calculate(
        CalculationRequest(
            expression, CalculationOperation.SUBSTITUTE, variable=variable, point=value
        )
    )
    assert result.status is CalculationStatus.EXACT
    assert result.text == expected


@pytest.mark.parametrize(
    ("variable", "value", "status"),
    [
        ("q", "1", CalculationStatus.INVALID),
        ("x", "y-y", CalculationStatus.INVALID),
        ("x", "1/0", CalculationStatus.UNDEFINED),
        ("x", "", CalculationStatus.INVALID),
        ("x", "9" * 65, CalculationStatus.LIMIT),
    ],
)
def test_substitution_validates_constant_value(variable, value, status):
    result = calculate(
        CalculationRequest("x+1", CalculationOperation.SUBSTITUTE, variable=variable, point=value)
    )
    assert result.status is status


def test_rational_domain_conditions_are_never_truncated():
    source = "+".join(f"(x+{i})^12/(x+{i})^12" for i in range(10, 14))
    result = calculate(CalculationRequest(source, CalculationOperation.CANCEL_RATIONAL))
    assert result.status is CalculationStatus.LIMIT
    assert "domain conditions" in result.text
