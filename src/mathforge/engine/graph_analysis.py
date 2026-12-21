"""Bounded exact landmarks and validated numerical crossings."""

import math
from dataclasses import dataclass
from itertools import combinations

from sympy import (
    FiniteSet,
    Interval,
    Poly,
    Pow,
    Rational,
    S,
    Symbol,
    Union,
    cos,
    lambdify,
    pi,
    sin,
    solveset,
    tan,
)
from sympy.polys.polyerrors import CoercionFailed, PolynomialError

from mathforge.engine.functions import (
    ParsedFunction,
    parse_function,
    real_continuous_domain,
    real_continuous_on_interval,
)
from mathforge.engine.graph_relations import equality_polynomial, explicit_expression
from mathforge.engine.graphing import (
    MAX_GRAPH_FUNCTIONS,
    MAX_X,
    MAX_Y,
    is_parameter_path,
    sample_parsed_function,
    validate_viewport,
)
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression
from mathforge.engine.piecewise import is_piecewise

MAX_LANDMARKS = 128
MAX_SOLUTIONS = 24
MAX_EXACT_LABEL = 160
MAX_NUMERIC_EQUATIONS = 16
NUMERIC_POINT_BUDGET = 1024
KINDS = ("root", "intersection", "minimum", "maximum")


@dataclass(frozen=True, slots=True)
class GraphLandmark:
    kind: str
    rows: tuple[int, ...]
    x: float
    y: float
    exact_x: str
    exact_y: str
    approximate: bool = False


def _candidates(expr, x, viewport):
    """Only solve bounded rational-polynomial or single affine trig equations."""
    if expr.is_zero is True:
        return None  # Infinite solutions, not isolated landmarks.
    if not expr.has(x):
        return ()
    if expr.count_ops() > 40:
        return None
    if expr.is_rational_function(x):
        # Reject large powers before polynomial expansion.
        if any(p.exp.is_Integer and abs(p.exp) > 8 for p in expr.atoms(Pow)):
            return None
        numerator, denominator = expr.as_numer_denom()
        try:
            polys = [Poly(part, x, domain="QQ") for part in (numerator, denominator)]
        except (CoercionFailed, PolynomialError, ValueError, TypeError):
            return None
        if any(poly.degree() > 4 for poly in polys):
            return None
    else:
        atoms = expr.atoms(sin, cos, tan)
        if len(atoms) != 1:
            return None
        atom = next(iter(atoms))
        phase = atom.args[0]
        rate = phase.diff(x)
        if rate.has(x) or rate.is_real is not True:
            return None
        try:
            if abs(float(rate)) * float(viewport.measure) / float(pi) > MAX_SOLUTIONS:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
        t = Symbol("t", real=True)
        try:
            if Poly(expr.xreplace({atom: t}), t).degree() != 1:
                return None
        except PolynomialError:
            return None
        if expr.xreplace({atom: t}).has(x):
            return None
    try:
        result = solveset(expr, x, domain=viewport)
        if result == S.EmptySet:
            return ()
        if isinstance(result, FiniteSet) and len(result) <= MAX_SOLUTIONS:
            return tuple(sorted(result, key=float))
    except (NotImplementedError, ValueError, TypeError, ArithmeticError):
        pass
    return None


def _numeric_crossings(expr, x, viewport, functions):
    """Locate sign-changing roots inside checked runs; evaluate the actual equation.

    Never interpolate a displayed line or bridge a missing domain interval.
    Tangencies not resolved symbolically are not guaranteed to be found.
    """
    if expr.is_zero is True or not expr.has(x) or expr.count_ops() > 40:
        return ()
    guarded = ParsedFunction(
        expr,
        tuple(g for f in functions for g in (*f.guards, f.expression)),
        tuple(c for f in functions for c in f.conditions),
    )
    try:
        series = sample_parsed_function(
            guarded,
            x,
            float(viewport.start),
            float(viewport.end),
            "",
            point_budget=NUMERIC_POINT_BUDGET,
        )
        evaluate = lambdify(x, expr, modules="math", docstring_limit=0)
    except (
        CalculationLimit,
        InvalidExpression,
        UndefinedExpression,
        NotImplementedError,
        ValueError,
        TypeError,
        ArithmeticError,
    ):
        return ()
    found = []

    def value(at):
        try:
            result = float(evaluate(at))
            return result if math.isfinite(result) else None
        except (ValueError, TypeError, ArithmeticError):
            return None

    def add(point, direction):
        if not any(abs(point - previous) <= 1e-10 * max(1, abs(point)) for previous, _ in found):
            found.append((point, direction))

    for segment in series.segments:
        for i, (a, fa) in enumerate(segment):
            if len(found) >= MAX_SOLUTIONS:
                return tuple(found)
            if fa == 0:
                # Do not treat runs of numerical zeros as isolated crossings.
                left = segment[i - 1][1] if i else None
                right = segment[i + 1][1] if i + 1 < len(segment) else None
                if (
                    (left or right)
                    and left != 0
                    and right != 0
                    and (expr.subs(x, Rational(str(a))).is_zero is True)
                ):
                    left = left or 0
                    right = right or 0
                    direction = 1 if left < 0 < right else -1 if right < 0 < left else 0
                    add(a, direction)
            if i + 1 == len(segment):
                continue
            b, fb = segment[i + 1]
            if not (fa < 0 < fb or fb < 0 < fa):
                continue
            # Verify original domain guards over the complete bracket.
            bracket = Interval(Rational(str(a)), Rational(str(b)))
            if not real_continuous_on_interval(guarded, x, bracket):
                continue
            direction = 1 if fa < 0 else -1
            lo, hi, flo = a, b, fa
            for _ in range(64):
                mid = lo + (hi - lo) / 2
                fm = value(mid)
                if fm is None:
                    break
                if fm == 0 or mid in (lo, hi):
                    break
                if (flo < 0) == (fm < 0):
                    lo, flo = mid, fm
                else:
                    hi = mid
            if fm is not None and abs(fm) <= 1e-8:
                add(mid, direction)
    return tuple(found)


