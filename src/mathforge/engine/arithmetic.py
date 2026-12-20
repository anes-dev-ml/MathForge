"""Restricted arithmetic grammar backed by SymPy exact rational numbers."""

import ast

from sympy import Integer, Rational

from mathforge.engine.parsing import (
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    check_depth,
    parse_expression,
    read_literal,
)

MAX_EXPONENT = 128
MAX_RESULT_BITS = 4096


def evaluate_arithmetic(expression: str) -> Rational:
    """Parse math syntax without executing Python or evaluating arbitrary names.

    Only decimal/integer literals, grouping, unary signs, and the five rational
    arithmetic operations are supported. AST nodes are explicitly interpreted.
    """
    tree, source = parse_expression(expression)
    return _evaluate(tree, source, depth=0)


def _evaluate(node: ast.expr, source: str, depth: int) -> Rational:
    check_depth(depth)

    if isinstance(node, ast.Constant):
        return _bounded(read_literal(node, source))

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        value = _evaluate(node.operand, source, depth + 1)
        return value if isinstance(node.op, ast.UAdd) else -value

    if isinstance(node, ast.BinOp) and isinstance(
        node.op, ast.Add | ast.Sub | ast.Mult | ast.Div | ast.Pow
    ):
        left = _evaluate(node.left, source, depth + 1)
        right = _evaluate(node.right, source, depth + 1)
        match node.op:
            case ast.Add():
                return _bounded(left + right)
            case ast.Sub():
                return _bounded(left - right)
            case ast.Mult():
                return _bounded(left * right)
            case ast.Div():
                if right == 0:
                    raise UndefinedExpression("Division by zero is undefined.")
                return _bounded(left / right)
            case ast.Pow():
                return _power(left, right)

    raise InvalidExpression("This operation is not supported by the arithmetic calculator.")


def _power(base: Rational, exponent: Rational) -> Rational:
    if not isinstance(exponent, Integer):
        raise InvalidExpression("Only integer exponents are supported in exact arithmetic.")
    if abs(exponent) > MAX_EXPONENT:
        raise CalculationLimit(f"Exponent magnitude must not exceed {MAX_EXPONENT}.")

    power = int(exponent)
    if base == 0 and power <= 0:
        raise UndefinedExpression("Zero to a zero or negative power is undefined here.")

    # Conservative size estimate before computing a potentially huge power.
    # Zero, one and minus one remain small regardless of the permitted exponent.
    if abs(base) > 1 or (base != 0 and abs(base) < 1):
        bits = max(abs(int(base.p)).bit_length(), int(base.q).bit_length())
        if bits * abs(power) > MAX_RESULT_BITS:
            raise CalculationLimit("Power exceeds the exact-arithmetic size limit.")

    return _bounded(base**power)


def _bounded(value: Rational) -> Rational:
    if max(abs(int(value.p)).bit_length(), int(value.q).bit_length()) > MAX_RESULT_BITS:
        raise CalculationLimit("Result exceeds the exact-arithmetic size limit.")
    return value
