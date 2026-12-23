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
CALCULATOR_FUNCTION_NAMES = FUNCTION_NAMES | frozenset(
    (
        "sec csc cot asec acsc acot asinh acosh atanh log10 log2 cbrt factorial floor ceil ceiling"
    ).split()
)
# Explicit radian functions also allow exact results to be reused in any mode.
RADIAN_FUNCTION_NAMES = frozenset("sin cos tan sec csc cot asin acos atan asec acsc acot".split())
CALCULATOR_FUNCTION_NAMES |= frozenset(name + "rad" for name in RADIAN_FUNCTION_NAMES)
COMPLEX_FUNCTION_NAMES = frozenset(
    "sqrt exp log ln sin cos tan sinh cosh tanh abs re im conj arg atan".split()
)
CONSTANT_NAMES = frozenset(("pi", "e"))
_TOKEN = re.compile(r"[0-9]+(?:\.[0-9]*)?|\.[0-9]+|[A-Za-z]+[0-9]*|[π√²³]|\*\*|[()+*/^×÷−·-]")
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]*)?|\.[0-9]+")
_ALIASES = {
    "π": "pi",
    "E": "e",
    "Abs": "abs",
    "×": "*",
    "÷": "/",
    "−": "-",
    "√": "sqrt",
    "·": "*",
}
_SUPERSCRIPTS = {"²": "2", "³": "3"}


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
        if "ans" in constants and value.lower() == "ans":
            value = "ans"
        if "i" in constants and value == "I":
            value = "i"
        offset = match.end()
        if value in _SUPERSCRIPTS:
            # A single superscript attaches to a completed base, never to another
            # exponent. Mixed power chains must use explicit grouping.
            if (
                not tokens
                or tokens[-1][1] not in ("number", "name", ")")
                or len(tokens) >= 2
                and tokens[-2][0] in ("^", "**")
                or offset < len(source)
                and source[offset] in "²³"
                or re.match(r"[ \t]*(?:\^|\*\*)", source[offset:])
            ):
                raise InvalidExpression("Use ^(...) for chained powers and longer exponents.")
            tokens.extend((("^", "operator"), (_SUPERSCRIPTS[value], "number")))
            continue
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

    def grouped(text: str) -> str:
        return rf"\left({text}\right)"

    def precedence(node: ast.expr) -> int:
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Add | ast.Sub):
                return 1
            if isinstance(node.op, ast.Mult):
                return 2
            if isinstance(node.op, ast.Pow):
                return 4
        if isinstance(node, ast.UnaryOp):
            return 3
        # Fractions and function arguments already group their contents visually.
        return 5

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
            return {"pi": r"\pi", "e": "e", "ans": r"\mathrm{Ans}"}.get(node.id, node.id)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
            operand = child(node.operand)
            if precedence(node.operand) <= 3:
                operand = grouped(operand)
            return ("+" if isinstance(node.op, ast.UAdd) else "-") + operand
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
                # Powers associate right; a powered, negative or fractional
                # base needs visible grouping. The exponent is already grouped.
                if precedence(node.left) <= 4 or isinstance(node.left, ast.BinOp):
                    left = grouped(left)
                return rf"{{{left}}}^{{{right}}}"
            if isinstance(node.op, ast.Add | ast.Sub | ast.Mult):
                level = precedence(node)
                if precedence(node.left) < level:
                    left = grouped(left)
                if precedence(node.right) <= level or isinstance(node.right, ast.UnaryOp):
                    right = grouped(right)
                sign = (
                    "+"
                    if isinstance(node.op, ast.Add)
                    else "-"
                    if isinstance(node.op, ast.Sub)
                    else r"\cdot"
                )
                return rf"{left} {sign} {right}"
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
            if name == "cbrt":
                return rf"\sqrt[3]{{{argument}}}"
            if name in ("log10", "log2"):
                return rf"\log_{{{name[3:]}}}\left({argument}\right)"
            if name == "factorial":
                return rf"\left({argument}\right)!"
            if name == "floor":
                return rf"\left\lfloor {argument}\right\rfloor"
            if name in ("ceil", "ceiling"):
                return rf"\left\lceil {argument}\right\rceil"
            if name == "abs":
                return rf"\left|{argument}\right|"
            return rf"\mathrm{{{name}}}\left({argument}\right)"
        raise InvalidExpression("Use supported mathematical operators and functions.")

    latex = render(tree)
    return MathInput(normalized, latex, scientific)


def inspect_calculator_input(source: str) -> MathInput:
    """Calculator-only extensions; the symbolic workspaces retain their grammar."""
    return inspect_math_input(
        source, functions=CALCULATOR_FUNCTION_NAMES, constants=CONSTANT_NAMES | {"ans"}
    )


def inspect_complex_input(source: str) -> MathInput:
    """Calculator-only complex syntax. Advanced retains its existing strict grammar."""
    return inspect_math_input(
        source, functions=COMPLEX_FUNCTION_NAMES, constants=CONSTANT_NAMES | {"i", "ans"}
    )
