"""Bounded real-valued graph samples on checked continuity components."""

import math
import re
from dataclasses import dataclass, replace

from sympy import FiniteSet, Interval, Rational, S, Symbol, Union, cos, lambdify, limit, sin, tan

from mathforge.engine.functions import (
    ParsedFunction,
    parse_function,
    real_continuous_domain,
    real_continuous_on_interval,
)
from mathforge.engine.graph_relations import Polygon, explicit_expression, sample_relation
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import (
    MAX_INPUT_LENGTH,
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
)
from mathforge.engine.piecewise import MAX_PIECEWISE_BRANCHES, is_piecewise, parse_piecewise

MAX_GRAPH_FUNCTIONS = 10
MAX_GRAPH_POINTS = 4096  # total per curve across all segments
MAX_EVALUATIONS = 8 * MAX_GRAPH_POINTS
MAX_COMPONENTS = 48
BASE_STEPS = 128
POLAR_BASE_STEPS = 384
SAMPLES_PER_PERIOD = 16
MAX_REFINEMENT_DEPTH = 12
PROBE_FRACTIONS = (0.3819660112501051, 0.5, 0.7236067977499789)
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
    underresolved: bool = False
    error: str = ""
    relation: str = "function"
    regions: tuple[Polygon, ...] = ()
    endpoints: tuple[tuple[float, float, bool], ...] = ()


def validate_viewport(lower: float, upper: float) -> None:
    for value in (lower, upper):
        if type(value) not in (int, float) or not -MAX_X <= value <= MAX_X:
            raise InvalidExpression("Graph x bounds must be finite and between -10000 and 10000.")
    if upper - lower < MIN_WIDTH and not math.isclose(upper - lower, MIN_WIDTH, abs_tol=1e-11):
        raise InvalidExpression("Graph x bounds must be increasing and at least 0.001 apart.")


def validate_y_viewport(lower: float, upper: float) -> None:
    for value in (lower, upper):
        if type(value) not in (int, float) or not -MAX_Y <= value <= MAX_Y:
            raise InvalidExpression("Graph y bounds must be finite and within ±1e12.")
    if upper <= lower or upper - lower < MIN_WIDTH - 1e-11:
        raise InvalidExpression("Graph y bounds must be increasing and at least 0.001 apart.")


def sample_graph(
    expressions: tuple[str, ...],
    lower: float,
    upper: float,
    y_lower: float = -10.0,
    y_upper: float = 10.0,
) -> tuple[GraphSeries, ...]:
    validate_viewport(lower, upper)
    validate_y_viewport(y_lower, y_upper)
    if not expressions:
        raise InvalidExpression("Enter at least one function.")
    if len(expressions) > MAX_GRAPH_FUNCTIONS:
        raise CalculationLimit(f"Plot at most {MAX_GRAPH_FUNCTIONS} functions at once.")
    series = []
    first_error = None
    for index, expression in enumerate(expressions, 1):
        try:
            if is_piecewise(expression):
                series.append(sample_piecewise(expression, lower, upper))
                continue
            if is_polar(expression):
                series.append(sample_polar(expression))
                continue
            if is_parametric(expression):
                series.append(sample_parametric(expression))
                continue
            explicit = explicit_expression(expression)
            if explicit is None:
                geometry = sample_relation(expression, lower, upper, y_lower, y_upper)
                series.append(
                    GraphSeries(
                        expression,
                        geometry.segments,
                        geometry.note,
                        relation=geometry.relation,
                        regions=geometry.regions,
                    )
                )
            else:
                if explicit != expression:
                    explicit = inspect_math_input(explicit, variables=frozenset("x")).normalized
                series.append(replace(_sample(explicit, lower, upper), expression=expression))
        except (CalculationLimit, InvalidExpression, UndefinedExpression) as error:
            if first_error is None:
                first_error = type(error)(f"Function {index}: {error}")
            series.append(GraphSeries(expression, (), error=str(error)[:1024]))
    if all(curve.error for curve in series) and first_error is not None:
        raise first_error
    return tuple(series)


