"""Bounded symbolic landmarks. Never infer a root from a plotted line segment."""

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
    pi,
    sin,
    solveset,
    tan,
)
from sympy.polys.polyerrors import CoercionFailed, PolynomialError

from mathforge.engine.functions import (
    parse_function,
    real_continuous_domain,
    real_continuous_on_interval,
)
from mathforge.engine.graph_relations import explicit_expression
from mathforge.engine.graphing import (
    MAX_GRAPH_FUNCTIONS,
    MAX_X,
    MAX_Y,
    is_parameter_path,
    validate_viewport,
)
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression
from mathforge.engine.piecewise import is_piecewise

MAX_LANDMARKS = 128
MAX_SOLUTIONS = 24
MAX_EXACT_LABEL = 160
KINDS = ("root", "intersection", "minimum", "maximum")


@dataclass(frozen=True, slots=True)
class GraphLandmark:
    kind: str
    rows: tuple[int, ...]
    x: float
    y: float
    exact_x: str
    exact_y: str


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


def analyze_graph(expressions, lower, upper):
    """Return exact isolated points within x bounds and a partial-analysis flag."""
    validate_viewport(lower, upper)
    if not 1 <= len(expressions) <= MAX_GRAPH_FUNCTIONS:
        raise InvalidExpression("Enter between one and ten visible functions.")
    x = Symbol("x", real=True)
    viewport = Interval(Rational(str(lower)), Rational(str(upper)))
    functions = {}
    partial = False
    for i, expression in enumerate(expressions):
        try:
            if is_parameter_path(expression) or is_piecewise(expression):
                partial = True
                continue
            explicit = explicit_expression(expression)
            if explicit is None:
                partial = True
                continue
            if explicit != expression:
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

    for i, parsed in functions.items():
        if len(landmarks) >= MAX_LANDMARKS:
            return tuple(landmarks), True
        roots = _candidates(parsed.expression, x, viewport)
        if roots is None:
            partial = True
        else:
            for point in roots:
                add("root", (i,), point)
        derivative = parsed.expression.diff(x)
        if not derivative.has(x):  # Constants and nonzero constant slopes have no strict extrema.
            continue
        critical = _candidates(derivative, x, viewport)
        if critical is None:
            partial = True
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

    for i, j in combinations(functions, 2):
        if len(landmarks) >= MAX_LANDMARKS:
            return tuple(landmarks), True
        roots = _candidates(functions[i].expression - functions[j].expression, x, viewport)
        if roots is None:
            partial = True
        else:
            for point in roots:
                add("intersection", (i, j), point)
    return tuple(landmarks), partial
