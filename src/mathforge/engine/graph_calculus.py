"""Transient visual calculus overlays built by the isolated calculation worker."""

import math
from dataclasses import dataclass
from enum import StrEnum

from sympy import (
    AccumBounds,
    Derivative,
    FiniteSet,
    Float,
    Integral,
    Interval,
    Limit,
    Piecewise,
    S,
    Symbol,
    integrate,
    lambdify,
    simplify,
    solveset,
)

from mathforge.engine.calculus import CalculusOperation, CalculusState, evaluate_calculus
from mathforge.engine.functions import ParsedFunction, parse_function, real_continuous_on_interval
from mathforge.engine.graph_relations import (
    MAX_RELATION_POINTS,
    explicit_expression,
    normalize_graph_side,
)
from mathforge.engine.graphing import (
    MAX_X,
    MAX_Y,
    GraphSeries,
    sample_parsed_function,
    validate_viewport,
)
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression


class GraphCalculusOperation(StrEnum):
    DERIVATIVE = "graph_derivative"
    TANGENT = "graph_tangent"
    INTEGRAL = "graph_integral"
    AREA = "graph_area"


@dataclass(frozen=True, slots=True)
class GraphCalculusOutcome:
    text: str
    note: str
    series: tuple[GraphSeries, ...]


def _constant(source):
    value = parse_function(source, None).expression
    if value.is_real is not True or value.is_finite is not True:
        raise InvalidExpression("Enter a finite real x value between -10000 and 10000.")
    try:
        approximate = float(value)
    except (ValueError, TypeError, OverflowError) as error:
        raise InvalidExpression("Could not verify the constant's numeric range.") from error
    if not math.isfinite(approximate) or abs(approximate) > MAX_X:
        raise InvalidExpression("Enter a finite real x value between -10000 and 10000.")
    return value


def _derived(parsed, x, order):
    guards = list(parsed.guards)
    expression = parsed.expression
    for _ in range(order):
        guards.append(expression)
        expression = expression.diff(x)
        if expression.has(Derivative) or expression.count_ops() > 256:
            raise CalculationLimit("Derivative exceeds the visual calculus complexity budget.")
    return ParsedFunction(expression, tuple(guards), parsed.conditions)


def _differentiable_near(parsed, derived, x, point):
    # A continuous derivative in a real two-sided neighborhood is sufficient.
    # This is deliberately conservative at cusps, holes and domain endpoints.
    single = FiniteSet(point)
    if not all(real_continuous_on_interval(item, x, single) for item in (parsed, derived)):
        return False
    for denominator in (16, 256, 4096, 65536):
        offset = S.One / denominator
        interval = Interval(point - offset, point + offset)
        if real_continuous_on_interval(derived, x, interval):
            return True
    return False


def _signed_regions(segment):
    """Close each sign-consistent polyline run against the x axis."""
    regions = {1: [], -1: []}
    current = []
    current_sign = 0

    def flush():
        if len(current) >= 2 and current_sign:
            ring = ((current[0][0], 0.0), *current, (current[-1][0], 0.0), (current[0][0], 0.0))
            regions[current_sign].append((ring,))

    def append(left, right):
        nonlocal current, current_sign
        sign = 1 if left[1] > 0 or right[1] > 0 else -1 if left[1] < 0 or right[1] < 0 else 0
        if sign != current_sign or (current and current[-1] != left):
            flush()
            current = []
            current_sign = sign
        if not sign:
            return
        if not current:
            current = [left]
        current.append(right)

    for left, right in zip(segment, segment[1:], strict=False):
        if left[1] * right[1] < 0:
            crossing = (
                left[0] + (right[0] - left[0]) * abs(left[1]) / (abs(left[1]) + abs(right[1])),
                0.0,
            )
            append(left, crossing)
            append(crossing, right)
        else:
            append(left, right)
    flush()
    return regions


MAX_AREA_INTERSECTIONS = 32


def _area_roots(gap, x, a, b):
    """Return proven, strictly ordered interior intersections, or None."""
    try:
        roots = solveset(gap, x, domain=Interval.open(a, b))
        if roots is S.EmptySet:
            return ()
        if not isinstance(roots, FiniteSet) or len(roots) > MAX_AREA_INTERSECTIONS:
            return None
        if any(
            root.has(Float) or root.is_real is not True or root.is_finite is not True
            for root in roots
        ):
            return None
        ordered = tuple(sorted(roots, key=float))
        points = (a, *ordered, b)
        if any(
            (right - left).is_positive is not True
            for left, right in zip(points, points[1:], strict=False)
        ):
            return None
        return ordered
    except (NotImplementedError, ValueError, TypeError, OverflowError):
        return None


