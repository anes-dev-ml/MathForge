"""Bounded parametric surfaces and spatial paths using the restricted surface AST."""

import numpy as np

from mathforge.engine.graphing import MAX_Y, validate_viewport
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, parse_expression
from mathforge.engine.surfaces import (
    CURVE_SIZES,
    DEFAULT_SURFACE_PARAMETERS,
    PARAMETRIC_SIZES,
    ParametricMesh,
    _evaluate,
    _range,
    normalize_parametric_parts,
    validate_surface_parameters,
)


def _domain(parts):
    values = []
    for source in parts:
        tree, canonical = parse_expression(source, symbolic=True)
        with np.errstate(all="ignore"):
            result = _evaluate(tree, canonical, None, None, {})
        if not bool(result.valid) or result.lo != result.hi:
            raise InvalidExpression("Parameter ranges require finite real constants.")
        values.append(float(result.lo))
    for i in range(0, len(values), 2):
        validate_viewport(*values[i : i + 2])
    return values


def _coordinates(trees, bindings, shape):
    ranges = [_evaluate(tree, source, None, None, bindings) for tree, source in trees]
    valid = np.logical_and.reduce([np.broadcast_to(r.valid, shape) for r in ranges])
    valid &= np.logical_and.reduce(
        [np.broadcast_to((r.lo >= -MAX_Y) & (r.hi <= MAX_Y), shape) for r in ranges]
    )
    points = np.stack([np.broadcast_to(r.lo, shape) for r in ranges], axis=-1)
    return points, valid


def _within_xy(points, bounds):
    x0, x1, y0, y1 = bounds
    return (
        (points[..., 0] >= x0)
        & (points[..., 0] <= x1)
        & (points[..., 1] >= y0)
        & (points[..., 1] <= y1)
    )


def sample_parametric_geometry(expression, bounds, *, size, parameters=DEFAULT_SURFACE_PARAMETERS):
    """Use interval guards for each parameter cell; omit unresolved or clipped pieces."""
    if type(size) is not int or size not in PARAMETRIC_SIZES:
        raise CalculationLimit("Choose a supported 3D sampling quality.")
    validate_viewport(*bounds[:2])
    validate_viewport(*bounds[2:])
    kind, parts = normalize_parametric_parts(expression)
    domain = _domain(parts[3:])
    trees = [parse_expression(source, symbolic=True) for source in parts[:3]]
    bindings = dict(
        zip("abc", (v / 10 for v in validate_surface_parameters(parameters)), strict=True)
    )
    with np.errstate(all="ignore"):
        if kind == "curve":
            n = CURVE_SIZES[size]
            t = np.linspace(*domain, n)
            points, valid = _coordinates(trees, {**bindings, "t": _range(t, t)}, (n,))
            _, interval = _coordinates(trees, {**bindings, "t": _range(t[:-1], t[1:])}, (n - 1,))
            valid &= _within_xy(points, bounds)
            keep = interval & valid[:-1] & valid[1:]
            # Do not render collapsed segments.
            keep &= np.any(points[1:] != points[:-1], axis=1)
            i = np.flatnonzero(keep)
            elements = np.column_stack((i, i + 1))
        else:
            n = PARAMETRIC_SIZES[size]
            u, v = np.meshgrid(np.linspace(*domain[:2], n), np.linspace(*domain[2:], n))
            points, valid = _coordinates(
                trees, {**bindings, "u": _range(u, u), "v": _range(v, v)}, (n, n)
            )
            _, intervals = _coordinates(
                trees,
                {
                    **bindings,
                    "u": _range(u[:-1, :-1], u[:-1, 1:]),
                    "v": _range(v[:-1, :-1], v[1:, :-1]),
                },
                (n - 1, n - 1),
            )
            valid &= _within_xy(points, bounds)
            cells = intervals & valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
            j, i = np.nonzero(cells)
            a = j * n + i
            b, c, d = a + 1, a + n + 1, a + n
            elements = np.stack((a, b, c, a, c, d), axis=1).reshape(-1, 3)
            points = points.reshape(-1, 3)
            triangles = points[elements]
            # At singular poles one triangle can collapse. Keep only nonzero-area triangles.
            normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
            elements = elements[np.any(normal != 0, axis=1)]
    if not len(elements):
        raise InvalidExpression(
            "No resolved parametric geometry in these parameter and X/Y bounds."
        )
    used, remap = np.unique(elements.ravel(), return_inverse=True)
    return ParametricMesh(
        expression,
        tuple(bounds),
        kind,
        n,
        tuple(map(tuple, points[used].tolist())),
        tuple(map(tuple, remap.reshape(elements.shape).tolist())),
    )
