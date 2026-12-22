"""Exact polynomial and rational equation derivations using checked factors."""

from sympy import Complement, Eq, FiniteSet, Mul, Or, S, Subs, Symbol, real_root, sqrt

from mathforge.engine.algebra import parse_polynomial, parse_rational
from mathforge.engine.equations import _variables, normalize_equation
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep


def _low_degree_roots(poly, x, domain, builder):
    """Solve a nonzero constant, linear or quadratic factor in the chosen domain."""
    eq = Eq(poly.as_expr(), 0, evaluate=False)
    if poly.degree() == 0:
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
        if domain == "real" and delta.is_negative is True:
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
        raise UnsupportedStep("An irreducible factor has degree greater than two.")
    return candidates


def _factor_roots(poly, x, domain, builder):
    """Use the zero-product property after checking exact factor reconstruction."""
    builder.check(poly.as_expr())
    if poly.degree() <= 2:
        return _low_degree_roots(poly, x, domain, builder)
    # A pure power equation has an elementary real solution even if irreducible over QQ.
    degree = poly.degree()
    if domain == "real" and all(power in ((degree,), (0,)) for power, _ in poly.terms()):
        a, b = poly.LC(), poly.TC()
        target = -b / a
        builder.add(
            "isolate_power",
            "Isolate the power",
            f"Subtract the constant and divide by the nonzero coefficient {a}.",
            Eq(poly.as_expr(), 0, evaluate=False),
            Eq(x**degree, target, evaluate=False),
            relation=r"\Longleftrightarrow",
        )
        if degree % 2:
            roots = FiniteSet(real_root(target, degree))
            reason = "An odd real power is strictly increasing, so there is exactly one real root."
        elif target < 0:
            roots = S.EmptySet
            reason = "An even real power cannot be negative."
        else:
            root = real_root(target, degree)
            roots = FiniteSet(-root, root)
            reason = (
                "An even power gives both signs of the nonnegative root; zero occurs only once."
            )
        builder.add(
            "real_power_roots",
            "Take the real root",
            reason,
            Eq(x**degree, target, evaluate=False),
            roots,
            relation=r"\Longrightarrow",
        )
        return roots
    coefficient, factors = poly.factor_list()
    if not factors or coefficient == 0 or any(factor.degree() > 2 for factor, _ in factors):
        raise UnsupportedStep(
            "Only higher-degree polynomials with linear or quadratic factors are supported."
        )
    product = Mul(
        coefficient, *(factor.as_expr() ** power for factor, power in factors), evaluate=False
    )
    if (product - poly.as_expr()).expand() != 0:
        raise UnsupportedStep("The polynomial factorization could not be verified.")
    builder.add(
        "equation_factorization",
        "Factor the polynomial",
        "The product was checked by expansion. A nonzero constant cannot contribute roots.",
        Eq(poly.as_expr(), 0, evaluate=False),
        Eq(product, 0, evaluate=False),
        relation=r"\Longleftrightarrow",
    )
    builder.add(
        "zero_product",
        "Apply the zero-product property",
        "At least one distinct factor must be zero. Repeated factors give the same roots.",
        Eq(product, 0, evaluate=False),
        Or(*(Eq(factor.as_expr(), 0, evaluate=False) for factor, _ in factors)),
        relation=r"\Longleftrightarrow",
    )
    candidates = S.EmptySet
    for index, (factor, power) in enumerate(factors, 1):
        builder.add(
            "factor_equation",
            f"Solve factor {index}",
            "The zero-product property gives this equation; "
            f"multiplicity {power} does not change the solution set.",
            Eq(factor.as_expr() ** power, 0, evaluate=False),
            Eq(factor.as_expr(), 0, evaluate=False),
            relation=r"\Longleftrightarrow",
        )
        candidates = candidates.union(_low_degree_roots(factor, x, domain, builder))
    builder.add(
        "factor_root_union",
        "Combine factor solutions",
        "Take the union of the roots in the selected domain; repeated roots appear once.",
        Symbol("candidates"),
        candidates,
    )
    return candidates


def _identity_domain(guards, x, domain, builder):
    universe = S.Reals if domain == "real" else S.Complexes
    excluded = S.EmptySet
    for guard in guards:
        builder.add(
            "identity_guard",
            "Find excluded values",
            "Solve the zero equation for this original nonzero restriction.",
            guard.as_expr(),
            S.Zero,
            relation=r"\ne",
        )
        roots = _factor_roots(guard, x, domain, builder)
        if any(guard.as_expr().subs(x, root).simplify().is_zero is not True for root in roots):
            raise UnsupportedStep("An excluded value could not be verified.")
        excluded = excluded.union(roots)
    builder.add(
        "excluded_values",
        "Collect excluded values",
        "A zero of any original restriction is excluded, even after cancellation.",
        Symbol("E"),
        excluded,
    )
    result = Complement(universe, excluded)
    builder.add(
        "identity_domain",
        "Determine the identity domain",
        "Every value in the chosen domain except the excluded values satisfies the identity.",
        Symbol("S"),
        Complement(universe, excluded, evaluate=False),
    )
    return result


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
            if rational:
                candidates = _identity_domain(guards, x, request.domain, builder)
            else:
                builder.add(
                    "identity",
                    "Identity",
                    "Every value in the selected domain satisfies 0 = 0.",
                    eq,
                    candidates,
                    relation=r"\Longrightarrow",
                )
        else:
            candidates = _factor_roots(poly, x, request.domain, builder)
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
        if rational or poly.degree() > 2:
            builder.add(
                "solution_set",
                "Final solution set",
                "Keep only candidates satisfying every original nonzero restriction."
                if rational
                else "Collect the verified solutions in the selected domain.",
                Symbol("S"),
                candidates,
            )
        return Derivation(
            "complete", tuple(builder.steps), "Exact solution set checked. " + note[:980]
        )
    except (ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