_PARAMETRIC = re.compile(r"^param\s*\(")
_POLAR = re.compile(r"^polar\s*\(")


def is_parametric(source: str) -> bool:
    """Recognize the dedicated curve syntax before ordinary expression parsing."""
    return bool(_PARAMETRIC.match(source.strip()))


def is_polar(source: str) -> bool:
    return bool(_POLAR.match(source.strip()))


def is_parameter_path(source: str) -> bool:
    return is_parametric(source) or is_polar(source)


def _normalize_path(source, *, prefix, pattern, coordinates, parameters, angular=False):
    """Validate bounded scalar arguments shared by parametric and polar syntax."""
    label = "Polar" if angular else "Parametric"
    if len(source) > MAX_INPUT_LENGTH:
        raise CalculationLimit(f"{label} expression exceeds 512 characters.")
    source = source.strip()
    match = pattern.match(source)
    if not match or not source.endswith(")"):
        raise InvalidExpression(
            "Use polar(r(theta), theta_min, theta_max)."
            if angular
            else "Use param(x(t), y(t), t_min, t_max)."
        )
    parts = source[match.end() : -1].split(",")
    if len(parts) != coordinates + 2 or not all(part.strip() for part in parts):
        raise InvalidExpression(
            "Polar curves need a radius and two angular bounds."
            if angular
            else "Parametric curves need x(t), y(t), t_min and t_max."
        )
    if angular:
        # Normalize only the dedicated angle alias, never arbitrary identifiers.
        parts = [
            re.sub(r"(?<![A-Za-z])theta(?![A-Za-z])", "t", part.replace("θ", "t")) for part in parts
        ]
    normalized = [
        inspect_math_input(
            part,
            variables=frozenset(
                ("t" if index < coordinates else "") + ("abc" if parameters else "")
            ),
        ).normalized
        for index, part in enumerate(parts)
    ]
    result = prefix + "(" + ",".join(normalized) + ")"
    if len(result) > MAX_INPUT_LENGTH:
        raise CalculationLimit(f"Normalized {label.lower()} expression exceeds 512 characters.")
    return result


def normalize_parametric(source: str, *, parameters=False) -> str:
    return _normalize_path(
        source, prefix="param", pattern=_PARAMETRIC, coordinates=2, parameters=parameters
    )


def normalize_polar(source: str, *, parameters=False) -> str:
    return _normalize_path(
        source, prefix="polar", pattern=_POLAR, coordinates=1, parameters=parameters, angular=True
    )


def _parameter_range(lower, upper):
    a, b = (parse_function(source, None).expression for source in (lower, upper))
    if any(value.is_real is not True or value.is_finite is not True for value in (a, b)):
        raise InvalidExpression("Parameter bounds must be finite real constants.")
    try:
        lo, hi = float(a), float(b)
    except (ValueError, TypeError, OverflowError) as error:
        raise InvalidExpression("Could not establish the parameter range.") from error
    if (
        (b - a).is_positive is not True
        or not -MAX_X <= lo < hi <= MAX_X
        or hi - lo < MIN_WIDTH - 1e-11
    ):
        raise InvalidExpression(
            "Parameter bounds must increase, stay within ±10000 and be at least 0.001 apart."
        )
    return lo, hi


