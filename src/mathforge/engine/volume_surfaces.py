"""Bounded implicit level sets using conforming marching tetrahedra.

All six tetrahedra share a cube's main diagonal. The same triangulation is
used on adjacent cube faces, so their edge crossings agree.
"""

import numpy as np

from mathforge.engine.graph_relations import split_relation
from mathforge.engine.graphing import validate_viewport
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, parse_expression
from mathforge.engine.surfaces import (
    DEFAULT_SURFACE_PARAMETERS,
    MAX_VOLUME_FACES,
    MAX_VOLUME_VERTICES,
    VOLUME_SIZES,
    VolumeMesh,
    _evaluate,
    _range,
    normalize_volume_side,
    validate_surface_parameters,
)

_CORNERS = np.array(
    [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
)
_TETRAHEDRA = ((0, 1, 2, 6), (0, 2, 3, 6), (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6), (0, 5, 1, 6))


def _level_range(trees, coordinates, parameters):
    lhs, rhs = (
        _evaluate(tree, source, coordinates[0], coordinates[1], parameters, coordinates[2])
        for tree, source in trees
    )
    return _range(lhs.lo - rhs.hi, lhs.hi - rhs.lo, lhs.valid & rhs.valid)


def _triangle_edges(values, ids):
    """Return crossing-edge IDs in consistently oriented triangles."""
    digits = (values >= 0) @ np.array([1, 2, 4, 8])
    for mask in range(1, 15):
        selected = digits == mask
        if not selected.any():
            continue
        positive = [i for i in range(4) if mask & (1 << i)]
        negative = [i for i in range(4) if not mask & (1 << i)]
        if len(positive) == 1 or len(negative) == 1:
            single, rest = (positive, negative) if len(positive) == 1 else (negative, positive)
            edges = [(single[0], p) for p in rest]
        else:
            a, b = positive
            c, d = negative
            # Four crossings form a quadrilateral, split along one diagonal.
            edges = [(a, c), (a, d), (b, d), (a, c), (b, d), (b, c)]
        yield (
            ids[selected][:, edges].reshape(-1, 3, 2),
            ids[selected][:, positive[0]],
            (ids[selected][:, negative[0]]),
        )


def sample_volume_surface(
    expression, bounds, z_bounds, *, size, parameters=DEFAULT_SURFACE_PARAMETERS
):
    if type(size) is not int or size not in VOLUME_SIZES:
        raise CalculationLimit("Choose a supported 3D sampling quality.")
    for pair in (bounds[:2], bounds[2:], z_bounds):
        validate_viewport(*pair)
    if len(expression) > 512:
        raise CalculationLimit("Expression exceeds 512 characters.")
    relation = split_relation(expression)
    if relation is None:
        raise InvalidExpression("Implicit 3D surfaces require an equation.")
    lhs, op, rhs = relation
    if op != "=":
        raise InvalidExpression("Implicit 3D surfaces require an equation.")
    trees = tuple(
        parse_expression(normalize_volume_side(side), symbolic=True) for side in (lhs, rhs)
    )
    parameters = dict(
        zip("abc", (v / 10 for v in validate_surface_parameters(parameters)), strict=True)
    )
    n = VOLUME_SIZES[size]
    axes = tuple(np.linspace(lo, hi, n) for lo, hi in (bounds[:2], bounds[2:], z_bounds))
    grid = np.meshgrid(*axes, indexing="ij", sparse=True)
    with np.errstate(all="ignore"):
        sampled = _level_range(trees, tuple(_range(v, v) for v in grid), parameters)
        values = np.broadcast_to(sampled.lo, (n, n, n))
        valid = np.broadcast_to(sampled.valid, values.shape)
        corners = tuple(
            (slice(i, i + n - 1), slice(j, j + n - 1), slice(k, k + n - 1)) for i, j, k in _CORNERS
        )
        # Require a sign change and all eight finite corners.
        masks = [values[c] >= 0 for c in corners]
        candidate = np.logical_or.reduce(masks) & ~np.logical_and.reduce(masks)
        candidate &= np.logical_and.reduce([valid[c] for c in corners])
        cube = np.argwhere(candidate)
        if len(cube):
            intervals = tuple(
                _range(axis[cube[:, i]], axis[cube[:, i] + 1]) for i, axis in enumerate(axes)
            )
            cube = cube[_level_range(trees, intervals, parameters).valid]
    if not len(cube):
        raise InvalidExpression("No resolved crossing surface in these sampling bounds.")
    ids = np.ravel_multi_index((cube[:, None, :] + _CORNERS).transpose(2, 0, 1), values.shape)
    flat = values.ravel()
    edge_batches, direction_batches = [], []
    face_count = 0
    for tetra in _TETRAHEDRA:
        t = ids[:, tetra]
        for edges, pos, neg in _triangle_edges(flat[t], t):
            # For two triangles per tetra repeat positive/negative direction.
            count = len(edges) // len(pos)
            face_count += len(edges)
            if face_count > MAX_VOLUME_FACES * 2:
                raise CalculationLimit("Reduce implicit surface quality or sampling bounds.")
            edge_batches.append(edges)
            direction_batches.append(np.repeat(np.stack((pos, neg), axis=1), count, axis=0))
    edges = np.concatenate(edge_batches)
    directions = np.concatenate(direction_batches)
    if len(edges) > MAX_VOLUME_FACES * 2:
        raise CalculationLimit(
            "Implicit surface is too complex; reduce quality or sampling bounds."
        )
    # Canonicalize crossing edges, including exact-zero endpoints, before interpolation.
    edges = np.sort(edges, axis=2)
    endpoints = flat[edges]
    first_zero = endpoints[:, :, 0] == 0
    second_zero = endpoints[:, :, 1] == 0
    edges[:, :, 1][first_zero] = edges[:, :, 0][first_zero]
    edges[:, :, 0][second_zero] = edges[:, :, 1][second_zero]
    unique, inverse = np.unique(edges.reshape(-1, 2), axis=0, return_inverse=True)

    def world(index):
        return np.stack(
            [axis[i] for axis, i in zip(axes, np.unravel_index(index, values.shape), strict=True)],
            axis=-1,
        )

    a, b = unique.T
    va, vb = flat[a], flat[b]
    # Scale before dividing to avoid overflow on very large finite function values.
    scale = np.maximum(np.abs(va), np.abs(vb))
    scale[scale == 0] = 1
    va, vb = va / scale, vb / scale
    ratio = np.divide(va, va - vb, out=np.zeros_like(va), where=va != vb)
    vertices = world(a) + (world(b) - world(a)) * ratio[:, None]
    faces = inverse.reshape(-1, 3)
    triangles = vertices[faces]
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    keep = np.any(normals != 0, axis=1)
    flip = np.sum(normals * (world(directions[:, 0]) - world(directions[:, 1])), axis=1) < 0
    faces[flip] = faces[flip][:, [0, 2, 1]]
    faces = faces[keep]
    # Deduplicate exact-zero coincident faces; retain their original winding.
    _, first = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    faces = faces[np.sort(first)]
    if not len(faces):
        raise InvalidExpression("No resolved crossing surface; isolated contacts may be missed.")
    used, remap = np.unique(faces.ravel(), return_inverse=True)
    vertices = vertices[used]
    faces = remap.reshape(-1, 3)
    if len(vertices) > MAX_VOLUME_VERTICES or len(faces) > MAX_VOLUME_FACES:
        raise CalculationLimit(
            "Implicit surface is too complex; reduce quality or sampling bounds."
        )
    return VolumeMesh(
        expression,
        tuple(bounds),
        tuple(z_bounds),
        n,
        tuple(map(tuple, vertices.tolist())),
        tuple(map(tuple, faces.tolist())),
    )
