"""Shared lexical and AST validation. No Python code is executed."""

import ast
import re

from sympy import Rational

MAX_INPUT_LENGTH = 512
MAX_NODES = 128
MAX_DEPTH = 32
MAX_LITERAL_DIGITS = 64

_NUMERIC_INPUT = re.compile(r"[0-9.()+*/^ \t-]+", re.ASCII)
_SYMBOLIC_INPUT = re.compile(r"[a-z0-9.()+*/^ \t-]+", re.ASCII)
_NUMBER = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", re.ASCII)
_NORMALIZATION = str.maketrans({"×": "*", "÷": "/", "−": "-", "π": "pi", "∞": "oo"})


class InvalidExpression(ValueError):
    """The expression is outside the supported grammar."""


class UndefinedExpression(ValueError):
    """A mathematical operation is undefined."""


class CalculationLimit(ValueError):
    """An expression exceeds a resource budget."""


def parse_expression(expression: str, *, symbolic: bool = False) -> tuple[ast.expr, str]:
    """Parse syntax only; each engine explicitly interprets permitted AST nodes."""
    if len(expression) > MAX_INPUT_LENGTH:
        raise CalculationLimit(f"Expression exceeds {MAX_INPUT_LENGTH} characters.")
    source = expression.strip(" \t").translate(_NORMALIZATION).replace("^", "**")
    if not source:
        raise InvalidExpression("Enter an expression first.")
    allowed = _SYMBOLIC_INPUT if symbolic else _NUMERIC_INPUT
    if not allowed.fullmatch(source):
        raise InvalidExpression("Unsupported characters in expression.")
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as error:
        raise InvalidExpression("Check the expression syntax and parentheses.") from error
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise CalculationLimit("Too many operations in one expression.")
    return tree.body, source


def check_depth(depth: int) -> None:
    if depth > MAX_DEPTH:
        raise CalculationLimit("Expression nesting is too deep.")


def read_literal(node: ast.Constant, source: str) -> Rational:
    # Use text, not the already-rounded AST floating-point value.
    literal = ast.get_source_segment(source, node)
    if literal is None or not _NUMBER.fullmatch(literal):
        raise InvalidExpression("Only ordinary decimal and integer numbers are supported.")
    if len(literal.replace(".", "")) > MAX_LITERAL_DIGITS:
        raise CalculationLimit(f"Numbers may contain at most {MAX_LITERAL_DIGITS} digits.")
    return Rational(literal)