def _parametric_segments(xs, ys, evaluate_x, evaluate_y):
    """Merge only intersecting scalar sample runs in parameter order.

    Both coordinates are evaluated at the shared parameter nodes. No path edge
    spans a missing run of either scalar component.
    """
    segments = []
    count = 0
    i = j = 0
    omitted = False
    while i < len(xs) and j < len(ys):
        xrun, yrun = xs[i], ys[j]
        lo, hi = max(xrun[0][0], yrun[0][0]), min(xrun[-1][0], yrun[-1][0])
        if lo <= hi:
            nodes = sorted({lo, hi} | {t for run in (xrun, yrun) for t, _ in run if lo <= t <= hi})
            current = []
            for t in nodes:
                x, y = _value(evaluate_x, t), _value(evaluate_y, t)
                if x is None or y is None or abs(x) > MAX_X:
                    omitted = True
                    if current:
                        segments.append(tuple(current))
                        current = []
                    continue
                if current and current[-1] == (x, y):
                    continue
                count += 1
                if count > MAX_GRAPH_POINTS:
                    return (), True, omitted
                current.append((x, y))
            if current:
                segments.append(tuple(current))
        if xrun[-1][0] <= yrun[-1][0]:
            i += 1
        if yrun[-1][0] <= xrun[-1][0]:
            j += 1
    return tuple(segments), False, omitted


def sample_parametric(source: str) -> GraphSeries:
    normalized = normalize_parametric(source)
    x_source, y_source, lower, upper = normalized[6:-1].split(",")
    lo, hi = _parameter_range(lower, upper)
    t = Symbol("t", real=True)
    first, second = (parse_function(part, t) for part in (x_source, y_source))
    return _sample_parameter_path(source, first, second, t, lo, hi, "parametric")


def sample_polar(source: str) -> GraphSeries:
    normalized = normalize_polar(source)
    radius_source, lower, upper = normalized[6:-1].split(",")
    lo, hi = _parameter_range(lower, upper)
    t = Symbol("t", real=True)
    radius = parse_function(radius_source, t)
    # Keep the original radial domain even if multiplication cancels a pole.
    guards = (*radius.guards, radius.expression)
    first = ParsedFunction(radius.expression * cos(t), guards, radius.conditions)
    second = ParsedFunction(radius.expression * sin(t), guards, radius.conditions)
    return _sample_parameter_path(source, first, second, t, lo, hi, "polar")


def _sample_parameter_path(source, first, second, t, lo, hi, relation):
    base_steps = POLAR_BASE_STEPS if relation == "polar" else BASE_STEPS
    samples = [
        sample_parsed_function(item, t, lo, hi, source, base_steps=base_steps)
        for item in (first, second)
    ]
    evaluators = [
        tuple(
            lambdify(t, expr, modules="math", docstring_limit=0)
            for expr in (*item.guards, item.expression)
        )
        for item in (first, second)
    ]
    segments, exhausted, omitted = _parametric_segments(
        samples[0].segments, samples[1].segments, *evaluators
    )
    unresolved = exhausted or any(sample.underresolved for sample in samples)
    notes = []
    if not segments:
        notes.append(f"No resolved {relation} path in the chosen parameter interval.")
    if omitted or any("omitted" in sample.note and not sample.underresolved for sample in samples):
        notes.append(f"Non-finite or out-of-range {relation} coordinates were omitted.")
    if unresolved:
        notes.append(f"Underresolved {relation} intervals omitted; narrow the parameter range.")
    return GraphSeries(source, segments, " ".join(notes), unresolved, relation=relation)


def _finite_endpoint(value, at, closed):
    if value.is_real is not True or value.is_finite is not True:
        return None
    try:
        xf, yf = float(at), float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    if -MAX_X <= xf <= MAX_X and -MAX_Y <= yf <= MAX_Y:
        return xf, yf, closed
    return None


def _branch_endpoints(parsed, x, branch, domain, viewport):
    """Only mark explicit finite boundaries with a valid value or a proven approach."""
    if isinstance(branch, FiniteSet):
        candidates = [(point, None) for point in branch]
    else:
        candidates = [(branch.start, "+"), (branch.end, "-")]
    points = []
    for at, direction in candidates:
        if at.is_finite is not True or viewport.contains(at) is not S.true:
            continue
        closed = branch.contains(at) is S.true and real_continuous_on_interval(
            parsed, x, FiniteSet(at)
        )
        if closed:
            point = _finite_endpoint(parsed.expression.subs(x, at), at, True)
        elif direction is not None and any(
            isinstance(component, Interval)
            and (component.start == at if direction == "+" else component.end == at)
            for component in _components(domain)
        ):
            try:
                point = _finite_endpoint(limit(parsed.expression, x, at, dir=direction), at, False)
            except (NotImplementedError, ValueError, TypeError):
                point = None
        else:
            point = None
        if point is not None:
            points.append(point)
    return points


