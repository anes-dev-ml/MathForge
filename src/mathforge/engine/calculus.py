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
    sign,
    simplify,
)
from sympy.core.evalf import PrecisionExhausted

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
    DERIVATIVE_AT = "derivative_at"
    ANTIDERIVATIVE = "antiderivative"
    DEFINITE_INTEGRAL = "definite_integral"
    NUMERIC_DEFINITE_INTEGRAL = "numeric_definite_integral"
    LIMIT = "limit"
    LIMIT_LHOPITAL = "limit_lhopital"


class CalculusState(StrEnum):
    EXACT = "exact"
    APPROXIMATE = "approximate"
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
        note = _with_domain_note(
            parsed, "Valid where the original real function is differentiable."
        )
        if result.has(sign):
            return CalculusOutcome(
                result,
                CalculusState.CONDITIONAL,
                note + " A sign term can hide a cusp; check differentiability at the point.",
            )
        return _classify(result, note)

    if operation is CalculusOperation.DERIVATIVE_AT:
        if type(order) is not int or order != 1:
            raise InvalidExpression("Derivative at a point currently supports first order only.")
        target = _target(point, infinity=False)
        return _derivative_at(parsed, x, target)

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

    if operation in (
        CalculusOperation.DEFINITE_INTEGRAL,
        CalculusOperation.NUMERIC_DEFINITE_INTEGRAL,
    ):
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
        if operation is CalculusOperation.NUMERIC_DEFINITE_INTEGRAL:
            try:
                result = numeric_quadrature(f, x, a, b)
            except InvalidExpression as error:
                return CalculusOutcome(
                    Integral(f, (x, a, b)), CalculusState.UNEVALUATED, str(error)
                )
            return CalculusOutcome(
                result,
                CalculusState.APPROXIMATE,
                "Numerical quadrature (20-digit working result); not a guaranteed error bound. "
                "Continuity verified on the closed interval.",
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


def numeric_quadrature(f: Expr, variable: Symbol, lower: Expr, upper: Expr) -> Expr:
    """Bounded strict numerical quadrature; callers must verify real continuity."""
    try:
        result = Integral(f, (variable, lower, upper)).evalf(20, maxn=100, strict=True)
    except (PrecisionExhausted, NotImplementedError, ValueError) as error:
        raise InvalidExpression(
            "Could not establish a numerical integral at requested precision."
        ) from error
    if result.is_real is not True or result.is_finite is not True or result.has(Integral):
        raise InvalidExpression("Numeric integration did not produce a finite real approximation.")
    return result


def _derivative_at(parsed: ParsedFunction, x: Symbol, point: Expr) -> CalculusOutcome:
    """Compute the ordinary first derivative via both difference-quotient limits."""
    f = parsed.expression
    value = f.subs(x, point)
    conditions = []
    for expression, kind in parsed.conditions:
        target = expression.subs(x, point)
        conditions.append(
            {
                "positive": target.is_positive,
                "nonnegative": target.is_nonnegative,
                "nonzero": target.is_nonzero,
            }[kind]
        )
    if (
        False in conditions
        or value.is_real is False
        or value.is_finite is False
        or value.has(S.NaN, S.ComplexInfinity)
    ):
        raise UndefinedExpression("The original real function is not defined at this point.")
    quotient = (f - value) / (x - point)
    if None in conditions or value.is_real is not True or value.is_finite is not True:
        return CalculusOutcome(
            Derivative(f, x, evaluate=False),
            CalculusState.UNEVALUATED,
            "Could not verify the value of the original real function at this point.",
        )
    values = []
    for side in ("-", "+"):
        available = domain_approach(parsed, x, point, side)
        if available is None:
            # A mere accumulation point is insufficient for an ordinary derivative.
            # Require a verified punctured real neighborhood on this side.
            for denominator in (2, 16, 128):
                edge = point + (S.One if side == "+" else -S.One) / denominator
                interval = Interval.open(point, edge) if side == "+" else Interval.open(edge, point)
                if real_continuous_on_interval(parsed, x, interval):
                    available = True
                    break
        if available is False:
            raise UndefinedExpression("An ordinary derivative needs a two-sided real approach.")
        if available is not True:
            return CalculusOutcome(
                Limit(quotient, x, point, dir=side),
                CalculusState.UNEVALUATED,
                "Could not verify the real approach domain of the difference quotient.",
            )
        slope = symbolic_limit(quotient, x, point, side)
        if slope in (oo, -oo) or slope.has(S.NaN, S.ComplexInfinity, AccumBounds):
            raise UndefinedExpression("No finite ordinary derivative exists at this point.")
        if slope.has(Limit) or slope.is_real is not True or slope.is_finite is not True:
            return CalculusOutcome(
                Limit(quotient, x, point, dir=side),
                CalculusState.UNEVALUATED,
                "Could not verify a finite real difference-quotient limit.",
            )
        values.append(slope)
    agreement = simplify(values[0] - values[1]).is_zero
    if agreement is False:
        raise UndefinedExpression("Left and right difference-quotient limits are different.")
    if agreement is not True:
        return CalculusOutcome(
            Limit(quotient, x, point, dir="+-"),
            CalculusState.UNEVALUATED,
            "Could not verify equality of the one-sided difference-quotient limits.",
        )
    return _classify(values[0], f"Both real difference-quotient limits agree at {x} = {point}.")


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
