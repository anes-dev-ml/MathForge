"""Exact arithmetic, parser safety and resource constraints."""

import pytest
from sympy import Rational

from mathforge.application.calculator import (
    CalculationRequest,
    CalculationStatus,
    calculate,
)
from mathforge.engine.arithmetic import evaluate_arithmetic


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("1/3 + 1/6", "1/2"),
        ("0.1 + 0.2", "3/10"),
        (".125 + 1.", "9/8"),
        ("0.123456789012345678901", "123456789012345678901/1000000000000000000000"),
        ("2 + 3 * 4", "14"),
        ("(2 + 3) * 4", "20"),
        ("-2^2", "-4"),
        ("(-2)^2", "4"),
        ("2^3^2", "512"),
        ("2**-3", "1/8"),
        ("(2/3)^-2", "9/4"),
        ("+3--2", "5"),
        ("8÷2×3−1", "11"),
        (" 0 / 7 ", "0"),
        ("1^128", "1"),
    ],
)
def test_exact_math(expression, expected):
    result = evaluate_arithmetic(expression)
    assert isinstance(result, Rational)
    assert result == Rational(expected)
    assert calculate(CalculationRequest(expression)).text == str(Rational(expected))


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "1+",
        "((2)",
        "2x",
        "sqrt(2)",
        "2^(1/2)",
        "3//2",
        "3%2",
        "__import__('os').system('echo nope')",
        "open('file')",
        "1.__class__",
        "1;2",
        "1 # comment",
        "1\n+2",
        "1e3",
        "1_000",
        "[1,2]",
        "...",
        "2 << 3",
        "2 & 3",
        "(1)(2)",
    ],
)
def test_invalid_grammar(expression):
    assert calculate(CalculationRequest(expression)).status is CalculationStatus.INVALID


@pytest.mark.parametrize("expression", ["1/0", "0/0", "1/(2-2)", "0^(-1)", "0^0"])
def test_undefined_operations(expression):
    assert calculate(CalculationRequest(expression)).status is CalculationStatus.UNDEFINED


@pytest.mark.parametrize(
    "expression",
    [
        "1" * 513,
        "9" * 65,
        "2^129",
        "2^(2^20)",
        "(2^128)^128",
        "1+" * 43 + "1",
        "-" * 34 + "1",
    ],
)
def test_resource_limits(expression):
    assert calculate(CalculationRequest(expression)).status is CalculationStatus.LIMIT


def test_recovery_after_invalid_calculation():
    assert calculate(CalculationRequest("1/0")).status is CalculationStatus.UNDEFINED
    assert calculate(CalculationRequest("1/2")).text == "1/2"
