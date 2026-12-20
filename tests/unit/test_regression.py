"""Independent arithmetic oracle and presentation failure regressions."""

import operator
from fractions import Fraction
from random import Random

import pytest

from mathforge.application import calculator
from mathforge.application.calculator import CalculationRequest, CalculationStatus


def fraction_cases():
    random = Random(314159)
    operations = [
        ("+", operator.add),
        ("-", operator.sub),
        ("*", operator.mul),
        ("/", operator.truediv),
    ]
    for _ in range(32):
        a = Fraction(random.randint(-100, 100), random.randint(1, 30))
        b = Fraction(random.choice([n for n in range(-20, 21) if n]), random.randint(1, 30))
        symbol, operation = random.choice(operations)
        yield f"({a}){symbol}({b})", operation(a, b)


@pytest.mark.parametrize(("expression", "expected"), list(fraction_cases()))
def test_exact_arithmetic_against_independent_fraction_oracle(expression, expected):
    result = calculator.calculate(CalculationRequest(expression))
    assert result.status is CalculationStatus.EXACT
    assert Fraction(result.text) == expected


def test_failed_optional_printer_preserves_exact_result(monkeypatch):
    def broken_printer(*args, **kwargs):
        raise ValueError("synthetic printer error")

    monkeypatch.setattr(calculator, "latex", broken_printer)
    monkeypatch.setattr(calculator, "pretty", broken_printer)
    result = calculator.calculate(CalculationRequest("1/3 + 1/6"))
    assert result.status is CalculationStatus.EXACT
    assert result.text == "1/2"
    assert not result.formatted
    assert not result.latex


def test_oversized_optional_format_does_not_discard_exact_result(monkeypatch):
    monkeypatch.setattr(calculator, "latex", lambda _expr: "x" * (calculator.MAX_LATEX + 1))
    result = calculator.calculate(CalculationRequest("1/3 + 1/6"))
    assert result.status is CalculationStatus.EXACT
    assert result.text == "1/2"
    assert not result.latex


def test_memory_error_is_a_limit_not_an_unexpected_failure(monkeypatch):
    def no_memory(_expr):
        raise MemoryError

    monkeypatch.setattr(calculator, "evaluate_arithmetic", no_memory)
    result = calculator.calculate(CalculationRequest("1+1"))
    assert result.status is CalculationStatus.LIMIT
