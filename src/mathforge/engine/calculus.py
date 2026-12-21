"""Supervised real single-variable calculus using SymPy."""

from dataclasses import dataclass
from enum import StrEnum

from sympy import (
    Abs,
    AccumBounds,
    Derivative,
    DiracDelta,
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
    log,
    oo,
    simplify,
)

from mathforge.engine.functions import (
    VARIABLES,
    ParsedFunction,
    parse_function,
    real_continuous_domain,
    real_continuous_on_interval,
)
from mathforge.engine.limits import (
    domain_approach,
    lhopital_limit,
    require_approach,
    symbolic_limit,
)
from mathforge.engine.parsing import InvalidExpression, UndefinedExpression


class CalculusOperation(StrEnum):
    DERIVATIVE = "derivative"
    ANTIDERIVATIVE = "antiderivative"
    DEFINITE_INTEGRAL = "definite_integral"
    LIMIT = "limit"
    LIMIT_LHOPITAL = "limit_lhopital"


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
        result = diff(f, x, order)
        if result.has(DiracDelta):
            return CalculusOutcome(
                Derivative(f, (x, order), evaluate=False),
                CalculusState.UNEVALUATED,
                "A distributional derivative is not an ordinary real derivative. "
                "The requested order may fail at a nonsmooth point.",
            )
        return _classify(
            result,
            _with_domain_note(parsed, "Valid where the original real function is differentiable."),
        )

    if operation is CalculusOperation.ANTIDERIVATIVE:
        result = integrate(f, x)
        outcome = _classify(result, "Constants may differ on disconnected real-domain intervals.")
        if outcome.state not in (CalculusState.EXACT, CalculusState.CONDITIONAL):
            return outcome
        # For real arguments, log(abs(u)) is the real primitive on each interval u != 0.
        result = result.replace(
            lambda term: term.func == log and term.args[0].is_real is True,
            lambda term: log(Abs(term.args[0])),
        )
        primitive = _classify(result + Symbol("C", real=True))
        note = "C is an arbitrary constant on each interval where the real antiderivative is valid."
        if primitive.state is CalculusState.CONDITIONAL:
            note = f"{primitive.note} {note}"
        return CalculusOutcome(
            primitive.expression, primitive.state, _with_domain_note(parsed, note)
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
        interval = Interval(lo, hi)
        continuous = real_continuous_on_interval(parsed, x, interval)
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

    if operation in (CalculusOperation.LIMIT, CalculusOperation.LIMIT_LHOPITAL):
        if direction not in ("both", "left", "right"):
            raise InvalidExpression("Choose a limit direction.")
        target = _target(point, infinity=True)
        explicit = operation is CalculusOperation.LIMIT_LHOPITAL
        if target in (oo, -oo):
            sides = ("-" if target == oo else "+",)
        else:
            sides = (
                ("-", "+") if direction == "both" else (("-",) if direction == "left" else ("+",))
            )
        values, steps = [], []
        for side in sides:
            verified_neighborhood = domain_approach(parsed, x, target, side)
            available = verified_neighborhood
            if available is None and not explicit:
                available = _approach_available(parsed, x, target, side)
            require_approach(available)
            if available is None:
                return CalculusOutcome(
                    Limit(f, x, target, dir=side),
                    CalculusState.UNEVALUATED,
                    "Could not establish a real approach domain.",
                )
            if explicit:
                verified = lhopital_limit(f, x, target, side)
                if verified is None:
                    return CalculusOutcome(
                        Limit(f, x, target, dir=side),
                        CalculusState.UNEVALUATED,
                        "Could not verify L'Hôpital's conditions or derivative limit. "
                        "Try automatic limit.",
                    )
                value, count = verified
                steps.append(count)
            else:
                value = symbolic_limit(f, x, target, side)
                if value.has(Limit) and verified_neighborhood is True:
                    verified = lhopital_limit(f, x, target, side)
                    if verified is not None:
                        value, count = verified
                        steps.append(count)
            outcome = _classify(value)
            if outcome.state is CalculusState.UNEVALUATED:
                return outcome
            if value not in (oo, -oo) and value.is_real is not True:
                return CalculusOutcome(
                    Limit(f, x, target, dir=side),
                    CalculusState.UNEVALUATED,
                    "Could not verify a real limiting value.",
                )
            values.append(value)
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
        note = "Exact symbolic limit with checked real approach domain."
        if steps:
            counts = ", ".join(map(str, steps))
            note = f"Verified L'Hôpital differentiation steps per checked side: {counts}."
        return _classify(values[0], note)

    raise InvalidExpression("Unknown calculus operation.")


def _with_domain_note(parsed: ParsedFunction, note: str) -> str:
    """Expose recorded input restrictions without claiming the full derivative domain."""
    conditions = []
    for expression, kind in dict.fromkeys(parsed.conditions):
        relation, known = {
            "positive": ("> 0", expression.is_positive),
            "nonnegative": (">= 0", expression.is_nonnegative),
            "nonzero": ("!= 0", expression.is_nonzero),
        }[kind]
        if known is True:
            continue
        label = f"{expression} {relation}"
        if len(label) > 100 or len(conditions) == 4:
            conditions.append("additional restrictions apply")
            break
        conditions.append(label)
    if conditions:
        note += " Original input restrictions: " + "; ".join(conditions) + "."
    return note


def _target(source: str, *, infinity: bool) -> Expr:
    value = parse_function(source, None, infinity=infinity).expression
    if infinity and value in (oo, -oo):
        return value
    if value.is_real is not True or value.is_finite is not True:
        raise InvalidExpression("Enter a finite real constant.")
    return value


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
                if nearby.is_subset(real_continuous_domain(parsed, variable, nearby)) is True:
                    return True
            except (NotImplementedError, ValueError, TypeError):
                continue
    try:
        domain = real_continuous_domain(parsed, variable)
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
        return CalculusOutcome(
            expression, CalculusState.DIVERGENT, note or "The result is unbounded."
        )
    if expression.has(Integral, Derivative, Limit):
        return CalculusOutcome(
            expression, CalculusState.UNEVALUATED, "No closed-form result was found."
        )
    if expression.has(Piecewise, Float):
        return CalculusOutcome(
            expression, CalculusState.CONDITIONAL, "Result contains conditions or approximations."
        )
    return CalculusOutcome(expression, note=note)
