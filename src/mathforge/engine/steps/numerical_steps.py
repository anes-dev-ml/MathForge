"""Explain recorded bisection iterations and the actual numerical quadrature call."""

from sympy import Add, Integral, Mul, Rational, S, Symbol, Tuple

from mathforge.engine.advanced import _constant
from mathforge.engine.calculus import _target
from mathforge.engine.functions import parse_function
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep


def _bisection(builder, trace, exact):
    if not trace:
        raise UnsupportedStep("Missing bisection trace.")
    a, b, fa, fb = trace[0]
    builder.add(
        "root_bracket",
        "Check the starting bracket",
        f"Continuity was checked. Endpoint signs are {fa} and {fb}.",
        Symbol("I_0"),
        Tuple(a, b),
    )
    if fa == 0 or fb == 0:
        root = a if fa == 0 else b
        if root.evalf(16) != exact:
            raise UnsupportedStep("Endpoint result differs from the recorded root.")
        builder.add(
            "endpoint_root",
            "Endpoint root",
            "An endpoint has zero function value.",
            root,
            exact,
            relation=r"\approx",
        )
        return
    iterations = trace[1:]
    # Keep early and late iterations within the shared display budget.
    if not iterations or fa == fb:
        raise UnsupportedStep("Invalid sign-changing bracket trace.")
    # Validate every recorded bracket transition before displaying the history.
    for i, (left, right, midpoint, sign) in enumerate(iterations):
        if (left, right) != (a, b) or midpoint != (a + b) / 2:
            raise UnsupportedStep("A recorded midpoint does not match its bracket.")
        if i + 1 < len(iterations):
            if sign == 0:
                raise UnsupportedStep("The trace continued after a zero midpoint.")
            a, b = (midpoint, b) if sign == fa else (a, midpoint)
    selected = set(range(len(iterations)))
    if len(iterations) > 61:
        selected = set(range(30)) | set(range(len(iterations) - 30, len(iterations)))
    for i, (a, b, mid, fm) in enumerate(iterations):
        if i not in selected:
            continue
        if len(iterations) > 61 and i == len(iterations) - 30:
            builder.add(
                "root_skipped",
                "Intermediate iterations",
                "The same midpoint and sign test was repeated; intermediate rows are omitted.",
                Symbol("omitted"),
                S(len(iterations) - 60),
            )
        if i + 1 == len(iterations):
            reason = (
                "Final evaluated midpoint; the solver stops on a zero, a narrow bracket, "
                "or its iteration limit."
            )
        elif iterations[i + 1][0] == mid:
            reason = "Keep the right half of the bracket."
        else:
            reason = "Keep the left half of the bracket."
        builder.add(
            "bisection_midpoint",
            f"Iteration {i + 1}",
            f"Bracket [{a.evalf(12)}, {b.evalf(12)}]; midpoint sign {fm}. {reason}",
            Mul(Add(a, b, evaluate=False), Rational(1, 2), evaluate=False),
            mid.evalf(12),
            relation=r"\approx",
        )
    # Most runs return the last evaluated midpoint. The iteration-cap path
    # returns the next bracket midpoint instead.
    a, b, mid, fm = iterations[-1]
    if fm == 0 or float(b - a) <= 1e-10 * max(1.0, abs(float(mid))):
        expected = mid
    elif len(iterations) == 64:
        expected = (mid + b) / 2 if fm == fa else (a + mid) / 2
    else:
        raise UnsupportedStep("The trace stopped before its numerical termination condition.")
    if expected.evalf(16) != exact:
        raise UnsupportedStep("The root differs from the recorded final bracket.")
    builder.add(
        "root_result",
        "Report the approximate root",
        "The reported value is a numerical approximation, not a certified error bound.",
        Symbol("x"),
        exact,
        relation=r"\approx",
    )


def explain_numerical(request, exact, status, note, trace):
    if status != "approximate":
        return Derivation("unsupported", note="No successful numerical approximation to explain.")
    builder = Builder()
    try:
        if request.operation == "numeric_root":
            _bisection(builder, trace, exact)
        else:
            x = Symbol(request.variable, real=True)
            if request.operation == "numeric_integral":
                normalized = inspect_math_input(
                    request.expression, variables=frozenset((request.variable,))
                ).normalized
                a, b = _constant(request.lower), _constant(request.upper)
            else:
                normalized = request.expression
                a, b = (
                    _target(request.lower, infinity=False),
                    _target(request.upper, infinity=False),
                )
            f = parse_function(normalized, x).expression
            builder.add(
                "quadrature_setup",
                "Set up the definite integral",
                "The solver checked real continuity over the closed interval. "
                "The original bound order is retained.",
                Symbol("I"),
                Integral(f, (x, a, b)),
            )
            builder.add(
                "quadrature_result",
                "Numerical quadrature",
                "The solver evaluates the integral at 20-digit precision with strict evaluation. "
                "Internal quadrature nodes are not exposed; no error bound is certified.",
                Integral(f, (x, a, b)),
                exact,
                relation=r"\approx",
            )
        return Derivation("approximate", tuple(builder.steps), note[:1024])
    except (ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
