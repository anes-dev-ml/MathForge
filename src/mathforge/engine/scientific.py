"""Scientific numeric expressions, evaluated only through the bounded worker."""

from sympy import Rational

from mathforge.engine.functions import parse_function
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import UndefinedExpression


def evaluate_scientific(source: str):
    """Return an exact real value and an optional explicitly approximate display."""
    normalized = inspect_math_input(source).normalized
    result = parse_function(normalized, None).expression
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