def _exact_area(gap, x, points):
    """On each root-free interval the continuous difference has constant sign."""
    total = S.Zero
    for left, right in zip(points, points[1:], strict=False):
        try:
            value = integrate(gap, (x, left, right))
        except (NotImplementedError, ValueError, TypeError):
            return None
        if (
            value.has(Integral, Derivative, Limit, Piecewise, Float, AccumBounds)
            or value.free_symbols
            or value.is_real is not True
            or value.is_finite is not True
        ):
            return None
        total += abs(value)
    total = simplify(total)
    return total if total.is_nonnegative is True and total.is_finite is True else None


def _area_geometry(first, second, gap, x, lo, hi, roots):
    """Sample both boundaries and their difference; close separate crossing-free rings."""
    samples = [
        sample_parsed_function(parsed, x, lo, hi, "Area boundary")
        for parsed in (first, second, ParsedFunction(gap, ()))
    ]
    if any(
        sample.underresolved
        or len(sample.segments) != 1
        or sample.segments[0][0][0] != lo
        or sample.segments[0][-1][0] != hi
        for sample in samples
    ):
        return None
    crossings = [float(root) for root in roots if lo < float(root) < hi]
    if len(set(crossings)) != len(crossings):
        return None
    xs = sorted({point[0] for sample in samples for point in sample.segments[0]} | set(crossings))
    if 2 * len(xs) + 3 * len(crossings) + 1 > MAX_RELATION_POINTS:
        return None
    evaluators = [
        lambdify(x, item.expression, modules="math", docstring_limit=0) for item in (first, second)
    ]
    rings = []
    upper, lower = [], []
    crossing_set = set(crossings)
    try:
        for value in xs:
            ys = [float(evaluate(value)) for evaluate in evaluators]
            if any(not math.isfinite(y) or abs(y) > MAX_Y for y in ys):
                return None
            if value in crossing_set:
                # The symbolic intersection is exact; eliminate floating-point seams.
                ys = [sum(ys) / 2] * 2
            upper.append((value, max(ys)))
            lower.append((value, min(ys)))
            if value in crossing_set or value == hi:
                if len(upper) >= 2 and upper != lower:
                    ring = (*upper, *reversed(lower), upper[0])
                    rings.append((ring,))
                upper, lower = upper[-1:], lower[-1:]
    except (ArithmeticError, TypeError, ValueError):
        return None
    return tuple(rings)


def _between_curves(first, second_source, x, lo, hi, lower, upper):
    explicit = explicit_expression(second_source)
    if explicit is None:
        raise InvalidExpression("Area requires two explicit real functions y=f(x).")
    second = parse_function(normalize_graph_side(explicit), x)
    a, b = _constant(lower), _constant(upper)
    if (a - b).is_positive is True:
        a, b = b, a
    if (b - a).is_nonnegative is not True:
        raise InvalidExpression("Could not establish the order of the area bounds.")
    interval = FiniteSet(a) if a == b else Interval(a, b)
    if not all(real_continuous_on_interval(item, x, interval) for item in (first, second)):
        raise UndefinedExpression("Both curves must be continuous on the entire area interval.")
    note = "Gold: area between curves. Geometric area is nonnegative; shading is approximate."
    gap = simplify(first.expression - second.expression)
    if gap.count_ops() > 256:
        raise CalculationLimit("Difference exceeds the visual calculus complexity budget.")
    if a == b or gap.is_zero is True:
        return GraphCalculusOutcome("Area between curves: 0", note + " No nonzero region.", ())
    roots = _area_roots(gap, x, a, b)
    if roots is None:
        return GraphCalculusOutcome(
            "Area not evaluated exactly.",
            "Could not establish all intersections within the exact area budget; shading omitted.",
            (),
        )
    exact = _exact_area(gap, x, (a, *roots, b))
    text = f"Area between curves: {exact}" if exact is not None else "Area not evaluated exactly."
    left, right = max(float(a), lo), min(float(b), hi)
    if left >= right:
        return GraphCalculusOutcome(text, note + " No nonzero visible interval.", ())
    try:
        regions = _area_geometry(first, second, gap, x, left, right, roots)
    except (InvalidExpression, UndefinedExpression, CalculationLimit):
        regions = None
    if regions is None:
        return GraphCalculusOutcome(
            text, note + " Shading omitted: unresolved samples or vertex budget.", ()
        )
    series = (
        (GraphSeries("Between curves", (), relation="integral", regions=regions),)
        if regions
        else ()
    )
    return GraphCalculusOutcome(text, note, series)


