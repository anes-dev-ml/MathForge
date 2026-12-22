"""Bounded explicit real surfaces; omit cells with unresolved domain restrictions."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

from mathforge.engine.graph_relations import normalize_graph_side, split_relation
from mathforge.engine.graphing import MAX_Y, validate_viewport
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import (
    CalculationLimit,
    InvalidExpression,
    parse_expression,
    read_literal,
)

SURFACE_SIZE = 65
SURFACE_SIZES = (65, 129, 257)
MAX_SURFACES = 4
SURFACE_COLORS = (None, "#D7B46A", "#66C7DF", "#E88B95", "#8BD5A6")
SURFACE_OPACITIES = (1.0, 0.75, 0.5, 0.25)
DEFAULT_SURFACE_PARAMETERS = (10, 10, 0)  # integer tenths
DEFAULT_VOLUME_Z = (-5.0, 5.0)
VOLUME_SIZES = {65: 33, 129: 49, 257: 65}
MAX_VOLUME_VERTICES = 28000
MAX_VOLUME_FACES = 50000
PARAMETRIC_SIZES = {65: 65, 129: 97, 257: 129}
CURVE_SIZES = {65: 257, 129: 513, 257: 1025}


def validate_surface_parameters(values):
    if (
        not isinstance(values, tuple | list)
        or len(values) != 3
        or any(type(v) is not int or not -10000 <= v <= 10000 for v in values)
    ):
        raise InvalidExpression("Surface parameters must be within ±1000, in tenths.")
    return tuple(values)


def parametric_kind(expression):
    """Recognize 3D parametric expressions before ordinary equality parsing."""
    match = re.match(r"^(param|curve)\s*\(", expression.strip())
    return match[1] if match else None


def normalize_parametric_parts(expression):
    kind = parametric_kind(expression)
    source = expression.strip()
    if len(source) > 512:
        raise CalculationLimit("Expression exceeds 512 characters.")
    expected = 7 if kind == "param" else 5
    parts = source[source.find("(") + 1 : -1].split(",")
    if kind is None or not source.endswith(")") or len(parts) != expected:
        raise InvalidExpression(
            "Use param(x(u,v),y(u,v),z(u,v),u_min,u_max,v_min,v_max) "
            "or curve(x(t),y(t),z(t),t_min,t_max)."
        )
    variables = frozenset("uvabc" if kind == "param" else "tabc")
    return kind, tuple(
        inspect_math_input(part, variables=variables if i < 3 else frozenset()).normalized
        for i, part in enumerate(parts)
    )


def is_implicit_surface(expression):
    """An equation other than z = f(x,y) is a volumetric level set."""
    if parametric_kind(expression):
        return False
    relation = split_relation(expression)
    if relation is None:
        return False
    lhs, op, rhs = relation
    if op != "=":
        raise InvalidExpression("3D graphing supports equations, not inequalities.")
    return not (
        lhs == "z"
        and not re.search(r"(?<![A-Za-z])[xyz]*z[xyz]*(?![A-Za-z])", rhs)
        or rhs == "z"
        and not re.search(r"(?<![A-Za-z])[xyz]*z[xyz]*(?![A-Za-z])", lhs)
    )


def normalize_surface(expression):
    if parametric_kind(expression):
        raise InvalidExpression("This operation requires an explicit surface z = f(x,y).")
    relation = split_relation(expression)
    if relation is None:
        return normalize_graph_side(expression, parameters=True)
    if is_implicit_surface(expression):
        raise InvalidExpression("This operation requires an explicit surface z = f(x,y).")
    lhs, _, rhs = relation
    return normalize_graph_side(rhs if lhs == "z" else lhs, parameters=True)


def normalize_volume_side(source):
    source = re.sub(r"(?<![A-Za-z])[xyz]{2,}(?![A-Za-z])", lambda m: "*".join(m[0]), source)
    return inspect_math_input(source, variables=frozenset("xyzabc")).normalized


def surface_parameter_names(expression):
    try:
        if parametric_kind(expression):
            _, parts = normalize_parametric_parts(expression)
            source = " ".join(parts[:3])
        elif is_implicit_surface(expression):
            lhs, _, rhs = split_relation(expression)
            source = normalize_volume_side(lhs) + " - " + normalize_volume_side(rhs)
        else:
            source = normalize_surface(expression)
        return frozenset(re.findall(r"\b[abc]\b", source))
    except (InvalidExpression, CalculationLimit):
        return frozenset()


@dataclass(frozen=True, slots=True)
class SurfaceSpec:
    expression: str
    color: str | None = None
    wireframe: bool = False
    visible: bool = True
    opacity: float = 1.0
    parameters: tuple[int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class SurfaceScene:
    rows: tuple[SurfaceSpec, ...]
    bounds: tuple[float, float, float, float]
    size: int = SURFACE_SIZE
    z_limits: tuple[float, float] | None = None
    shared_parameters: tuple[int, int, int] = DEFAULT_SURFACE_PARAMETERS
    volume_z: tuple[float, float] = DEFAULT_VOLUME_Z


@dataclass(frozen=True, slots=True)
class SurfaceMesh:
    expression: str
    bounds: tuple[float, float, float, float]
    values: tuple[tuple[float | None, ...], ...]
    cells: tuple[tuple[bool, ...], ...]


@dataclass(frozen=True, slots=True)
class VolumeMesh:
    expression: str
    bounds: tuple[float, float, float, float]
    z_bounds: tuple[float, float]
    resolution: int
    vertices: tuple[tuple[float, float, float], ...]
    faces: tuple[tuple[int, int, int], ...]


@dataclass(frozen=True, slots=True)
class ParametricMesh:
    expression: str
    bounds: tuple[float, float, float, float]
    kind: str
    resolution: int
    vertices: tuple[tuple[float, float, float], ...]
    elements: tuple[tuple[int, ...], ...]


Geometry3D = SurfaceMesh | VolumeMesh | ParametricMesh


@dataclass(frozen=True, slots=True)
class _Range:
    lo: np.ndarray
    hi: np.ndarray
    valid: np.ndarray


def _range(lo, hi, valid=True):
    import numpy as np

    lo, hi = np.broadcast_arrays(lo, hi)
    return _Range(lo, hi, np.broadcast_to(valid, lo.shape) & np.isfinite(lo) & np.isfinite(hi))


def _contains(lo, hi, offset, period):
    import numpy as np

    # Include near-boundary poles rather than draw through a floating-point approximation.
    tolerance = 1e-12 * np.maximum(1, np.maximum(abs(lo), abs(hi)))
    return np.ceil((lo - offset - tolerance) / period) <= np.floor(
        (hi - offset + tolerance) / period
    )


def _power(base, exponent, valid):
    import numpy as np

    lo, hi = base.lo, base.hi
    if not np.isfinite(exponent) or abs(exponent) > 128:
        raise CalculationLimit("Surface powers must have constant exponents within ±128.")
    integer = float(exponent).is_integer()
    crosses_zero = (lo <= 0) & (hi >= 0)
    if integer:
        if exponent <= 0:
            valid = valid & ~crosses_zero
        a, b = np.power(lo, exponent), np.power(hi, exponent)
        minimum, maximum = np.minimum(a, b), np.maximum(a, b)
        if exponent > 0 and int(exponent) % 2 == 0:
            minimum = np.where(crosses_zero, 0, minimum)
    else:
        valid = valid & (lo > 0 if exponent < 0 else lo >= 0)
        a, b = np.power(lo, exponent), np.power(hi, exponent)
        minimum, maximum = np.minimum(a, b), np.maximum(a, b)
    return _range(minimum, maximum, valid)


def _function(name, arg):
    import numpy as np

    lo, hi, valid = arg.lo, arg.hi, arg.valid
    if name == "abs":
        return _range(
            np.where((lo <= 0) & (hi >= 0), 0, np.minimum(abs(lo), abs(hi))),
            np.maximum(abs(lo), abs(hi)),
            valid,
        )
    if name in ("sin", "cos"):
        fn = np.sin if name == "sin" else np.cos
        peak = np.pi / 2 if name == "sin" else 0
        a, b = fn(lo), fn(hi)
        return _range(
            np.where(_contains(lo, hi, peak + np.pi, 2 * np.pi), -1, np.minimum(a, b)),
            np.where(_contains(lo, hi, peak, 2 * np.pi), 1, np.maximum(a, b)),
            valid,
        )
    if name == "tan":
        return _range(np.tan(lo), np.tan(hi), valid & ~_contains(lo, hi, np.pi / 2, np.pi))
    if name == "cosh":
        absolute = _function("abs", arg)
        return _range(np.cosh(absolute.lo), np.cosh(absolute.hi), valid)
    if name in ("log", "ln"):
        valid = valid & (lo > 0)
        fn = np.log
    elif name == "sqrt":
        valid = valid & (lo >= 0)
        fn = np.sqrt
    elif name in ("asin", "acos"):
        valid = valid & (lo >= -1) & (hi <= 1)
        fn = np.arcsin if name == "asin" else np.arccos
    else:
        fn = {
            "atan": np.arctan,
            "exp": np.exp,
            "sinh": np.sinh,
            "tanh": np.tanh,
        }[name]
    return _range(fn(hi), fn(lo), valid) if name == "acos" else _range(fn(lo), fn(hi), valid)


def _evaluate(node, source, x, y, parameters, z=None):
    """Evaluate the already validated AST without simplification or executable user code."""
    import numpy as np

    if isinstance(node, ast.Constant):
        value = float(read_literal(node, source))
        return _range(value, value)
    if isinstance(node, ast.Name):
        if node.id in ("x", "y"):
            return x if node.id == "x" else y
        if node.id == "z" and z is not None:
            return z
        if node.id in parameters:
            value = parameters[node.id]
            if isinstance(value, _Range):
                return value
        elif node.id in ("pi", "e"):
            value = np.pi if node.id == "pi" else np.e
        else:
            raise InvalidExpression("Unsupported surface variable.")
        return _range(value, value)
    if isinstance(node, ast.Call):
        return _function(node.func.id, _evaluate(node.args[0], source, x, y, parameters, z))
    if isinstance(node, ast.UnaryOp):
        value = _evaluate(node.operand, source, x, y, parameters, z)
        return value if isinstance(node.op, ast.UAdd) else _range(-value.hi, -value.lo, value.valid)
    left = _evaluate(node.left, source, x, y, parameters, z)
    right = _evaluate(node.right, source, x, y, parameters, z)
    a, b, c, d = left.lo, left.hi, right.lo, right.hi
    valid = left.valid & right.valid
    if isinstance(node.op, ast.Add):
        return _range(a + c, b + d, valid)
    if isinstance(node.op, ast.Sub):
        return _range(a - d, b - c, valid)
    if isinstance(node.op, ast.Pow):
        if np.ndim(c) or not bool(right.valid):
            raise InvalidExpression("3D surface exponents must be finite constants.")
        return _power(left, float(c), valid)
    if isinstance(node.op, ast.Div):
        valid = valid & ~((c <= 0) & (d >= 0))
        c, d = 1 / d, 1 / c
    products = np.broadcast_arrays(a * c, a * d, b * c, b * d)
    return _range(np.minimum.reduce(products), np.maximum.reduce(products), valid)


def sample_surface(
    expression,
    x_min,
    x_max,
    y_min,
    y_max,
    *,
    size=SURFACE_SIZE,
    parameters=DEFAULT_SURFACE_PARAMETERS,
):
    import numpy as np

    if type(size) is not int or size not in SURFACE_SIZES:
        raise CalculationLimit("Choose a supported surface sampling quality.")
    validate_viewport(x_min, x_max)
    validate_viewport(y_min, y_max)
    parameters = dict(
        zip("abc", (v / 10 for v in validate_surface_parameters(parameters)), strict=True)
    )
    normalized = normalize_surface(expression)
    tree, canonical = parse_expression(normalized, symbolic=True)
    xs = np.linspace(x_min, x_max, size)
    ys = np.linspace(y_min, y_max, size)
    x, y = np.meshgrid(xs, ys)
    with np.errstate(all="ignore"):
        points = _evaluate(tree, canonical, _range(x, x), _range(y, y), parameters)
        shape = x.shape
        z = np.broadcast_to(points.lo, shape)
        valid = np.broadcast_to(points.valid, shape) & (abs(z) <= MAX_Y)
        ranges = _evaluate(
            tree,
            canonical,
            _range(x[:-1, :-1], x[:-1, 1:]),
            _range(y[:-1, :-1], y[1:, :-1]),
            parameters,
        )
        cells = (
            ranges.valid
            & (ranges.lo >= -MAX_Y)
            & (ranges.hi <= MAX_Y)
            & valid[:-1, :-1]
            & valid[1:, :-1]
            & valid[:-1, 1:]
            & valid[1:, 1:]
        )
    if not np.any(cells):
        raise InvalidExpression("No resolved real surface cells in these bounds.")
    return SurfaceMesh(
        expression,
        (x_min, x_max, y_min, y_max),
        tuple(
            tuple(float(v) if ok else None for v, ok in zip(row, mask, strict=True))
            for row, mask in zip(z, valid, strict=True)
        ),
        tuple(tuple(bool(v) for v in row) for row in cells),
    )