def sample_piecewise(source, lower, upper):
    x = Symbol("x", real=True)
    branches = parse_piecewise(source, x)
    viewport = Interval(Rational(str(lower)), Rational(str(upper)))
    segments, endpoints, notes = [], {}, []
    unresolved = False
    budget = (MAX_GRAPH_POINTS - 2 * MAX_PIECEWISE_BRANCHES) // len(branches)
    for parsed, branch in branches:
        restricted = branch.intersect(viewport)
        try:
            domain = real_continuous_domain(parsed, x, viewport).intersect(restricted)
        except (NotImplementedError, ValueError, TypeError) as error:
            raise InvalidExpression("Could not verify a piecewise branch domain.") from error
        # Point-only intervals need original conditions checked before evaluation.
        if isinstance(restricted, FiniteSet):
            domain = FiniteSet(
                *(at for at in restricted if real_continuous_on_interval(parsed, x, FiniteSet(at)))
            )
        if domain.is_empty is True:
            continue
        sample = sample_parsed_function(
            parsed, x, lower, upper, source, checked_domain=domain, point_budget=budget
        )
        segments.extend(sample.segments)
        unresolved |= sample.underresolved
        if sample.note:
            notes.append(sample.note)
        for xf, yf, closed in _branch_endpoints(parsed, x, branch, domain, viewport):
            endpoints[(xf, yf)] = endpoints.get((xf, yf), False) or closed
    segments.sort(key=lambda segment: segment[0][0])
    if any(a[-1][0] >= b[0][0] for a, b in zip(segments, segments[1:], strict=False)):
        raise CalculationLimit("Piecewise boundaries are too close to resolve at this precision.")
    if not segments and not endpoints:
        notes.append("No defined piecewise points in this x range.")
    markers = tuple((xf, yf, closed) for (xf, yf), closed in sorted(endpoints.items()))
    return GraphSeries(
        source,
        tuple(segments),
        " ".join(dict.fromkeys(notes)),
        unresolved,
        relation="piecewise",
        endpoints=markers,
    )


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
    return sample_parsed_function(parsed, x, lower, upper, expression)


