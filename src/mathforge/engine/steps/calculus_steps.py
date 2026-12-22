"""Build explanations only for supported, successfully verified calculus results."""

from sympy import (
    Abs,
    Derivative,
    Integral,
    Interval,
    Limit,
    Piecewise,
    Poly,
    Pow,
    S,
    Subs,
    Symbol,
    cancel,
    radsimp,
)
from sympy.calculus.util import continuous_domain

from mathforge.engine.calculus import _target
from mathforge.engine.functions import parse_function, real_continuous_on_interval
from mathforge.engine.limits import domain_approach, lhopital_limit
from mathforge.engine.steps.differentiation import differentiate
from mathforge.engine.steps.integration import primitive, primitive_derivative
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep, equivalent


def explain_calculus(request, exact, status, note):
    builder = Builder()
    signed_infinite_limit = (
        request.operation == "limit"
        and status == "divergent"
        and exact in (S.Infinity, S.NegativeInfinity)
    )
    if status not in ("exact", "conditional") and not signed_infinite_limit:
        return Derivation("unsupported", note="No verified exact derivation for this result.")
    try:
        x = Symbol(request.variable, real=True)
        parsed = parse_function(request.expression, x)
        f = parsed.expression
        builder.check(f)
        if request.operation in ("derivative", "derivative_at"):
            value = f
            for order in range(1, request.order + 1):
                value = differentiate(value, x, builder)
                if request.order > 1:
                    builder.add(
                        "derivative_order",
                        f"Derivative of order {order}",
                        "Differentiate the preceding derivative to obtain this order.",
                        Derivative(f, (x, order), evaluate=False),
                        value,
                    )
            if request.operation == "derivative_at":
                point = _target(request.point, infinity=False)
                substituted = value.subs(x, point)
                builder.add(
                    "evaluate_derivative",
                    "Evaluate at the point",
                    f"Substitute {x} = {point}. The solver checked the ordinary derivative.",
                    Derivative(f, (x, request.order), evaluate=False).subs(x, point),
                    substituted,
                )
                value = substituted
            if not equivalent(value, exact):
                raise UnsupportedStep("The derivation does not match the calculated derivative.")
        elif request.operation in ("antiderivative", "definite_integral"):
            value = primitive(f, x, builder)
            if request.operation == "antiderivative":
                # Match the solver's primitive up to interval-local constants.
                if not equivalent(primitive_derivative(exact, x), f):
                    raise UnsupportedStep("The calculated primitive could not be verified.")
                if not equivalent(primitive_derivative(value - exact, x), S.Zero):
                    raise UnsupportedStep("The primitives could not be reconciled.")
                builder.add(
                    "constant_of_integration",
                    "Include the constant of integration",
                    "Constants may differ between disconnected real-domain intervals. "
                    "The solver's primitive can differ by an interval-local constant.",
                    Integral(f, x),
                    value + Symbol("C", real=True),
                )
                if not equivalent(value + Symbol("C", real=True), exact):
                    builder.add(
                        "equivalent_primitive",
                        "Solver result",
                        "The derivative of this expression is the same on valid intervals.",
                        Integral(f, x),
                        exact,
                    )
            else:
                a = _target(request.lower, infinity=False)
                b = _target(request.upper, infinity=False)
                if value.has(Abs, Piecewise):
                    # Avoid applying a primitive across a nonsmooth or branch-dependent boundary.
                    raise UnsupportedStep("The primitive has branches requiring interval analysis.")
                evaluated = value.subs(x, b) - value.subs(x, a)
                if not equivalent(evaluated, exact):
                    raise UnsupportedStep(
                        "The evaluated primitive differs from the definite integral."
                    )
                for label, bound in (("upper", b), ("lower", a)):
                    builder.add(
                        f"integral_{label}_bound",
                        f"Evaluate the {label} bound",
                        f"Substitute {x} = {bound} into the antiderivative.",
                        Subs(value, x, bound),
                        value.subs(x, bound),
                    )
                builder.add(
                    "fundamental_theorem",
                    "Fundamental theorem of calculus",
                    f"Continuity on the closed interval was checked by the solver. "
                    f"Evaluate F({b}) - F({a}) using the original bound order.",
                    Integral(f, (x, a, b)),
                    evaluated,
                )
        elif request.operation in ("limit", "limit_lhopital"):
            point = _target(request.point, infinity=True)
            if point == S.Infinity:
                sides = ("-",)
            elif point == S.NegativeInfinity:
                sides = ("+",)
            else:
                sides = (
                    ("-", "+")
                    if request.direction == "both"
                    else (("-",) if request.direction == "left" else ("+",))
                )
            for side in sides:
                if point.is_finite is True and request.operation == "limit":
                    edge = point + (S.One if side == "+" else -S.One) / 16
                    interval = Interval(min(point, edge), max(point, edge))
                    if real_continuous_on_interval(parsed, x, interval):
                        value = f.subs(x, point)
                        if equivalent(value, exact):
                            builder.add(
                                "continuous_limit",
                                "Direct substitution",
                                "The function is continuous on this closed approach interval.",
                                Limit(f, x, point, dir=side),
                                value,
                            )
                            continue
                if domain_approach(parsed, x, point, side) is not True:
                    raise UnsupportedStep("Could not verify a real approach domain for L'Hôpital.")
                if request.operation == "limit" and point.is_finite is True:
                    numerator, denominator = f.as_numer_denom()
                    if numerator.is_polynomial(x) and denominator.is_polynomial(x):
                        reduced = cancel(f)
                        if reduced != f and equivalent(reduced, f):
                            value = reduced.subs(x, point)
                            if value.is_finite is True and equivalent(value, exact):
                                builder.add(
                                    "cancel_limit",
                                    "Cancel common polynomial factors",
                                    "The expressions agree on the verified punctured approach "
                                    "domain; the original point need not be defined.",
                                    Limit(f, x, point, dir=side),
                                    Limit(reduced, x, point, dir=side),
                                )
                                builder.add(
                                    "continuous_limit",
                                    "Evaluate the reduced rational function",
                                    "The reduced denominator is nonzero at the approach point.",
                                    Limit(reduced, x, point, dir=side),
                                    value,
                                )
                                continue
                if request.operation == "limit" and point.is_finite is True:
                    rationalized = f
                    if any(p.exp == S.Half for p in f.atoms(Pow)):
                        rationalized = cancel(radsimp(f))
                        if rationalized == f:
                            n, d = f.as_numer_denom()
                            if n.is_Add and len(n.args) == 2:
                                a, b = n.args
                                conjugate = a - b
                                if conjugate != 0:
                                    rationalized = cancel((a**2 - b**2) / (d * conjugate))
                    if rationalized != f and equivalent(rationalized, f):
                        edge = point + (S.One if side == "+" else -S.One) / 16
                        interval = Interval(min(point, edge), max(point, edge))
                        if interval.is_subset(continuous_domain(rationalized, x, S.Reals)) is True:
                            value = rationalized.subs(x, point)
                            if value.is_finite is True and equivalent(value, exact):
                                builder.add(
                                    "rationalize_limit",
                                    "Rationalize and simplify",
                                    "The equivalent expression is continuous on the approach "
                                    "interval. The original domain restriction still applies.",
                                    Limit(f, x, point, dir=side),
                                    Limit(rationalized, x, point, dir=side),
                                )
                                builder.add(
                                    "continuous_limit",
                                    "Evaluate the simplified expression",
                                    "Use continuity at the approach point.",
                                    Limit(rationalized, x, point, dir=side),
                                    value,
                                )
                                continue
                if request.operation == "limit" and point in (S.Infinity, S.NegativeInfinity):
                    n, d = f.as_numer_denom()
                    if n.is_polynomial(x) and d.is_polynomial(x) and n != 0:
                        pn, pd = Poly(n, x), Poly(d, x)
                        degree = pd.degree()
                        delta = pn.degree() - degree
                        ratio = pn.LC() / pd.LC()
                        if delta > 0:
                            sign = ratio * (-1 if point == S.NegativeInfinity and delta % 2 else 1)
                            value = None
                            if sign.is_positive:
                                value = S.Infinity
                            elif sign.is_negative:
                                value = S.NegativeInfinity
                        else:
                            value = ratio if delta == 0 else S.Zero
                        if value is not None and equivalent(value, exact):
                            builder.add(
                                "dominant_terms",
                                "Compare leading polynomial terms",
                                f"Numerator degree {pn.degree()}, denominator degree {degree}. "
                                "Compare the leading coefficient ratio and degree difference; "
                                "at negative infinity, odd powers reverse the sign.",
                                Limit(f, x, point, dir=side),
                                value,
                            )
                            continue
                trace = []
                checked = lhopital_limit(f, x, point, side, trace=trace)
                if checked is None or not equivalent(checked[0], exact):
                    raise UnsupportedStep(
                        "No supported verified limit technique for this expression."
                    )
                for n, d, dn, dd in trace:
                    builder.add(
                        "lhopital",
                        "L’Hôpital’s rule",
                        "The quotient is indeterminate and the derivative-denominator "
                        "conditions were checked on this side. Differentiate both terms.",
                        Limit(n / d, x, point, dir=side),
                        Limit(dn / dd, x, point, dir=side),
                    )
                _, _, dn, dd = trace[-1]
                builder.add(
                    "limit_value",
                    "Evaluate the derivative quotient",
                    "The checked one-sided symbolic limit gives this value.",
                    Limit(dn / dd, x, point, dir=side),
                    checked[0],
                )
        else:
            raise UnsupportedStep("This operation has no step adapter yet.")
    except (UnsupportedStep, ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512] or "No verified derivation found.")
    return Derivation(
        "complete",
        tuple(builder.steps),
        "Symbolic checks passed on the normalized expression. " + note[:920],
    )
