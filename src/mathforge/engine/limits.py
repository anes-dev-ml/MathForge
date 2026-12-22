"""Real one-sided domain analysis and bounded L'Hôpital evaluation."""

from sympy import (
    AccumBounds,
    Interval,
    Limit,
    S,
    Symbol,
    diff,
    limit,
    oo,
)
from sympy.calculus.util import continuous_domain
from sympy.core.function import PoleError

from mathforge.engine.parsing import UndefinedExpression


def approach_expression(expr, variable, target, side, t):
    """Map every one-sided approach onto t -> 0+, including infinity."""
    if target == oo:
        replacement = 1 / t
    elif target == -oo:
        replacement = -1 / t
    else:
        replacement = target - t if side == "-" else target + t
    return expr.subs(variable, replacement)


def _sign(expr):
    if expr.is_zero is True:
        return 0
    if expr.is_positive is True or expr == oo:
        return 1
    if expr.is_negative is True or expr == -oo:
        return -1
    return None


def eventual_sign(expr, t):
    """Prove an eventual sign using assumptions or the leading asymptotic term."""
    known = _sign(expr)
    if known is not None:
        return known
    try:
        leading = expr.as_leading_term(t, cdir=1)
        coefficient, power = leading.as_coeff_exponent(t)
        if not coefficient.has(t) and power.is_real is True and power.is_finite is True:
            sign = _sign(coefficient)
            if sign in (-1, 1):
                return sign
    except (NotImplementedError, ValueError, TypeError, RecursionError, PoleError):
        pass
    try:
        result = _sign(limit(expr, t, 0, dir="+"))
        return result if result in (-1, 1) else None
    except (NotImplementedError, ValueError, TypeError, RecursionError, PoleError):
        return None


def condition_holds(expr, kind, t):
    if kind == "nonnegative" and expr.is_nonnegative is True:
        return True
    if kind == "nonzero" and expr.is_nonzero is True:
        return True
    sign = eventual_sign(expr, t)
    if sign is None:
        # Nonnegative is sufficient for this guard even if zeros recur.
        return False if expr.is_real is False else None
    if kind == "positive":
        return sign > 0
    if kind == "nonnegative":
        return sign >= 0
    return sign != 0


def domain_approach(parsed, variable, target, side):
    t = Symbol("_approach", positive=True)
    values = [
        condition_holds(approach_expression(expr, variable, target, side, t), kind, t)
        for expr, kind in parsed.conditions
    ]
    if False in values:
        return False
    return True if all(value is True for value in values) else None


def _continuous_near_zero(expr, t):
    if expr.is_real is False:
        return False
    for denominator in (2, 16, 128, 1024):
        nearby = Interval.open(0, S.One / denominator)
        try:
            if nearby.is_subset(continuous_domain(expr, t, nearby)) is True:
                return True
        except (NotImplementedError, ValueError, TypeError, PoleError):
            pass
    return False


def _indeterminate(numerator, denominator, variable, target, side):
    try:
        n = limit(numerator, variable, target, dir=side)
        d = limit(denominator, variable, target, dir=side)
    except (NotImplementedError, ValueError, TypeError, PoleError):
        return False
    return (n.is_zero is True and d.is_zero is True) or (n in (oo, -oo) and d in (oo, -oo))


def _valid_value(value):
    return value in (oo, -oo) or (
        value.is_real is True
        and value.is_finite is True
        and not value.has(Limit, AccumBounds, S.NaN, S.ComplexInfinity)
    )


def lhopital_limit(expression, variable, target, side, *, max_steps=5, trace=None):
    """Differentiate a verified 0/0 or infinity/infinity quotient.

    Return a result only when a derivative quotient has a recognized limit and
    the denominator derivative is eventually nonzero. Never assume applicability.
    """
    t = Symbol("_approach", positive=True)
    # Keep quotient structure before replacing the approach variable.
    n, d = expression.as_numer_denom()
    checked = []
    for step in range(1, max_steps + 1):
        if not _indeterminate(n, d, variable, target, side):
            break
        dn, dd = diff(n, variable), diff(d, variable)
        dn_near = approach_expression(dn, variable, target, side, t)
        dd_near = approach_expression(dd, variable, target, side, t)
        if (
            condition_holds(dd_near, "nonzero", t) is not True
            or not _continuous_near_zero(dn_near, t)
            or not _continuous_near_zero(dd_near, t)
        ):
            break
        checked.append((n, d, dn, dd))
        # Repeat differentiation while the new quotient remains indeterminate.
        # This makes the actual repeated rule applications visible in the note.
        if _indeterminate(dn, dd, variable, target, side) and step < max_steps:
            n, d = dn, dd
            continue
        try:
            value = limit(dn / dd, variable, target, dir=side)
        except (NotImplementedError, ValueError, TypeError, PoleError):
            break
        if _valid_value(value):
            if trace is not None:
                trace.extend(checked)
            return value, step
        n, d = dn, dd
    return None


def symbolic_limit(expression, variable, target, side):
    try:
        return limit(expression, variable, target, dir=side)
    except (NotImplementedError, ValueError, TypeError, RecursionError, PoleError):
        return Limit(expression, variable, target, dir=side)


def require_approach(available):
    if available is False:
        raise UndefinedExpression("The original real function cannot approach from that side.")
