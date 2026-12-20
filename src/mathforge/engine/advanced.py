"""Bounded exact and numerical tools using the existing safe grammars."""

import ast
import math
from enum import StrEnum

from sympy import (
    Add,
    I,
    Integral,
    Interval,
    Matrix,
    Poly,
    Rational,
    S,
    Symbol,
    Tuple,
    binomial,
    factorial,
    series,
    simplify,
    sqrt,
)
from sympy.core.evalf import PrecisionExhausted
from sympy.core.function import PoleError
from sympy.polys.polyerrors import PolynomialError

from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.functions import VARIABLES, parse_function, real_continuous_on_interval
from mathforge.engine.parsing import (
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    check_depth,
    parse_expression,
    read_literal,
)


class AdvancedOperation(StrEnum):
    TAYLOR = "taylor"
    SEQUENCE = "sequence"
    SUMMATION = "summation"
    VECTOR_DOT = "vector_dot"
    VECTOR_CROSS = "vector_cross"
    VECTOR_NORM = "vector_norm"
    COMPLEX = "complex"
    COMBINATIONS = "combinations"
    PERMUTATIONS = "permutations"
    STATISTICS = "statistics"
    NUMERIC_INTEGRAL = "numeric_integral"
    NUMERIC_ROOT = "numeric_root"


PARAMETER_OPERATIONS = frozenset(
    {
        AdvancedOperation.TAYLOR,
        AdvancedOperation.SEQUENCE,
        AdvancedOperation.SUMMATION,
        AdvancedOperation.NUMERIC_INTEGRAL,
        AdvancedOperation.NUMERIC_ROOT,
    }
)


def _values(text, maximum=64):
    parts = text.split(",")
    if len(parts) > maximum:
        raise CalculationLimit(f"Use at most {maximum} entries.")
    if any(not part.strip() for part in parts):
        raise InvalidExpression("Enter comma-separated rational values.")
    return [evaluate_arithmetic(part) for part in parts]


def _integer(text):
    value = evaluate_arithmetic(text)
    if not value.is_Integer:
        raise InvalidExpression("Enter an integer.")
    return int(value)


def _constant(text):
    value = parse_function(text, None).expression
    if value.is_real is not True or value.is_finite is not True:
        raise InvalidExpression("Enter a finite real constant.")
    return value


def _point_value(parsed, x, value):
    for expr, kind in parsed.conditions:
        current = expr.subs(x, value)
        valid = (
            current.is_positive
            if kind == "positive"
            else current.is_nonnegative
            if kind == "nonnegative"
            else current.is_nonzero
        )
        if valid is not True:
            raise UndefinedExpression(
                "An original domain restriction fails at an evaluation point."
            )
    result = parsed.expression.subs(x, value)
    if result.is_real is not True or result.is_finite is not True:
        raise UndefinedExpression("An evaluation point is not finite and real.")
    return result


def _complex(source):
    tree, text = parse_expression(source, symbolic=True)

    def visit(node, depth=0):
        check_depth(depth)
        if isinstance(node, ast.Constant):
            value = read_literal(node, text)
        elif isinstance(node, ast.Name) and node.id == "i":
            value = I
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
            value = visit(node.operand, depth + 1)
            if isinstance(node.op, ast.USub):
                value = -value
        elif isinstance(node, ast.BinOp):
            a, b = visit(node.left, depth + 1), visit(node.right, depth + 1)
            match node.op:
                case ast.Add():
                    value = a + b
                case ast.Sub():
                    value = a - b
                case ast.Mult():
                    value = a * b
                case ast.Div():
                    if b == 0:
                        raise UndefinedExpression("Complex division by zero.")
                    value = a / b
                case ast.Pow():
                    if b.is_Integer is not True or abs(b) > 32:
                        raise InvalidExpression(
                            "Complex powers require integer exponents from -32 to 32."
                        )
                    if a == 0 and b <= 0:
                        raise UndefinedExpression("Zero to a zero or negative power.")
                    value = a**b
                case _:
                    raise InvalidExpression("Unsupported complex arithmetic operation.")
        else:
            raise InvalidExpression("Use rational numbers, i, and explicit arithmetic operators.")
        real, imag = value.expand(complex=True).as_real_imag()
        for part in (real, imag):
            if not isinstance(part, Rational):
                raise InvalidExpression("Only exact Gaussian rational numbers are supported.")
            if max(abs(int(part.p)).bit_length(), int(part.q).bit_length()) > 4096:
                raise CalculationLimit("Complex value exceeds the exact size limit.")
        return real + I * imag

    return visit(tree)


