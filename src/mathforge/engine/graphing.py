"""Bounded real-valued graph samples on checked continuity components."""

import math
from dataclasses import dataclass

from sympy import FiniteSet, Interval, Rational, S, Symbol, Union, lambdify

from mathforge.engine.functions import parse_function, real_continuous_domain
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression

MAX_GRAPH_FUNCTIONS = 4
MAX_GRAPH_POINTS = 512  # total per curve across all segments
MAX_COMPONENTS = 48
SAMPLE_STEPS = 384
MAX_X = 10_000
MIN_WIDTH = 0.001
MAX_Y = 1e12

Point = tuple[float, float]
Segment = tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class GraphSeries:
    expression: str
    segments: tuple[Segment, ...]
    note: str = ""


def validate_viewport(lower: float, upper: float) -> None:
    for value in (lower, upper):
        if type(value) not in (int, float) or not -MAX_X <= value <= MAX_X:
            raise InvalidExpression("Graph x bounds must be finite and between -10000 and 10000.")
    if upper - lower < MIN_WIDTH and not math.isclose(upper - lower, MIN_WIDTH, abs_tol=1e-11):
        raise InvalidExpression("Graph x bounds must be increasing and at least 0.001 apart.")


def sample_graph(
    expressions: tuple[str, ...], lower: float, upper: float
) -> tuple[GraphSeries, ...]:
    validate_viewport(lower, upper)
    if not expressions:
        raise InvalidExpression("Enter at least one function.")
    if len(expressions) > MAX_GRAPH_FUNCTIONS:
        raise CalculationLimit("Plot at most four functions at once.")
    series = []
    for index, expression in enumerate(expressions, 1):
        try:
            series.append(_sample(expression, lower, upper))
        except (CalculationLimit, InvalidExpression, UndefinedExpression) as error:
            raise type(error)(f"Function {index}: {error}") from error
    return tuple(series)


def _components(domain):
    if domain == S.EmptySet:
        return ()
    components = domain.args if isinstance(domain, Union) else (domain,)
    count = sum(len(item) if isinstance(item, FiniteSet) else 1 for item in components)
    if count > MAX_COMPONENTS:
        raise CalculationLimit("Too many domain components. Use a narrower x range.")
    if any(not isinstance(item, Interval | FiniteSet) for item in components):
        raise InvalidExpression("Could not determine continuous intervals in this x range.")
    return components


def _sample(expression: str, lower: float, upper: float) -> GraphSeries:
    x = Symbol("x", real=True)
    parsed = parse_function(expression, x)
    viewport = Interval(Rational(str(lower)), Rational(str(upper)))
    try:
        domain = real_continuous_domain(parsed, x, viewport)
    except (NotImplementedError, ValueError, TypeError) as error:
        raise InvalidExpression(
            "Could not determine continuous intervals in this x range."
        ) from error
    # lambdify receives only symbolic expressions built by the restricted AST parser,
    # never raw user code. Whitelisted functions use the scalar math backend.
    evaluators = tuple(
        lambdify(x, expr, modules="math", docstring_limit=0)
        for expr in (*parsed.guards, parsed.expression)
    )
    segments = []
    omitted = False
    for component in _components(domain):
        if isinstance(component, FiniteSet):
            for value in sorted(component, key=float):
                point = float(value)
                y = _value(evaluators, point)
                if y is not None:
                    segments.append(((point, y),))
                else:
                    omitted = True
            continue
        lo, hi = float(component.start), float(component.end)
        if lo >= hi:
            omitted = True
            continue
        steps = max(1, math.ceil(SAMPLE_STEPS * (hi - lo) / (upper - lower)))
        # Keep open endpoints strictly inside their intervals; avoid generating
        # enormous pole values by sampling halfway into the first/last cell.
        first = 0.5 if component.left_open else 0.0
        last = steps - 0.5 if component.right_open else float(steps)
        if first == last:
            first, last = 0.25, 0.75
        current = []
        for index in range(steps + 1):
            fraction = (first + (last - first) * index / steps) / steps
            point = min(hi, max(lo, lo + (hi - lo) * fraction))
            if (component.left_open and point <= lo) or (component.right_open and point >= hi):
                omitted = True
                continue
            if current and point <= current[-1][0]:
                continue
            y = _value(evaluators, point)
            if y is None:
                omitted = True
                if current:
                    segments.append(tuple(current))
                    current = []
            else:
                current.append((point, y))
        if current:
            segments.append(tuple(current))
    segments.sort(key=lambda segment: segment[0][0])
    if sum(map(len, segments)) > MAX_GRAPH_POINTS:
        raise CalculationLimit("Graph exceeds its point budget.")
    if not segments:
        note = "No finite real samples in this range."
    elif omitted:
        note = "Non-real, overflowing or very large samples were omitted."
    else:
        note = ""
    return GraphSeries(expression, tuple(segments), note)


def _value(evaluators, point: float) -> float | None:
    try:
        for evaluate in evaluators:
            value = complex(evaluate(point))
            if not math.isfinite(value.real) or value.imag != 0:
                return None
        return value.real if abs(value.real) <= MAX_Y else None
    except (ArithmeticError, TypeError, ValueError):
        return None
