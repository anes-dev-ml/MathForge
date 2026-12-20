"""Bounded exact polynomial algebra using SymPy's polynomial algorithms."""

import ast
from enum import StrEnum

from sympy import QQ, Expr, Poly, Symbol, factor, factor_terms

from mathforge.engine.parsing import (
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    check_depth,
    parse_expression,
    read_literal,
)

ALLOWED_SYMBOLS = frozenset("abctxyz")
MAX_VARIABLES = 3
MAX_DEGREE = 12
MAX_TERMS = 64
MAX_COEFFICIENT_BITS = 512


class AlgebraOperation(StrEnum):
    SIMPLIFY = "simplify"
    EXPAND = "expand"
    FACTOR = "factor"


def evaluate_algebra(expression: str, operation: AlgebraOperation) -> Expr:
    """Interpret a polynomial over QQ, then apply the chosen SymPy operation.

    Variable denominators and negative variable powers are rejected to avoid
    silently removing domain restrictions. No raw user text enters SymPy.
    """
    poly = parse_polynomial(expression)
    result = poly.as_expr()
    match operation:
        case AlgebraOperation.SIMPLIFY:
            return factor_terms(result)
        case AlgebraOperation.EXPAND:
            return result
        case AlgebraOperation.FACTOR:
            return factor(result)
    raise InvalidExpression("Unknown algebra operation.")


def parse_polynomial(expression: str, symbols: tuple[Symbol, ...] | None = None) -> Poly:
    """Parse into an exact bounded polynomial with optional declared variables."""
    tree, source = parse_expression(expression, symbolic=True)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    if not names <= ALLOWED_SYMBOLS:
        raise InvalidExpression("Supported variables: a, b, c, t, x, y and z.")
    if len(names) > MAX_VARIABLES:
        raise CalculationLimit(f"Use at most {MAX_VARIABLES} distinct variables.")
    if symbols is None:
        symbols = tuple(Symbol(name) for name in sorted(names or {"x"}))
    elif not names <= {str(symbol) for symbol in symbols}:
        raise InvalidExpression("Expression contains an undeclared variable.")
    return _evaluate(tree, source, symbols, 0)


def _evaluate(node: ast.expr, source: str, symbols: tuple[Symbol, ...], depth: int) -> Poly:
    check_depth(depth)
    if isinstance(node, ast.Constant):
        return _bounded(Poly(read_literal(node, source), *symbols, domain=QQ))
    if isinstance(node, ast.Name):
        return Poly(Symbol(node.id), *symbols, domain=QQ)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        value = _evaluate(node.operand, source, symbols, depth + 1)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and isinstance(
        node.op, ast.Add | ast.Sub | ast.Mult | ast.Div | ast.Pow
    ):
        left = _evaluate(node.left, source, symbols, depth + 1)
        right = _evaluate(node.right, source, symbols, depth + 1)
        match node.op:
            case ast.Add():
                return _bounded(left + right)
            case ast.Sub():
                return _bounded(left - right)
            case ast.Mult():
                return _multiply(left, right)
            case ast.Div():
                if right.is_zero:
                    raise UndefinedExpression("Division by zero is undefined.")
                if right.total_degree() != 0:
                    raise InvalidExpression("Variable denominators are not supported yet.")
                return _bounded(left.mul_ground(1 / right.as_expr()))
            case ast.Pow():
                return _power(left, right, symbols)
    raise InvalidExpression("Use polynomial arithmetic with explicit multiplication.")


def _multiply(left: Poly, right: Poly) -> Poly:
    if not left.is_zero and not right.is_zero:
        if left.total_degree() + right.total_degree() > MAX_DEGREE:
            raise CalculationLimit(f"Polynomial degree cannot exceed {MAX_DEGREE}.")
    return _bounded(left * right)


def _power(base: Poly, exponent: Poly, symbols: tuple[Symbol, ...]) -> Poly:
    if exponent.total_degree() != 0 or not exponent.as_expr().is_Integer:
        raise InvalidExpression("Polynomial exponents must be constant integers.")
    power = int(exponent.as_expr())
    if abs(power) > MAX_DEGREE:
        raise CalculationLimit(f"Exponent magnitude cannot exceed {MAX_DEGREE}.")
    if base.is_zero and power <= 0:
        raise UndefinedExpression("Zero to a zero or negative power is undefined here.")
    if power < 0:
        if base.total_degree() != 0:
            raise InvalidExpression("Negative variable powers are not supported yet.")
        return _bounded(Poly(base.as_expr() ** power, *symbols, domain=QQ))
    result = Poly(1, *symbols, domain=QQ)
    # Bound every multiplication rather than expanding an unbounded power at once.
    for _ in range(power):
        result = _multiply(result, base)
    return result


def _bounded(poly: Poly) -> Poly:
    if poly.total_degree() > MAX_DEGREE or len(poly.terms()) > MAX_TERMS:
        raise CalculationLimit("Polynomial exceeds the degree or term limit.")
    for coefficient in poly.coeffs():
        bits = max(abs(int(coefficient.p)).bit_length(), int(coefficient.q).bit_length())
        if bits > MAX_COEFFICIENT_BITS:
            raise CalculationLimit("Polynomial coefficient exceeds the exact size limit.")
    return poly