def sample_parsed_function(
    parsed: ParsedFunction,
    x: Symbol,
    lower: float,
    upper: float,
    expression: str,
    *,
    interior_only: bool = False,
    base_steps: int = BASE_STEPS,
    checked_domain=None,
    point_budget: int = MAX_GRAPH_POINTS,
) -> GraphSeries:
    """Sample trusted symbolic expressions while retaining their original domain guards."""
    viewport = Interval(Rational(str(lower)), Rational(str(upper)))
    try:
        if checked_domain is not None:
            domain = checked_domain
        elif interior_only:
            expanded = Interval(viewport.start - 1, viewport.end + 1)
            domain = real_continuous_domain(parsed, x, expanded).interior.intersect(viewport)
        else:
            domain = real_continuous_domain(parsed, x, viewport)
    except (NotImplementedError, ValueError, TypeError) as error:
        raise InvalidExpression(
            "Could not determine continuous intervals in this x range."
        ) from error
    # lambdify receives only symbolic expressions built by the restricted AST parser,
    # never raw user code. Whitelisted functions use the scalar math backend.
    evaluators = tuple(
        lambdify(x, expr, modules="math", docstring_limit=0)
        for expr in (
            *dict.fromkeys(g for g in parsed.guards if g != parsed.expression),
            parsed.expression,
        )
    )
    components = _components(domain)
    intervals = [component for component in components if isinstance(component, Interval)]
    isolated = sum(len(component) for component in components if isinstance(component, FiniteSet))
    total_width = sum(float(item.measure) for item in intervals)
    # Each interval receives endpoints, then a proportional share of the remaining budget.
    available = point_budget - isolated - 2 * len(intervals)
    if available < 0:
        raise CalculationLimit("Too many domain components for the branch sampling budget.")
    phases = _phases(parsed.expression, x)
    sampler = _Sampler(evaluators, phases)
    segments = []
    for component in components:
        if isinstance(component, FiniteSet):
            for value in sorted(component, key=float):
                point = float(value)
                y = sampler.value(point)
                if y is not None:
                    segments.append(((point, y),))
            continue
        lo, hi = float(component.start), float(component.end)
        if lo >= hi:
            sampler.omitted = True
            continue
        if total_width <= 0:
            sampler.unresolved = True
            continue
        share = (hi - lo) / total_width
        budget = 2 + int(available * share)
        steps = max(1, math.ceil(base_steps * (hi - lo) / (upper - lower)))
        # A known affine phase is a firm lower bound on sampling demand.
        cycles = sum(rate for rate, _ in phases if rate is not None) * (hi - lo)
        if not math.isfinite(cycles) or cycles * SAMPLES_PER_PERIOD > budget - 1:
            sampler.unresolved = True
            continue
        steps = max(steps, math.ceil(cycles * SAMPLES_PER_PERIOD))
        steps = min(steps, budget - 1)
        # Stay inside open endpoints, preserving all domain breaks.
        first = 0.5 if component.left_open else 0.0
        last = steps - 0.5 if component.right_open else float(steps)
        if first == last:
            first, last = 0.25, 0.75
        xs = [
            lo + (hi - lo) * (first + (last - first) * i / steps) / steps for i in range(steps + 1)
        ]
        if not component.left_open:
            xs[0] = lo
        if not component.right_open:
            xs[-1] = hi
        xs = sorted(
            {
                point
                for point in xs
                if (lo < point or not component.left_open)
                and (point < hi or not component.right_open)
            }
        )
        segments.extend(sampler.interval(xs, budget))
    segments.sort(key=lambda segment: segment[0][0])
    if sum(map(len, segments)) > point_budget:
        raise CalculationLimit("Graph exceeds its point budget.")
    notes = []
    if not segments:
        notes.append(
            "No finite real samples in this range."
            if not sampler.unresolved
            else "No reliably resolved samples in this range."
        )
    if sampler.omitted:
        notes.append("Non-real, overflowing or very large samples were omitted.")
    if sampler.unresolved:
        notes.append("Underresolved intervals omitted; zoom in or use a narrower x range.")
    return GraphSeries(expression, tuple(segments), " ".join(notes), sampler.unresolved)


def _phases(expression, x):
    """Find trigonometric phases; rates are cycles per x unit or local probes."""
    phases = []
    for atom in sorted(expression.atoms(sin, cos, tan), key=str):
        period = math.pi if atom.func == tan else 2 * math.pi
        derivative = atom.args[0].diff(x)
        if not derivative.has(x):
            try:
                rate = abs(float(derivative)) / period
            except (TypeError, ValueError, OverflowError):
                rate = math.inf
            phases.append((rate, None))
        else:
            evaluate = lambdify(x, derivative / period, modules="math", docstring_limit=0)
            phases.append((None, evaluate))
    return phases