def analyze_graph(expressions, lower, upper):
    """Return isolated exact or approximate points and a partial-analysis flag."""
    validate_viewport(lower, upper)
    if not 1 <= len(expressions) <= MAX_GRAPH_FUNCTIONS:
        raise InvalidExpression("Enter between one and ten visible functions.")
    x = Symbol("x", real=True)
    viewport = Interval(Rational(str(lower)), Rational(str(upper)))
    functions = {}
    equalities = {}
    partial = False
    for i, expression in enumerate(expressions):
        try:
            if is_parameter_path(expression) or is_piecewise(expression):
                partial = True
                continue
            explicit = explicit_expression(expression)
            if explicit is None:
                partial = True  # Implicit extrema and implicit/implicit pairs are not solved.
                poly = equality_polynomial(expression)
                if poly is not None:
                    px, py = poly.gens
                    equalities[i] = poly.as_expr().subs({px: x, py: Symbol("y", real=True)})
                continue
            explicit = inspect_math_input(explicit, variables=frozenset("x")).normalized
            parsed = parse_function(explicit, x)
            functions[i] = parsed
        except (InvalidExpression, UndefinedExpression, CalculationLimit):
            partial = True
    landmarks = []

    def add(kind, rows, point):
        nonlocal partial
        if len(landmarks) >= MAX_LANDMARKS:
            partial = True
            return
        for row in rows:
            if not real_continuous_on_interval(functions[row], x, FiniteSet(point)):
                partial = True
                return
        ordinate = functions[rows[0]].expression.subs(x, point)
        if kind == "root":
            if ordinate.is_zero is not True:
                partial = True
                return
            ordinate = S.Zero
        if kind == "intersection":
            difference = ordinate - functions[rows[1]].expression.subs(x, point)
            if difference.is_zero is not True:
                partial = True
                return
        try:
            xf, yf = float(point), float(ordinate)
        except (ValueError, TypeError, OverflowError):
            partial = True
            return
        sx, sy = str(point), str(ordinate)
        if not (-MAX_X <= xf <= MAX_X and -MAX_Y <= yf <= MAX_Y):
            partial = True
            return
        if max(len(sx), len(sy)) > MAX_EXACT_LABEL:
            partial = True
            return
        landmarks.append(GraphLandmark(kind, rows, xf, yf, sx, sy))

    numeric_equations = 0

    def numeric(kind, rows, expr):
        nonlocal numeric_equations, partial
        partial = True
        if numeric_equations >= MAX_NUMERIC_EQUATIONS or expr.is_zero is True:
            return
        numeric_equations += 1
        originals = tuple(functions[i] for i in rows)
        for xf, direction in _numeric_crossings(expr, x, viewport, originals):
            if len(landmarks) >= MAX_LANDMARKS:
                return
            point = Rational(str(xf))
            if not all(real_continuous_on_interval(f, x, FiniteSet(point)) for f in originals):
                continue
            if kind == "extremum" and (
                direction == 0 or not float(viewport.start) < xf < float(viewport.end)
            ):
                continue
            try:
                ordinates = [float(f.expression.subs(x, point)) for f in originals]
            except (TypeError, ValueError, ArithmeticError):
                continue
            if not all(math.isfinite(y) and abs(y) <= MAX_Y for y in ordinates):
                continue
            yf = ordinates[0]
            if kind == "root":
                if abs(yf) > 1e-8:
                    continue
                yf = 0.0
            elif kind == "intersection":
                if abs(yf - ordinates[1]) > 1e-8:
                    continue
            actual_kind = (
                ("minimum" if direction > 0 else "maximum") if kind == "extremum" else kind
            )
            landmarks.append(
                GraphLandmark(
                    actual_kind,
                    rows,
                    xf,
                    yf,
                    format(xf, ".10g"),
                    format(yf, ".10g"),
                    True,
                )
            )

    for i, parsed in functions.items():
        if len(landmarks) >= MAX_LANDMARKS:
            partial = True
            break
        roots = _candidates(parsed.expression, x, viewport)
        if roots is None:
            numeric("root", (i,), parsed.expression)
        else:
            for point in roots:
                add("root", (i,), point)
        derivative = parsed.expression.diff(x)
        if not derivative.has(x):  # Constants and nonzero constant slopes have no strict extrema.
            continue
        critical = _candidates(derivative, x, viewport)
        if critical is None:
            numeric("extremum", (i,), derivative)
            continue
        try:
            domain = real_continuous_domain(parsed, x, viewport)
            components = domain.args if isinstance(domain, Union) else (domain,)
            for component in components:
                if not isinstance(component, Interval):
                    continue
                interior = [p for p in critical if component.interior.contains(p) is S.true]
                bounds = [component.start, *interior, component.end]
                for j, point in enumerate(interior, 1):
                    left = derivative.subs(x, (bounds[j - 1] + point) / 2)
                    right = derivative.subs(x, (point + bounds[j + 1]) / 2)
                    if not real_continuous_on_interval(
                        parsed, x, Interval.open(bounds[j - 1], bounds[j + 1])
                    ):
                        partial = True
                        continue
                    if left.is_negative and right.is_positive:
                        add("minimum", (i,), point)
                    elif left.is_positive and right.is_negative:
                        add("maximum", (i,), point)
                    elif not (
                        (left.is_positive and right.is_positive)
                        or (left.is_negative and right.is_negative)
                    ):
                        partial = True
        except (NotImplementedError, ValueError, TypeError, ArithmeticError):
            partial = True

    # Axis crossings of implicit equalities: reduce P(x, 0)=0. An entire
    # coincident axis is not an isolated root.
    y = Symbol("y", real=True)
    for i, relation in equalities.items():
        axis = relation.subs(y, 0)
        for point in _candidates(axis, x, viewport) or ():
            if len(landmarks) >= MAX_LANDMARKS:
                break
            if axis.subs(x, point).is_zero is not True:
                continue
            xf, sx = float(point), str(point)
            if abs(xf) <= MAX_X and len(sx) <= MAX_EXACT_LABEL:
                landmarks.append(GraphLandmark("root", (i,), xf, 0.0, sx, "0"))

    individual = landmarks
    landmarks = []
    numeric_equations = 0
    for i, j in combinations(functions, 2):
        if len(landmarks) >= MAX_LANDMARKS:
            partial = True
            break
        difference = functions[i].expression - functions[j].expression
        roots = _candidates(difference, x, viewport)
        if roots is None:
            numeric("intersection", (i, j), difference)
        else:
            for point in roots:
                add("intersection", (i, j), point)
    # Intersect a true implicit equality with an explicit function by substituting
    # y=f(x) into its equation. Reuse bounded root search, not screen polylines.
    # Original function guards must hold, including holes removed by simplification.
    for i, relation in equalities.items():
        for j, parsed in functions.items():
            if len(landmarks) >= MAX_LANDMARKS:
                break
            equation = relation.subs(y, parsed.expression)
            rows = tuple(sorted((i, j)))
            roots = _candidates(equation, x, viewport)
            approximate = roots is None
            if approximate:
                if numeric_equations >= MAX_NUMERIC_EQUATIONS:
                    continue
                numeric_equations += 1
                roots = tuple(
                    Rational(str(at))
                    for at, _ in _numeric_crossings(equation, x, viewport, (parsed,))
                )
            for point in roots:
                if len(landmarks) >= MAX_LANDMARKS:
                    break
                if not real_continuous_on_interval(parsed, x, FiniteSet(point)):
                    continue
                ordinate = parsed.expression.subs(x, point)
                try:
                    xf, yf = float(point), float(ordinate)
                    residual = equation.subs(x, point)
                    valid = (
                        abs(float(residual)) <= 1e-8 if approximate else residual.is_zero is True
                    )
                except (ValueError, TypeError, ArithmeticError):
                    continue
                if not valid or not (-MAX_X <= xf <= MAX_X and -MAX_Y <= yf <= MAX_Y):
                    continue
                sx, sy = (
                    (format(xf, ".10g"), format(yf, ".10g"))
                    if approximate
                    else (str(point), str(ordinate))
                )
                if max(len(sx), len(sy)) <= MAX_EXACT_LABEL:
                    landmarks.append(
                        GraphLandmark("intersection", rows, xf, yf, sx, sy, approximate)
                    )

    if len(individual) + len(landmarks) > MAX_LANDMARKS:
        partial = True
        # Preserve room for both per-curve and pairwise results under the cap.
        individual_limit = max(MAX_LANDMARKS // 2, MAX_LANDMARKS - len(landmarks))
        individual = individual[:individual_limit]
        landmarks = landmarks[: MAX_LANDMARKS - len(individual)]
    return tuple(individual + landmarks), partial
