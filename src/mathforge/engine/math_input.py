"""Bounded, syntax-only editor adapter. No symbolic evaluation or arbitrary code."""

import ast
import re
from dataclasses import dataclass

from mathforge.engine.parsing import (
    MAX_INPUT_LENGTH,
    MAX_LITERAL_DIGITS,
    CalculationLimit,
    InvalidExpression,
    check_depth,
    parse_expression,
)

FUNCTION_NAMES = frozenset("sin cos tan asin acos atan exp log ln sqrt abs sinh cosh tanh".split())
CONSTANT_NAMES = frozenset(("pi", "e"))
_TOKEN = re.compile(r"[0-9]+(?:\.[0-9]*)?|\.[0-9]+|[A-Za-z]+|π|\*\*|[()+*/^×÷−-]")
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]*)?|\.[0-9]+")
_ALIASES = {"π": "pi", "E": "e", "Abs": "abs", "×": "*", "÷": "/", "−": "-"}


@dataclass(frozen=True, slots=True)
class MathInput:
    normalized: str
    latex: str
    scientific: bool


def inspect_math_input(
    source: str,
    *,
    variables: frozenset[str] = frozenset(),
    functions: frozenset[str] = FUNCTION_NAMES,
    constants: frozenset[str] = CONSTANT_NAMES,
) -> MathInput:
    """Tokenize implicit products, validate a small AST, and generate safe LaTeX."""
    if len(source) > MAX_INPUT_LENGTH:
        raise CalculationLimit("Expression exceeds 512 characters.")
    tokens: list[tuple[str, str]] = []
    offset = 0
    while offset < len(source):
        if source[offset] in " \t":
            offset += 1
            continue
        match = _TOKEN.match(source, offset)
        if match is None:
            raise InvalidExpression(f"Unsupported character at position {offset + 1}.")
        value = _ALIASES.get(match[0], match[0])
        offset = match.end()
        if _NUMBER.fullmatch(value):
            if len(value.replace(".", "")) > MAX_LITERAL_DIGITS:
                raise CalculationLimit("Number exceeds the literal digit limit.")
            kind = "number"
        elif value in functions:
            kind = "function"
        elif value in variables | constants:
            kind = "name"
        elif value in ("(", ")"):
            kind = value
        elif value in ("+", "-", "*", "/", "^", "**"):
            kind = "operator"
        else:
            raise InvalidExpression(f"Unknown name: {value}. Use explicit function parentheses.")
        tokens.append((value, kind))
    if not tokens:
        raise InvalidExpression("Enter an expression.")
    parts = []
    implicit = False
    for i, (value, kind) in enumerate(tokens):
        previous = tokens[i - 1][1] if i else ""
        if i and tokens[i - 1][0] == "*" and value == "*":
            raise InvalidExpression("Write exponentiation as ^ or contiguous **.")
        if previous == "function" and kind != "(":
            raise InvalidExpression("Function arguments require parentheses.")
        if previous in ("number", "name") and kind == "number":
            raise InvalidExpression("Separate numbers and names with an explicit operator.")
        if previous in ("number", "name", ")") and kind in ("name", "function", "("):
            parts.append("*")
            implicit = True
        elif previous == ")" and kind == "number":
            parts.append("*")
            implicit = True
        parts.append(value)
    normalized = "".join(parts)
    tree, canonical = parse_expression(normalized, symbolic=True)
    scientific = implicit or any(kind in ("name", "function") for _, kind in tokens)

    def render(node: ast.expr, depth=0) -> str:
        nonlocal scientific
        check_depth(depth)

        def child(item):
            return render(item, depth + 1)

        if isinstance(node, ast.Constant):
            literal = ast.get_source_segment(canonical, node)
            if literal is None or not _NUMBER.fullmatch(literal):
                raise InvalidExpression("Use ordinary integer or decimal numbers.")
            return literal
        if isinstance(node, ast.Name) and node.id in variables | constants:
            return {"pi": r"\pi", "e": "e"}.get(node.id, node.id)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
            return ("+" if isinstance(node.op, ast.UAdd) else "-") + child(node.operand)
        if isinstance(node, ast.BinOp):
            left, right = child(node.left), child(node.right)
            if isinstance(node.op, ast.Div):
                return rf"\frac{{{left}}}{{{right}}}"
            if isinstance(node.op, ast.Pow):
                if any(
                    isinstance(part, ast.Div)
                    or isinstance(part, ast.Constant)
                    and type(part.value) is float
                    for part in ast.walk(node.right)
                ):
                    scientific = True
                return rf"\left({left}\right)^{{{right}}}"
            if isinstance(node.op, ast.Add | ast.Sub | ast.Mult):
                sign = (
                    "+"
                    if isinstance(node.op, ast.Add)
                    else "-"
                    if isinstance(node.op, ast.Sub)
                    else r"\cdot"
                )
                return rf"\left({left}{sign} {right}\right)"
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in functions
            and len(node.args) == 1
            and not node.keywords
        ):
            name = node.func.id
            argument = child(node.args[0])
            if name == "sqrt":
                return rf"\sqrt{{{argument}}}"
            if name == "abs":
                return rf"\left|{argument}\right|"
            return rf"\mathrm{{{name}}}\left({argument}\right)"
        raise InvalidExpression("Use supported mathematical operators and functions.")

    latex = render(tree)
    return MathInput(normalized, latex, scientific)