class _Sampler:
    """Per-curve bounded adaptive sampler. Invalid or unresolved edges are never joined."""

    def __init__(self, evaluators, phases):
        self.evaluators = evaluators
        self.phases = phases
        self.cache = {}
        self.omitted = False
        self.unresolved = False

    def value(self, x):
        if x not in self.cache:
            if len(self.cache) >= MAX_EVALUATIONS:
                self.unresolved = True
                return None
            self.cache[x] = _value(self.evaluators, x)
            if self.cache[x] is None:
                self.omitted = True
        return self.cache[x]

    def phase_resolved(self, xs):
        # Non-affine phases are checked with derivative probes, rather than relying on
        # function values alone (which can all coincide on a regular sampling lattice).
        width = xs[-1] - xs[0]
        rate = 0.0
        for constant, evaluate in self.phases:
            if constant is not None:
                rate += constant
            else:
                try:
                    rate += max(abs(float(evaluate(x))) for x in xs)
                except (ArithmeticError, ValueError, TypeError):
                    return False
        return math.isfinite(rate) and width * rate <= 1.000000001 / SAMPLES_PER_PERIOD

    def edges(self, lo, hi, leaves, scale):
        """Spend a bounded per-cell budget where curvature actually needs it."""
        remaining = 2 * leaves - 1

        def visit(left, right, depth):
            nonlocal remaining
            if left >= right:
                return
            if remaining <= 0:
                self.unresolved = True
                return
            remaining -= 1
            xs = (left, *(left + (right - left) * f for f in PROBE_FRACTIONS), right)
            ys = tuple(self.value(x) for x in xs)
            if all(y is None for y in ys):
                return
            if all(y is not None for y in ys):
                local_range = max(ys) - min(ys)
                roundoff = 32 * math.ulp(max(abs(y) for y in ys))
                tolerance = max(1e-12, 0.01 * max(scale, local_range), roundoff)
                error = max(
                    abs(y - (ys[0] + (ys[-1] - ys[0]) * f))
                    for y, f in zip(ys[1:-1], PROBE_FRACTIONS, strict=True)
                )
                if error <= tolerance and self.phase_resolved(xs):
                    yield ((left, ys[0]), (right, ys[-1]))
                    return
            midpoint = xs[2]
            if depth >= MAX_REFINEMENT_DEPTH or not left < midpoint < right:
                self.unresolved = True
                return
            yield from visit(left, midpoint, depth + 1)
            yield from visit(midpoint, right, depth + 1)

        yield from visit(lo, hi, 0)

    def interval(self, xs, budget):
        if len(xs) < 2:
            self.unresolved = True
            return []
        values = sorted(y for x in xs if (y := self.value(x)) is not None)
        # Robust range avoids letting a handful of near-pole samples hide curvature.
        scale = (
            values[int(0.98 * (len(values) - 1))] - values[int(0.02 * (len(values) - 1))]
            if values
            else 0.0
        )
        steps = len(xs) - 1
        base, extra = divmod(budget - 1, steps)
        segments = []
        current = []
        count = 0
        for i, (lo, hi) in enumerate(zip(xs, xs[1:], strict=False)):
            for left, right in self.edges(lo, hi, base + (i < extra), scale):
                joins = bool(current and current[-1] == left)
                needed = 1 if joins else 2
                if count + needed > budget:
                    self.unresolved = True
                    if current:
                        segments.append(tuple(current))
                    return segments
                if not joins:
                    if current:
                        segments.append(tuple(current))
                    current = [left]
                current.append(right)
                count += needed
        if current:
            segments.append(tuple(current))
        if not segments:
            # Preserve a genuine isolated valid sample (e.g. a removable cancellation
            # that is real at only one point). Never invent a connecting edge.
            valid = [
                (x, y) for x, y in self.cache.items() if xs[0] <= x <= xs[-1] and y is not None
            ]
            if len(valid) == 1:
                segments.append((valid[0],))
        return segments


def _value(evaluators, point: float) -> float | None:
    try:
        for evaluate in evaluators:
            value = complex(evaluate(point))
            if not math.isfinite(value.real) or value.imag != 0:
                return None
        return value.real if abs(value.real) <= MAX_Y else None
    except (ArithmeticError, TypeError, ValueError):
        return None
