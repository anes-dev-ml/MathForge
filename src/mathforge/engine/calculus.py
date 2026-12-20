"""Supervised real single-variable calculus using SymPy."""

from dataclasses import dataclass
from enum import StrEnum

from sympy import (
    Abs,
    AccumBounds,
    Derivative,
    Expr,
    Float,
    Integral,
    Interval,
    Limit,
    Piecewise,
    S,
    Symbol,
    diff,
    integrate,
    limit,
    log,
    oo,
    simplify,
)
from sympy.calculus.util import continuous_domain

from mathforge.engine.functions import VARIABLES, ParsedFunction, parse_function
from mathforge.engine.parsing import InvalidExpression, UndefinedExpression


class CalculusOperation(StrEnum):
    DERIVATIVE = "derivative"
    ANTIDERIVATIVE = "antiderivative"
    DEFINITE_INTEGRAL = "definite_integral"
    LIMIT = "limit"


class CalculusState(StrEnum):
    EXACT = "exact"
    UNEVALUATED = "unevaluated"
    CONDITIONAL = "conditional"
    DIVERGENT = "divergent"


@dataclass(frozen=True, slots=True)
class CalculusOutcome:
    expression: Expr
    state: CalculusState = CalculusState.EXACT
    note: str = ""


def evaluate_calculus(
    expression: str,
    operation: CalculusOperation,
    *,
    variable: str = "x",
    order: int = 1,
    lower: str = "",
    upper: str = "",
    point: str = "",
    direction: str = "both",
) -> CalculusOutcome:
    if variable not in VARIABLES:
        raise InvalidExpression("Choose a supported real variable.")
    x = Symbol(variable, real=True)
    parsed = parse_function(expression, x)
    f = parsed.expression

    if operation is CalculusOperation.DERIVATIVE:
        if type(order) is not int or not 1 <= order <= 10:
            raise InvalidExpression("Derivative order must be an integer from 1 to 10.")
        return _classify(
            diff(f, x, order), "Valid where the original real function is differentiable."
        )

    if operation is CalculusOperation.ANTIDERIVATIVE:
        result = integrate(f, x)
        outcome = _classify(result, "Constants may differ on disconnected real-domain intervals.")
        if outcome.state is not CalculusState.EXACT:
            return outcome
        # For real arguments, log(abs(u)) is the real primitive on each interval u != 0.
        result = result.replace(
            lambda term: term.func == log and term.args[0].is_real is True,
            lambda term: log(Abs(term.args[0])),
        )
        return _classify(
            result + Symbol("C", real=True),
            "C is an arbitrary constant on each interval where the real antiderivative is valid.",
        )

    if operation is CalculusOperation.DEFINITE_INTEGRAL:
        a = _target(lower, infinity=False)
        b = _target(upper, infinity=False)
        if (b - a).is_nonnegative is True:
            lo, hi = a, b
        elif (a - b).is_nonnegative is True:
            lo, hi = b, a
        else:
            return CalculusOutcome(
                Integral(f, (x, a, b)), CalculusState.UNEVALUATED, "Could not order the bounds."
            )
        try:
            interval = Interval(lo, hi)
            base_domain = S.Reals if lo == hi else interval
            continuous = interval.is_subset(_domain(parsed, x, base_domain))
        except (NotImplementedError, ValueError, TypeError):
            continuous = None
        if continuous is not True:
            return CalculusOutcome(
                Integral(f, (x, a, b)),
                CalculusState.UNEVALUATED,
                "Continuity on the entire closed interval could not be established. "
                "Improper integrals are not supported yet.",
            )
        result = integrate(f, (x, a, b))
        outcome = _classify(result, "Real continuous integrand on the checked interval.")
        if outcome.state is CalculusState.EXACT and result.is_real is not True:
            return CalculusOutcome(
                result, CalculusState.CONDITIONAL, "Could not verify that the result is real."
            )
        return outcome

    if operation is CalculusOperation.LIMIT:
        if direction not in ("both", "left", "right"):
            raise InvalidExpression("Choose a limit direction.")
        target = _target(point, infinity=True)
        if target in (oo, -oo):
            available = _approach_available(parsed, x, target, direction)
            if available is False:
                raise UndefinedExpression("The real domain does not approach the target.")
            if available is None:
                return CalculusOutcome(
                    Limit(f, x, target),
                    CalculusState.UNEVALUATED,
                    "Could not establish a real approach domain.",
                )
            return _classify(limit(f, x, target), "Limit at infinity.")
        sides = ("-", "+") if direction == "both" else (("-",) if direction == "left" else ("+",))
        values = []
        for side in sides:
            available = _approach_available(parsed, x, target, side)
            if available is False:
                raise UndefinedExpression(
                    "The original real function cannot approach from that side."
                )
            if available is None:
                return CalculusOutcome(
                    Limit(f, x, target, dir=side),
                    CalculusState.UNEVALUATED,
                    "Could not establish a real approach domain.",
                )
            values.append(limit(f, x, target, dir=side))
        for value in values:
            outcome = _classify(value)
            if outcome.state is CalculusState.UNEVALUATED:
                return outcome
        if len(values) == 2 and values[0] != values[1]:
            if values[0] in (oo, -oo) or values[1] in (oo, -oo):
                raise UndefinedExpression("Left and right limits are different.")
            agreement = simplify(values[0] - values[1]).is_zero
            if agreement is False:
                raise UndefinedExpression("Left and right limits are different.")
            if agreement is not True:
                return CalculusOutcome(
                    Limit(f, x, target, dir="+-"),
                    CalculusState.UNEVALUATED,
                    "Could not verify equality of the one-sided limits.",
                )
        return _classify(values[0], "Real limit with the selected approach direction.")

    raise InvalidExpression("Unknown calculus operation.")


