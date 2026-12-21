"""Restricted bivariate polynomial relations and bounded contour geometry."""

import ast
import re
from dataclasses import dataclass
from functools import lru_cache

from sympy import Poly, Symbol

from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import (
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    parse_expression,
    read_literal,
)

GRID_SIZE = 161
MAX_RELATION_POINTS = 4096
MAX_DEGREE = 6
RELATIONS = ("=", "<", "<=", ">", ">=")
_SEPARATOR = re.compile(r"<=|>=|=|<|>")
Point = tuple[float, float]
Segment = tuple[Point, ...]
Polygon = tuple[Segment, ...]  # exterior followed by holes


def split_relation(source):
    """Split just one comparison, without evaluating arbitrary comparison syntax."""
    source = source.replace("≤", "<=").replace("≥", ">=")
    pieces = _SEPARATOR.split(source)
    if len(pieces) == 1:
        return None
    if len(pieces) != 2 or not all(piece.strip() for piece in pieces):
        raise InvalidExpression("Use one equation or inequality with two nonempty sides.")
    return pieces[0].strip(), _SEPARATOR.search(source)[0], pieces[1].strip()


def is_relation(source):
    return any(op in source for op in ("=", "<", ">", "≤", "≥"))


def normalize_graph_side(source, *, parameters=False, polynomial=False):
    # Recognize common coordinate products such as 2xy without allowing arbitrary names.
    source = re.sub(r"(?<![A-Za-z])[xy]{2,}(?![A-Za-z])", lambda match: "*".join(match[0]), source)
    options = {"functions": frozenset(), "constants": frozenset()} if polynomial else {}
    return inspect_math_input(
        source, variables=frozenset("xyabc" if parameters else "xy"), **options
    ).normalized


@lru_cache(maxsize=128)
def explicit_expression(source):
    """Recognize explicit functions and polynomial equations with constant y coefficient."""
    relation = split_relation(source)
    if relation is None:
        return source
    lhs, op, rhs = relation
    if op == "=" and lhs == "y" and not re.search(r"(?<![A-Za-z])[xy]*y[xy]*(?![A-Za-z])", rhs):
        return rhs
    if op == "=" and rhs == "y" and not re.search(r"(?<![A-Za-z])[xy]*y[xy]*(?![A-Za-z])", lhs):
        return lhs
    if op == "=":
        # The bounded polynomial parser rejects domain-bearing denominators and
        # unsafe expressions. Only a constant nonzero y coefficient is invertible
        # everywhere; xy=1 and multivalued curves must remain implicit.
        try:
            poly = _polynomial(lhs) - _polynomial(rhs)
        except (InvalidExpression, CalculationLimit, UndefinedExpression):
            return None
        coefficient = poly.coeff_monomial((0, 1))
        if coefficient and all(j == 0 or (i, j) == (0, 1) for i, j in poly.monoms()):
            _, y = poly.gens
            generated = str(-poly.as_expr().subs(y, 0) / coefficient)
            try:
                # Expansion can exceed the explicit input grammar's budgets.
                # Fall back to contouring rather than turning a valid relation into an error.
                return normalize_graph_side(generated)
            except (InvalidExpression, CalculationLimit):
                return None
    return None


def _polynomial(source):
    normalized = normalize_graph_side(source, polynomial=True)
    tree, canonical = parse_expression(normalized, symbolic=True)
    x, y = Symbol("x"), Symbol("y")

    def checked(poly):
        if poly.total_degree() > MAX_DEGREE:
            raise CalculationLimit("Implicit polynomial degree must be at most six.")
        if any(max(int(c.p).bit_length(), int(c.q).bit_length()) > 512 for c in poly.coeffs()):
            raise CalculationLimit("Implicit polynomial coefficient exceeds its size limit.")
        return poly

    def visit(node):
        if isinstance(node, ast.Constant):
            return checked(Poly(read_literal(node, canonical), x, y, domain="QQ"))
        if isinstance(node, ast.Name) and node.id in ("x", "y"):
            return Poly(x if node.id == "x" else y, x, y, domain="QQ")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
            value = visit(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp):
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add):
                return checked(left + right)
            if isinstance(node.op, ast.Sub):
                return checked(left - right)
            if isinstance(node.op, ast.Mult):
                return checked(left * right)
            if isinstance(node.op, ast.Div):
                if right.is_zero:
                    raise UndefinedExpression("Division by zero is undefined.")
                if right.total_degree() == 0:
                    # Reject variable-containing denominators even if they cancel.
                    if any(isinstance(part, ast.Name) for part in ast.walk(node.right)):
                        raise InvalidExpression("Implicit denominators must be numeric constants.")
                    return checked(left.mul_ground(1 / right.LC()))
                raise InvalidExpression("Implicit denominators must be numeric constants.")
            if isinstance(node.op, ast.Pow):
                if right.total_degree() == 0:
                    exponent = right.LC()
                    if (
                        exponent.is_Integer
                        and 0 <= exponent <= MAX_DEGREE
                        and not any(isinstance(part, ast.Name) for part in ast.walk(node.right))
                    ):
                        if left.is_zero and exponent == 0:
                            raise UndefinedExpression("Zero to the zero power is undefined.")
                        if left.total_degree() * exponent <= MAX_DEGREE:
                            return checked(left ** int(exponent))
                raise InvalidExpression("Implicit powers must be nonnegative integers up to six.")
        raise InvalidExpression("Implicit relations currently support only polynomials in x and y.")

    return visit(tree)


