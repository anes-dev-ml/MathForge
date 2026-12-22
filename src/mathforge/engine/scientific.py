"""Bounded exact real scientific arithmetic with calculator-local angle modes."""

import re
from functools import partial

from sympy import (
    Abs,
    Rational,
    acos,
    acosh,
    acot,
    acsc,
    asec,
    asin,
    asinh,
    atan,
    atanh,
    ceiling,
    cos,
    cosh,
    cot,
    csc,
    exp,
    factorial,
    floor,
    log,
    pi,
    real_root,
    sec,
    sin,
    sinh,
    sqrt,
    tan,
    tanh,
)

from mathforge.engine.functions import parse_function
from mathforge.engine.math_input import RADIAN_FUNCTION_NAMES, inspect_calculator_input
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression

ANGLE_MODES = ("rad", "deg", "grad")
DEFAULT_ANGLE_MODE = "rad"
_DIRECT = {"sin": sin, "cos": cos, "tan": tan, "sec": sec, "csc": csc, "cot": cot}
_INVERSE = {"asin": asin, "acos": acos, "atan": atan, "asec": asec, "acsc": acsc, "acot": acot}


def validate_angle_mode(mode: str) -> str:
    if not isinstance(mode, str) or mode not in ANGLE_MODES:
        raise InvalidExpression("Choose RAD, DEG or GRAD.")
    return mode


def _factorial(value):
    if value.is_integer is not True or value.is_nonnegative is not True:
        raise UndefinedExpression("Factorial requires a nonnegative integer.")
    if value > 200:
        raise CalculationLimit("Factorial is limited to 200.")
    return factorial(value)


def _direct(function, scale, value):
    return function(value * scale)


def _inverse(function, scale, value):
    return function(value) / scale


def _functions(mode):
    scale = {"rad": 1, "deg": pi / 180, "grad": pi / 200}[mode]
    result = {
        "exp": exp,
        "log": log,
        "ln": log,
        "log10": lambda value: log(value, 10),
        "log2": lambda value: log(value, 2),
        "sqrt": sqrt,
        "cbrt": lambda value: real_root(value, 3),
        "abs": Abs,
        "factorial": _factorial,
        "floor": floor,
        "ceil": ceiling,
        "ceiling": ceiling,
        "sinh": sinh,
        "cosh": cosh,
        "tanh": tanh,
        "asinh": asinh,
        "acosh": acosh,
        "atanh": atanh,
    }
    for name, function in _DIRECT.items():
        result[name] = partial(_direct, function, scale)
        result[name + "rad"] = function
    for name, function in _INVERSE.items():
        result[name] = partial(_inverse, function, scale)
        result[name + "rad"] = function
    return result


def reusable_scientific_expression(text: str) -> str:
    """SymPy prints circular functions in radians, independent of the input mode."""
    return re.sub(
        r"[A-Za-z]+(?=\()",
        lambda match: match[0] + "rad" if match[0] in RADIAN_FUNCTION_NAMES else match[0],
        text,
    )


def evaluate_scientific(source: str, angle_mode: str = DEFAULT_ANGLE_MODE):
    """Return an exact real value and an optional explicitly approximate display."""
    mode = validate_angle_mode(angle_mode)
    normalized = inspect_calculator_input(source).normalized
    result = parse_function(normalized, None, numeric_functions=_functions(mode)).expression
    if result.is_real is not True or result.is_finite is not True:
        raise UndefinedExpression("The scientific result must be finite and real.")
    note = ""
    if not isinstance(result, Rational):
        try:
            approximate = result.evalf(12)
            if approximate.is_real is True and approximate.is_finite is True:
                text = str(approximate)
                if len(text) <= 128:
                    note = f"Approximate decimal (12 significant digits): {text}"
        except (ValueError, TypeError, OverflowError, NotImplementedError):
            pass  # An unavailable approximation must not erase a valid exact result.
    return result, note