def _target(source: str, *, infinity: bool) -> Expr:
    value = parse_function(source, None, infinity=infinity).expression
    if infinity and value in (oo, -oo):
        return value
    if value.is_real is not True or value.is_finite is not True:
        raise InvalidExpression("Enter a finite real constant.")
    return value


def _domain(parsed: ParsedFunction, variable: Symbol, base_domain=S.Reals):
    domain = base_domain
    for expression in (*parsed.guards, parsed.expression):
        if domain.is_empty is True:
            return S.EmptySet
        # Use the same base interval for each expression rather than passing
        # arbitrary intersections as continuous_domain's domain argument.
        domain = domain.intersect(continuous_domain(expression, variable, base_domain))
    return domain


def _approach_available(parsed: ParsedFunction, variable: Symbol, point: Expr, direction: str):
    if point not in (oo, -oo):
        # Prove a punctured one-sided neighborhood contained in the real domain.
        # This handles periodic singularities without evaluating global closures.
        for denominator in (2, 16, 128):
            delta = S.One / denominator
            nearby = (
                Interval.open(point - delta, point)
                if direction == "-"
                else Interval.open(point, point + delta)
            )
            try:
                if nearby.is_subset(_domain(parsed, variable, nearby)) is True:
                    return True
            except (NotImplementedError, ValueError, TypeError):
                continue
    try:
        domain = _domain(parsed, variable)
        if domain.is_empty is True:
            return False
        if point == oo:
            return domain.sup == oo
        if point == -oo:
            return domain.inf == -oo
        ray = Interval.open(-oo, point) if direction == "-" else Interval.open(point, oo)
        closure = domain.intersect(ray).closure
        answer = closure.contains(point)
        return True if answer is S.true else False if answer is S.false else None
    except (NotImplementedError, ValueError, TypeError):
        return None


def _classify(expression: Expr, note: str = "") -> CalculusOutcome:
    if expression.has(S.NaN, S.ComplexInfinity, AccumBounds) or expression.is_real is False:
        # Infinity has is_real == False; preserve signed infinite results explicitly.
        if expression not in (oo, -oo):
            raise UndefinedExpression("No single real result exists.")
    if expression in (oo, -oo):
        return CalculusOutcome(expression, CalculusState.DIVERGENT, "The result is unbounded.")
    if expression.has(Integral, Derivative, Limit):
        return CalculusOutcome(
            expression, CalculusState.UNEVALUATED, "No closed-form result was found."
        )
    if expression.has(Piecewise, Float):
        return CalculusOutcome(
            expression, CalculusState.CONDITIONAL, "Result contains conditions or approximations."
        )
    return CalculusOutcome(expression, note=note)