def equality_polynomial(source):
    """Return the bounded polynomial P for P(x,y)=0, or None for inequalities."""
    lhs, op, rhs = split_relation(source)
    return _polynomial(lhs) - _polynomial(rhs) if op == "=" else None


@dataclass(frozen=True, slots=True)
class RelationGeometry:
    relation: str
    segments: tuple[Segment, ...]
    regions: tuple[Polygon, ...]
    note: str


def sample_relation(source, x_lower, x_upper, y_lower, y_upper):
    import numpy as np
    from contourpy import contour_generator

    lhs, op, rhs = split_relation(source)
    poly = _polynomial(lhs) - _polynomial(rhs)
    xs = np.linspace(x_lower, x_upper, GRID_SIZE)
    ys = np.linspace(y_lower, y_upper, GRID_SIZE)
    values = np.zeros((GRID_SIZE, GRID_SIZE))
    # Direct bounded polynomial evaluation; no user-supplied code is executed.
    for (i, j), coefficient in poly.terms():
        values += float(coefficient) * xs[None, :] ** i * ys[:, None] ** j
    if not np.isfinite(values).all():
        raise CalculationLimit("Implicit values exceed the numerical range.")
    if poly.total_degree() == 0:
        value = float(poly.LC())
        satisfies = {
            "=": value == 0,
            "<": value < 0,
            "<=": value <= 0,
            ">": value > 0,
            ">=": value >= 0,
        }[op]
        ring = (
            (x_lower, y_lower),
            (x_upper, y_lower),
            (x_upper, y_upper),
            (x_lower, y_upper),
            (x_lower, y_lower),
        )
        return RelationGeometry(
            op,
            (),
            ((ring,),) if satisfies and op != "=" else (),
            "Every point satisfies this relation."
            if satisfies
            else "No point satisfies this relation.",
        )
    if np.max(np.abs(values)) == 0:
        raise CalculationLimit("Implicit values are below the numerical resolution.")
    values /= np.max(np.abs(values))
    # A positive field represents the satisfying side; filled contours include holes.
    generator = contour_generator(
        x=xs, y=ys, z=values, name="serial", line_type="Separate", fill_type="OuterOffset"
    )
    segments = tuple(
        tuple((float(x), float(y)) for x, y in line)
        for line in generator.lines(0.0)
        if len(line) >= 2
    )
    regions = ()
    if op != "=":
        # contourpy uses (lower, upper]; zero-area equality boundaries are separately styled.
        low, high = (-2.0, 0.0) if op.startswith("<") else (0.0, 2.0)
        arrays, offsets = generator.filled(low, high)
        regions = tuple(
            tuple(
                tuple((float(x), float(y)) for x, y in points[start:end])
                for start, end in zip(rings[:-1], rings[1:], strict=True)
            )
            for points, rings in zip(arrays, offsets, strict=True)
        )
    count = sum(map(len, segments)) + sum(len(ring) for polygon in regions for ring in polygon)
    if count > MAX_RELATION_POINTS:
        raise CalculationLimit("Relation geometry exceeds its point budget. Zoom in.")
    note = ""
    if not segments and not regions:
        note = "No contour or shaded region resolved in this viewport."
    return RelationGeometry(op, segments, regions, note)
