"""Verified educational steps for bounded algebra operations."""

from sympy import Symbol, factor, factor_terms

from mathforge.engine.algebra import parse_polynomial, parse_rational
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep, equivalent


def explain_algebra(request, exact, note):
    builder = Builder()
    try:
        if request.operation == "cancel_rational":
            rational, guards = parse_rational(request.expression)
            numerator = rational.numerator.as_expr()
            denominator = rational.denominator.as_expr()
            value = numerator / denominator
            if not equivalent(value, exact):
                raise UnsupportedStep("Reduced rational result does not match the solver.")
            for guard in guards:
                builder.add(
                    "domain",
                    "Preserve the original domain",
                    "This restriction remains even if a factor cancels.",
                    guard.as_expr(),
                    0,
                    relation=r"\ne",
                )
            builder.add(
                "rational_reduction",
                "Reduced rational form",
                "The bounded rational parser combines fractions and removes common factors.",
                Symbol("R"),
                value,
            )
        else:
            polynomial = parse_polynomial(request.expression)
            expanded = polynomial.as_expr()
            builder.check(expanded)
            builder.add(
                "collect_terms",
                "Collect polynomial terms",
                "Distribute products and combine coefficients of equal monomials.",
                Symbol("P"),
                expanded,
            )
            if request.operation == "substitute":
                variable = Symbol(request.variable)
                number = parse_polynomial(request.point).as_expr()
                value = expanded.subs(variable, number)
                builder.add(
                    "substitution_value",
                    "Choose the substitution value",
                    "Replace the selected variable with this exact rational number.",
                    variable,
                    number,
                )
                builder.add(
                    "evaluate_substitution",
                    "Evaluate the polynomial",
                    "Combine terms after substitution.",
                    expanded.subs(variable, number, simultaneous=True),
                    value,
                )
            elif request.operation == "factor":
                common = factor_terms(expanded)
                value = factor(expanded)
                if not equivalent(common, expanded) or not equivalent(value, expanded):
                    raise UnsupportedStep("Polynomial factorization could not be verified.")
                if common != expanded:
                    builder.add(
                        "common_factor",
                        "Extract common factors",
                        "Take out factors shared by all terms.",
                        expanded,
                        common,
                    )
                builder.add(
                    "factor_polynomial",
                    "Factor over the rational numbers",
                    "The product expands back to the original polynomial.",
                    common,
                    value,
                )
            elif request.operation == "simplify":
                value = factor_terms(expanded)
                builder.add(
                    "common_factor",
                    "Collect common factors",
                    "Extract shared factors without changing the polynomial.",
                    expanded,
                    value,
                )
            else:
                value = expanded
            if not equivalent(value, exact):
                raise UnsupportedStep("The algebra derivation differs from the solver.")
        builder.check(value)
    except (UnsupportedStep, ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
    return Derivation("complete", tuple(builder.steps), note[:1024])