def _numeric_root(parsed, x, lower, upper):
    interval = Interval(lower, upper)
    if not real_continuous_on_interval(parsed, x, interval):
        raise InvalidExpression("Could not verify continuity on the root bracket.")
    a, b = lower, upper
    if not all(math.isfinite(float(v)) and abs(float(v)) <= 1e6 for v in (a, b)):
        raise CalculationLimit("Numeric root bounds must be within ±1000000.")

    def sign_at(point):
        try:
            result = parsed.expression.subs(x, point)
            if result.is_zero is True:
                return 0
            evaluated = result.evalf(30, maxn=100, strict=True)
            if evaluated.is_positive is True:
                return 1
            if evaluated.is_negative is True:
                return -1
            raise ValueError("Unverified sign")
        except (PrecisionExhausted, ArithmeticError, ValueError, TypeError) as error:
            raise UndefinedExpression(
                "Could not verify a numeric sign within the bracket."
            ) from error

    fa, fb = sign_at(a), sign_at(b)
    if fa == 0:
        return a.evalf(16), "Approximate endpoint root."
    if fb == 0:
        return b.evalf(16), "Approximate endpoint root."
    if fa == fb:
        raise InvalidExpression("The endpoints must have opposite signs; try another bracket.")
    for _ in range(64):
        mid = (a + b) / 2
        fm = sign_at(mid)
        width = float(b - a)
        if fm == 0 or width <= 1e-10 * max(1.0, abs(float(mid))):
            return mid.evalf(16), f"Approximate bisection root; final bracket width {width:.3g}."
        if fm == fa:
            a, fa = mid, fm
        else:
            b = mid
    return ((a + b) / 2).evalf(
        16
    ), f"Approximate bisection root; final bracket width {float(b - a):.3g}."


