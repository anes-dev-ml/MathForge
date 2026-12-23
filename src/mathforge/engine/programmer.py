"""Fixed-width integer arithmetic. Python AST is inspected, never executed."""

import ast
import re

from mathforge.engine.parsing import (
    MAX_INPUT_LENGTH,
    MAX_NODES,
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    check_depth,
)

WORD_SIZES = (8, 16, 32, 64)
DEFAULT_WORD_SIZE = 32
DEFAULT_SIGNED = True
_LITERAL = re.compile(r"(?:0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|[0-9]+)")
_ALLOWED = re.compile(r"[0-9a-fA-FxXoObBnNsS()+*/%&|^~<> \t-]+")
_BINARY = (
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.BitAnd,
    ast.BitOr,
    ast.BitXor,
    ast.LShift,
    ast.RShift,
)


def validate_word_settings(bits: int, signed: bool) -> None:
    if type(bits) is not int or bits not in WORD_SIZES or type(signed) is not bool:
        raise InvalidExpression("Choose 8, 16, 32 or 64 bits and signed or unsigned.")


def _parse(source: str, *, allow_answer: bool = False):
    if len(source) > MAX_INPUT_LENGTH:
        raise CalculationLimit("Expression exceeds the input limit.")
    source = source.strip().translate(str.maketrans({"×": "*", "÷": "/", "−": "-"}))
    if not source or not _ALLOWED.fullmatch(source):
        raise InvalidExpression("Use integers, base prefixes, and programmer operators.")
    source = re.sub(r"\bans\b", "ans", source, flags=re.IGNORECASE)
    try:
        tree = ast.parse(source, mode="eval")
    except (ValueError, SyntaxError, RecursionError) as error:
        raise InvalidExpression("Check integer syntax and parentheses.") from error
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise CalculationLimit("Too many operations in one expression.")

    def validate(node, depth=0):
        check_depth(depth)
        if isinstance(node, ast.Constant) and type(node.value) is int:
            literal = ast.get_source_segment(source, node)
            if literal and _LITERAL.fullmatch(literal):
                return
        elif isinstance(node, ast.Name) and node.id == "ans" and allow_answer:
            return
        elif isinstance(node, ast.UnaryOp) and isinstance(
            node.op, ast.UAdd | ast.USub | ast.Invert
        ):
            validate(node.operand, depth + 1)
            return
        elif isinstance(node, ast.BinOp) and isinstance(node.op, _BINARY):
            validate(node.left, depth + 1)
            validate(node.right, depth + 1)
            return
        raise InvalidExpression("Use supported integer operators; ^ is XOR, not exponentiation.")

    validate(tree.body)
    return tree.body, source


def inspect_programmer_input(source: str) -> str:
    return _parse(source, allow_answer=True)[1]


def resolve_programmer_answer(source: str, answer: str) -> str:
    normalized = inspect_programmer_input(source)
    if re.search(r"\bans\b", normalized):
        if not answer:
            raise InvalidExpression("Ans is empty in this programmer context.")
        normalized = re.sub(r"\bans\b", lambda _: f"({answer})", normalized)
    return _parse(normalized)[1]


def evaluate_programmer(source: str, bits: int = DEFAULT_WORD_SIZE, signed: bool = DEFAULT_SIGNED):
    """Wrap each operation to the word width; interpret division/right shift by signedness."""
    validate_word_settings(bits, signed)
    tree, _ = _parse(source)
    modulus = 1 << bits
    mask = modulus - 1

    def decode(raw):
        return raw - modulus if signed and raw >= modulus // 2 else raw

    def visit(node):
        if isinstance(node, ast.Constant):
            if node.value > mask:
                raise CalculationLimit("Integer literal does not fit the selected word.")
            return node.value
        if isinstance(node, ast.UnaryOp):
            value = visit(node.operand)
            if isinstance(node.op, ast.USub):
                return -value & mask
            if isinstance(node.op, ast.Invert):
                return ~value & mask
            return value
        left, right = visit(node.left), visit(node.right)
        a, b = decode(left), decode(right)
        match node.op:
            case ast.Add():
                value = left + right
            case ast.Sub():
                value = left - right
            case ast.Mult():
                value = left * right
            case ast.BitAnd():
                value = left & right
            case ast.BitOr():
                value = left | right
            case ast.BitXor():
                value = left ^ right
            case ast.LShift() | ast.RShift():
                if not 0 <= b < bits:
                    raise InvalidExpression("Shift count must be from 0 to word size minus one.")
                value = left << b if isinstance(node.op, ast.LShift) else a >> b
            case ast.Div() | ast.FloorDiv() | ast.Mod():
                if b == 0:
                    raise UndefinedExpression("Integer division by zero.")
                quotient = abs(a) // abs(b)
                if (a < 0) != (b < 0):
                    quotient = -quotient
                value = a - quotient * b if isinstance(node.op, ast.Mod) else quotient
            case _:
                raise InvalidExpression("Unsupported integer operator.")
        return value & mask

    raw = visit(tree)
    value = decode(raw)
    note = (
        f"DEC: {value}    HEX: 0x{raw:0{bits // 4}X}\n"
        f"OCT: 0o{raw:0{(bits + 2) // 3}o}\n"
        f"BIN: 0b{raw:0{bits}b}\n"
        f"{bits}-bit {'signed' if signed else 'unsigned'} · wrapping arithmetic"
    )
    return value, note
