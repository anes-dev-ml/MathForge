"""Exact low-degree polynomial equation derivations."""

from sympy import Eq, FiniteSet, S, Subs, Symbol, sqrt

from mathforge.engine.algebra import parse_polynomial, parse_rational
from mathforge.engine.equations import _variables, normalize_equation
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep


def explain_equation(request, exact, note):
    builder = Builder()
    try:
        (x,) = _variables(request.variables)
        left, right = normalize_equation(request.expression, frozenset({str(x)}))
        guards = ()
        rational = request.operation == "solve_rational"
        if rational:
            difference, guards = parse_rational(f"({left})-({right})", (x,))
            poly = difference.numerator
            f = poly.as_expr()
            residual = f / difference.denominator.as_expr()
            for guard in guards:
                g = guard.as_expr()
                builder.add(
                    "domain",
                    "Original nonzero restriction",
                    "This restriction survives even if the factor cancels.",
                    g,
                    S.Zero,
                    relation=r"\ne",
                )
            builder.add(
                "rational_residual",
                "Combine the rational equation",
                "Subtract the right-hand side and combine fractions; retain all restrictions.",
                Eq(residual, 0, evaluate=False),
                Eq(f, 0, evaluate=False),
                relation=r"\Longleftrightarrow",
            )
            if poly.is_zero:
                raise UnsupportedStep("Rational identities require a set-domain derivation.")
        else:
            lhs, rhs = (parse_polynomial(side, (x,)).as_expr() for side in (left, right))
            poly = parse_polynomial(f"({left})-({right})", (x,))
            f = poly.as_expr()
            builder.add(
                "move_terms",
                "Move terms to one side",
                "Subtract the right-hand side from both sides and collect polynomial terms.",
                Eq(lhs, rhs, evaluate=False),
                Eq(f, 0, evaluate=False),
                relation=r"\Longleftrightarrow",
            )
        builder.check(f)
        eq = Eq(f, 0, evaluate=False)
        if poly.is_zero:
            candidates = S.Reals if request.domain == "real" else S.Complexes
            builder.add(
                "identity",
                "Identity",
                "Every value in the selected domain satisfies 0 = 0.",
                eq,
                candidates,
                relation=r"\Longrightarrow",
            )
        elif poly.degree() == 0:
            candidates = S.EmptySet
            builder.add(
                "contradiction",
                "Contradiction",
                "A nonzero constant cannot equal zero.",
                eq,
                candidates,
                relation=r"\Longrightarrow",
            )
        elif poly.degree() == 1:
            a, b = poly.all_coeffs()
            builder.add(
                "isolate",
                "Isolate the variable term",
                "Subtract the constant from both sides.",
                eq,
                Eq(a * x, -b, evaluate=False),
                relation=r"\Longleftrightarrow",
            )
            candidates = FiniteSet(-b / a)
            builder.add(
                "divide",
                "Divide by the nonzero coefficient",
                f"The coefficient {a} is nonzero.",
                Eq(a * x, -b, evaluate=False),
                Eq(x, -b / a, evaluate=False),
                relation=r"\Longleftrightarrow",
            )
        elif poly.degree() == 2:
            a, b, c = poly.all_coeffs()
            delta = b * b - 4 * a * c
            builder.add(
                "discriminant",
                "Calculate the discriminant",
                f"Use b² − 4ac with a = {a}, b = {b}, c = {c}.",
                Symbol("Delta"),
                delta,
            )
            if request.domain == "real" and delta.is_negative is True:
                candidates = S.EmptySet
                builder.add(
                    "negative_discriminant",
                    "No real roots",
                    "A negative discriminant gives no roots in the real domain.",
                    eq,
                    candidates,
                    relation=r"\Longrightarrow",
                )
            else:
                candidates = FiniteSet((-b + sqrt(delta)) / (2 * a), (-b - sqrt(delta)) / (2 * a))
                builder.add(
                    "quadratic_formula",
                    "Apply the quadratic formula",
                    "Use x = (−b ± √Δ)/(2a). Repeated roots appear once.",
                    eq,
                    candidates,
                    relation=r"\Longrightarrow",
                )
        else:
            raise UnsupportedStep(
                "Detailed polynomial solving currently supports degree at most 2."
            )
        if isinstance(candidates, FiniteSet):
            accepted = []
            for root in candidates:
                if f.subs(x, root).simplify().is_zero is not True:
                    raise UnsupportedStep("A candidate root could not be verified.")
                rejected = False
                for guard in guards:
                    test = guard.as_expr().subs(x, root).simplify()
                    if test.is_zero is True:
                        builder.add(
                            "excluded_root",
                            "Reject a restricted candidate",
                            f"{x} = {root} makes an original restriction zero.",
                            Subs(guard.as_expr(), x, root),
                            S.Zero,
                        )
                        rejected = True
                        break
                    if test.is_zero is not False:
                        raise UnsupportedStep("An original nonzero restriction is unresolved.")
                if rejected:
                    continue
                accepted.append(root)
                builder.add(
                    "check_root",
                    "Verify a solution",
                    f"Substitute {x} = {root} in the residual. All original restrictions hold.",
                    Subs(f, x, root),
                    S.Zero,
                )
            candidates = FiniteSet(*accepted)
        if candidates != exact:
            raise UnsupportedStep("The derived solution set differs from the solver result.")
        if rational:
            builder.add(
                "solution_set",
                "Final solution set",
                "Keep only candidates satisfying every original nonzero restriction.",
                Symbol("S"),
                candidates,
            )
        return Derivation(
            "complete", tuple(builder.steps), "Exact solution set checked. " + note[:980]
        )
    except (ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