def evaluate_advanced(
    expression, operation, *, variable="x", order=1, lower="", upper="", point=""
):
    """Return (mathematical object, note, approximate flag)."""
    if operation is AdvancedOperation.COMPLEX:
        return _complex(expression), "Exact complex arithmetic; i² = -1.", False
    if operation in (AdvancedOperation.COMBINATIONS, AdvancedOperation.PERMUTATIONS):
        parts = expression.split(",")
        if len(parts) != 2:
            raise InvalidExpression("Enter n,r (e.g. 10,3).")
        n, r = map(_integer, parts)
        if not 0 <= r <= n <= 200:
            raise InvalidExpression("Require 0 ≤ r ≤ n ≤ 200.")
        value = (
            binomial(n, r)
            if operation is AdvancedOperation.COMBINATIONS
            else factorial(n) / factorial(n - r)
        )
        return value, "Exact integer count.", False
    if operation is AdvancedOperation.STATISTICS:
        values = sorted(_values(expression))
        n = len(values)
        mean = Add(*values) / n
        median = (values[(n - 1) // 2] + values[n // 2]) / 2
        variance = Add(*((v - mean) ** 2 for v in values)) / n
        return (
            Tuple(n, mean, median, variance, sqrt(variance), values[0], values[-1]),
            (
                "(Count, mean, median, population variance, population "
                "standard deviation, min, max)."
            ),
            False,
        )
    if operation in (
        AdvancedOperation.VECTOR_DOT,
        AdvancedOperation.VECTOR_CROSS,
        AdvancedOperation.VECTOR_NORM,
    ):
        parts = expression.split(";")
        if len(parts) != (1 if operation is AdvancedOperation.VECTOR_NORM else 2):
            raise InvalidExpression(
                "Enter one vector, or two comma-separated vectors separated by ;."
            )
        a = Matrix(_values(parts[0], 6))
        if operation is AdvancedOperation.VECTOR_NORM:
            return sqrt(a.dot(a)), "Exact Euclidean norm.", False
        b = Matrix(_values(parts[1], 6))
        if len(a) != len(b):
            raise InvalidExpression("Vector dimensions must match.")
        if operation is AdvancedOperation.VECTOR_CROSS:
            if len(a) != 3:
                raise InvalidExpression("Cross product requires two 3D vectors.")
            return a.cross(b), "Exact cross product.", False
        return a.dot(b), "Exact dot product.", False
    if operation not in PARAMETER_OPERATIONS or variable not in VARIABLES:
        raise InvalidExpression("Select a supported operation and variable.")
    x = Symbol(variable, real=True)
    parsed = parse_function(expression, x)
    f = parsed.expression
    if operation is AdvancedOperation.TAYLOR:
        if type(order) is not int or not 1 <= order <= 10:
            raise InvalidExpression("Choose Taylor degree from 1 to 10.")
        center = _constant(point)
        _point_value(parsed, x, center)
        if not any(
            real_continuous_on_interval(parsed, x, Interval(center - S.One / n, center + S.One / n))
            for n in (2, 16, 128)
        ):
            raise InvalidExpression("Could not verify a two-sided real neighborhood.")
        try:
            right = series(f, x, center, order + 1, dir="+").removeO()
            left = series(f, x, center, order + 1, dir="-").removeO()
            polynomial = Poly(right, x)
        except (NotImplementedError, ValueError, TypeError, PolynomialError, PoleError) as error:
            raise InvalidExpression(
                "Ordinary Taylor polynomial could not be established."
            ) from error
        if polynomial.degree() > order or simplify(right - left).is_zero is not True:
            raise InvalidExpression("Could not verify matching ordinary Taylor expansions.")
        return right, f"Taylor polynomial through degree {order}; center {center}.", False
    if operation in (AdvancedOperation.SEQUENCE, AdvancedOperation.SUMMATION):
        a, b = _integer(lower), _integer(upper)
        cap = 50 if operation is AdvancedOperation.SEQUENCE else 200
        if b < a or b - a + 1 > cap or max(abs(a), abs(b)) > 10000:
            raise CalculationLimit(f"Use an increasing finite index range of at most {cap} terms.")
        terms = [_point_value(parsed, x, S(index)) for index in range(a, b + 1)]
        return (
            (Tuple(*terms) if operation is AdvancedOperation.SEQUENCE else Add(*terms)),
            (f"Exact finite index range: {a} to {b}."),
            False,
        )
    a, b = _constant(lower), _constant(upper)
    if operation is AdvancedOperation.NUMERIC_ROOT:
        if (b - a).is_positive is not True:
            raise InvalidExpression("Root bounds must be strictly increasing.")
        value, note = _numeric_root(parsed, x, a, b)
        return value, note, True
    lo, hi = (a, b) if (b - a).is_nonnegative is True else (b, a)
    if not real_continuous_on_interval(parsed, x, Interval(lo, hi)):
        raise InvalidExpression("Could not verify continuity on the closed integration interval.")
    try:
        result = Integral(f, (x, a, b)).evalf(20, maxn=100, strict=True)
    except (PrecisionExhausted, NotImplementedError, ValueError) as error:
        raise InvalidExpression(
            "Could not establish a numerical integral at requested precision."
        ) from error
    if result.is_real is not True or result.is_finite is not True or result.has(Integral):
        raise InvalidExpression("Numeric integration did not produce a finite real approximation.")
    return (
        result,
        "Numerical quadrature (20-digit working result); not a guaranteed error bound.",
        True,
    )