def visual_calculus(source, operation, lo, hi, *, order=1, point="", lower="", upper="", second=""):
    validate_viewport(lo, hi)
    explicit = explicit_expression(source)
    if explicit is None:
        raise InvalidExpression("Visual calculus requires an explicit real function y=f(x).")
    explicit = normalize_graph_side(explicit)
    x = Symbol("x", real=True)
    parsed = parse_function(explicit, x)

    if operation is GraphCalculusOperation.AREA:
        return _between_curves(parsed, second, x, lo, hi, lower, upper)

    if operation is GraphCalculusOperation.DERIVATIVE:
        if type(order) is not int or not 1 <= order <= 3:
            raise InvalidExpression("Visual derivative order must be from one to three.")
        derived = _derived(parsed, x, order)
        series = sample_parsed_function(derived, x, lo, hi, "Derivative", interior_only=True)
        return GraphCalculusOutcome(
            f"Derivative (order {order}): {derived.expression}",
            "Mint: symbolic derivative sampled on the checked interior domain. " + series.note,
            (series,),
        )

    if operation is GraphCalculusOperation.TANGENT:
        at = _constant(point)
        # The anchor belongs to the mathematical operation, not to its camera.
        # An offscreen anchor is still valid; the renderer clips its marker.
        derived = _derived(parsed, x, 1)
        if not _differentiable_near(parsed, derived, x, at):
            raise UndefinedExpression(
                "A finite two-sided derivative could not be established here."
            )
        value, slope = parsed.expression.subs(x, at), derived.expression.subs(x, at)
        try:
            finite = all(math.isfinite(float(v)) and abs(float(v)) <= MAX_Y for v in (value, slope))
        except (ValueError, TypeError, OverflowError) as error:
            raise CalculationLimit("Could not bound the tangent numerically.") from error
        if not finite:
            raise CalculationLimit("Tangent exceeds the visual coordinate budget.")
        tangent = slope * (x - at) + value
        line = sample_parsed_function(ParsedFunction(tangent, ()), x, lo, hi, "Tangent")
        anchor = GraphSeries("Tangent point", (((float(at), float(value)),),))
        return GraphCalculusOutcome(
            f"At x = {at}: f(x) = {value}; slope = {slope}; tangent y = {tangent}",
            "Sky blue: exact tangent on a checked differentiable neighborhood. " + line.note,
            (line, anchor),
        )

    if operation is GraphCalculusOperation.INTEGRAL:
        left, right = _constant(lower), _constant(upper)
        if (right - left).is_nonnegative is True:
            a, b = left, right
        elif (left - right).is_nonnegative is True:
            a, b = right, left
        else:
            raise InvalidExpression("Could not establish the order of the integral bounds.")
        interval = FiniteSet(a) if a == b else Interval(a, b)
        if not real_continuous_on_interval(parsed, x, interval):
            raise UndefinedExpression(
                "Continuity on the entire integration interval could not be established."
            )
        outcome = evaluate_calculus(
            explicit, CalculusOperation.DEFINITE_INTEGRAL, lower=lower, upper=upper
        )
        exact = outcome.state is CalculusState.EXACT
        text = (
            f"Signed integral: {outcome.expression}"
            if exact
            else "Signed integral not evaluated exactly."
        )
        note = "Gold: above axis. Pink: below axis. Approximate shading clipped to the view."
        if (left - right).is_positive is True:
            note += " Reversed bounds negate the signed integral."
        lo_clip, hi_clip = max(float(a), lo), min(float(b), hi)
        if lo_clip >= hi_clip:
            return GraphCalculusOutcome(text, note + " No nonzero visible interval.", ())
        sample = sample_parsed_function(parsed, x, lo_clip, hi_clip, "Integral")
        if (
            sample.underresolved
            or len(sample.segments) != 1
            or sample.segments[0][0][0] != lo_clip
            or sample.segments[0][-1][0] != hi_clip
        ):
            return GraphCalculusOutcome(text, note + " Shading omitted: unresolved samples.", ())
        regions = _signed_regions(sample.segments[0])
        if (
            sum(len(ring) for polygons in regions.values() for p in polygons for ring in p)
            > MAX_RELATION_POINTS
        ):
            return GraphCalculusOutcome(
                text, note + " Shading omitted: vertex budget exceeded.", ()
            )
        series = tuple(
            GraphSeries(label, (), relation="integral", regions=tuple(regions[sign]))
            for sign, label in ((1, "Positive integrand"), (-1, "Negative integrand"))
            if regions[sign]
        )
        return GraphCalculusOutcome(text, note, series)

    raise InvalidExpression("Unknown visual calculus operation.")
