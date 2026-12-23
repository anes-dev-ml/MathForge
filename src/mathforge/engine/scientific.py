"""Bounded exact real scientific arithmetic with calculator-local angle modes."""

import re
from decimal import Context, Decimal, DecimalException, Inexact, localcontext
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
DISPLAY_PRECISIONS = (6, 12, 20, 30)
DISPLAY_NOTATIONS = ("auto", "scientific", "engineering")
DEFAULT_DISPLAY_PRECISION = 12
DECIMAL_CACHE_DIGITS = 40
MAX_DECIMAL_TEXT = 128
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


def scientific_value(source: str, angle_mode: str = DEFAULT_ANGLE_MODE):
    """Evaluate a bounded exact real value."""
    mode = validate_angle_mode(angle_mode)
    normalized = inspect_calculator_input(source).normalized
    result = parse_function(normalized, None, numeric_functions=_functions(mode)).expression
    if result.is_real is not True or result.is_finite is not True:
        raise UndefinedExpression("The scientific result must be finite and real.")
    return result


def scientific_note(value, approximation: str) -> str:
    if approximation:
        text, _ = decimal_representation(str(value), approximation, DEFAULT_DISPLAY_PRECISION)
        if text:
            return f"Approximate decimal (12 significant digits): {text}"
    return ""


def evaluate_scientific(source: str, angle_mode: str = DEFAULT_ANGLE_MODE):
    """Return an exact real value and an optional explicitly approximate display."""
    value = scientific_value(source, angle_mode)
    return value, scientific_note(value, cached_decimal(value))


def reusable_value(text: str) -> str:
    """Return a calculator-safe exact expression, or an empty string if too large."""
    expression = reusable_scientific_expression(text)
    try:
        info = inspect_calculator_input(expression)
        if re.search(r"\bans\b", info.normalized):
            return ""
    except (InvalidExpression, CalculationLimit):
        return ""
    return expression


def checked_reusable_value(value) -> str:
    """Only export forms that round-trip through the bounded scientific engine."""
    expression = reusable_value(str(value))
    if expression and isinstance(value, Rational):
        # The input lexer already checked literal size; rational values need no
        # further symbolic work (and basic arithmetic is executed on the GUI).
        return expression
    if expression:
        try:
            if scientific_value(expression) == value:
                return expression
        except (InvalidExpression, UndefinedExpression, CalculationLimit, ValueError):
            pass
    return ""


def resolve_answer(normalized: str, answer: str, *, inspector=inspect_calculator_input) -> str:
    """Freeze Ans as an explicitly grouped exact value for calculation and history."""
    if not re.search(r"\bans\b", normalized):
        return normalized
    if not answer:
        raise InvalidExpression("Ans is empty. Calculate a reusable exact result first.")
    expanded = re.sub(r"\bans\b", lambda _: f"({answer})", normalized)
    return inspector(expanded).normalized


def cached_decimal(value) -> str:
    """Compute a bounded approximation in the scientific worker, not the UI."""
    if isinstance(value, Rational):
        return ""  # Rational display can be rounded directly with Decimal.
    try:
        approximate = value.evalf(DECIMAL_CACHE_DIGITS)
        text = str(approximate)
        if approximate.is_real is True and approximate.is_finite is True:
            if len(text) <= MAX_DECIMAL_TEXT and valid_decimal_cache(text):
                return text
    except (ValueError, TypeError, OverflowError, NotImplementedError):
        pass
    return ""


def valid_decimal_cache(text: str) -> bool:
    if not re.fullmatch(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d{1,6})?", text):
        return False
    try:
        return Decimal(text).is_finite()
    except DecimalException:
        return False


def decimal_representation(
    exact: str, approximation: str, digits: int, notation: str = "auto"
) -> tuple[str, bool]:
    """Return display text and whether rounding/approximation occurred."""
    if digits not in DISPLAY_PRECISIONS:
        raise ValueError("Unsupported display precision.")
    if notation not in DISPLAY_NOTATIONS:
        raise ValueError("Unsupported decimal notation.")

    def display(value: Decimal) -> str:
        if notation == "scientific":
            return format(value, "E")
        if notation == "engineering":
            exponent = (value.adjusted() // 3) * 3 if value else 0
            return f"{format(value.scaleb(-exponent), 'f')}E{exponent:+d}"
        return str(value)

    rational = re.fullmatch(r"(-?\d+)(?:/(\d+))?", exact)
    try:
        with localcontext(Context(prec=digits)) as context:
            if rational:
                value = Decimal(rational[1]) / Decimal(rational[2] or "1")
                return display(value), bool(context.flags[Inexact])
            if approximation and valid_decimal_cache(approximation):
                return display(+Decimal(approximation)), True
    except DecimalException:
        pass
    return "", False
