"""Bounded exact and numerical tools using the existing safe grammars."""

import ast
import math
from enum import StrEnum

from sympy import (
    Abs,
    Add,
    E,
    I,
    Interval,
    Matrix,
    Poly,
    Rational,
    S,
    Symbol,
    Tuple,
    acos,
    arg,
    atan,
    binomial,
    cos,
    cosh,
    exp,
    factorial,
    im,
    interpolate,
    log,
    pi,
    re,
    series,
    simplify,
    sin,
    sinh,
    sqrt,
    tan,
    tanh,
)
from sympy.core.evalf import PrecisionExhausted
from sympy.core.function import PoleError
from sympy.polys.polyerrors import PolynomialError

from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.calculus import numeric_quadrature
from mathforge.engine.functions import VARIABLES, parse_function, real_continuous_on_interval
from mathforge.engine.math_input import inspect_complex_input, inspect_math_input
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
    VECTOR_ANGLE = "vector_angle"
    VECTOR_PROJECT = "vector_project"
    VECTOR_UNIT = "vector_unit"
    COMPLEX_CONJUGATE = "complex_conjugate"
    COMPLEX_POLAR = "complex_polar"
    SAMPLE_STATISTICS = "sample_statistics"
    LINEAR_REGRESSION = "linear_regression"
    BINOMIAL_PMF = "binomial_pmf"
    BINOMIAL_CDF = "binomial_cdf"
    POLYNOMIAL_INTERPOLATION = "polynomial_interpolation"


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


def _complex(source, *, calculator=False):
    """Share the bounded complex evaluator; legacy Advanced stays Gaussian-rational."""
    normalized = (
        inspect_complex_input(source)
        if calculator
        else inspect_math_input(
            source, variables=frozenset(("i",)), functions=frozenset(), constants=frozenset()
        )
    ).normalized
    tree, text = parse_expression(normalized, symbolic=True)
    functions = {
        "sqrt": sqrt,
        "exp": exp,
        "log": log,
        "ln": log,
        "sin": sin,
        "cos": cos,
        "tan": tan,
        "sinh": sinh,
        "cosh": cosh,
        "tanh": tanh,
        "abs": Abs,
        "re": re,
        "im": im,
        "conj": lambda value: value.conjugate(),
        "arg": arg,
        "atan": atan,
    }

    def bounded(value):
        if value.count_ops() > 256:
            raise CalculationLimit("Complex expression exceeds the symbolic budget.")
        for part in value.atoms(Rational):
            if max(abs(int(part.p)).bit_length(), int(part.q).bit_length()) > 4096:
                raise CalculationLimit("Complex value exceeds the exact size limit.")
        if value.is_finite is not True:
            raise UndefinedExpression("Complex result must be finite.")

    def visit(node, depth=0):
        check_depth(depth)
        if isinstance(node, ast.Constant):
            value = read_literal(node, text)
        elif isinstance(node, ast.Name) and node.id == "i":
            value = I
        elif calculator and isinstance(node, ast.Name) and node.id in ("pi", "e"):
            value = pi if node.id == "pi" else E
        elif (
            calculator
            and isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in functions
            and len(node.args) == 1
            and not node.keywords
        ):
            operand = visit(node.args[0], depth + 1)
            if node.func.id in ("arg", "log", "ln") and operand.is_zero is True:
                raise UndefinedExpression("The argument or logarithm of zero is undefined.")
            value = functions[node.func.id](operand)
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
                    if b.is_zero is True:
                        raise UndefinedExpression("Complex division by zero.")
                    value = a / b
                case ast.Pow():
                    if b.is_Integer is not True or abs(b) > 32:
                        raise InvalidExpression(
                            "Complex powers require integer exponents from -32 to 32."
                        )
                    if a.is_zero is True and b <= 0:
                        raise UndefinedExpression("Zero to a zero or negative power.")
                    value = a**b
                case _:
                    raise InvalidExpression("Unsupported complex arithmetic operation.")
        else:
            raise InvalidExpression("Use supported complex numbers and arithmetic operators.")
        bounded(value)
        real, imag = value.expand(complex=True).as_real_imag()
        for part in (real, imag):
            bounded(part)
            if not calculator and not isinstance(part, Rational):
                raise InvalidExpression("Only exact Gaussian rational numbers are supported.")
            if part.is_real is not True:
                raise UndefinedExpression(
                    "Could not establish finite real and imaginary components."
                )
        return real + I * imag

    result = visit(tree)
    if calculator:
        # Canonicalize the final rectangular components only (not every AST node).
        # This removes identities such as sqrt(1+i)^2 without repeatedly simplifying
        # intermediate values; the worker retains its time and memory limits.
        real, imag = (simplify(part) for part in result.as_real_imag())
        for part in (real, imag):
            bounded(part)
            if part.is_real is not True:
                raise UndefinedExpression("Could not establish real complex components.")
        result = real + I * imag
        bounded(result)
    return result


def complex_calculator_value(source):
    return _complex(source, calculator=True)


def complex_reusable_expression(text: str) -> str:
    """The editor accepts SymPy's I alias, but never a live Ans reference."""
    try:
        normalized = inspect_complex_input(text).normalized
        if "ans" not in normalized:
            return normalized
    except (InvalidExpression, CalculationLimit):
        pass
    return ""


def checked_complex_reuse(value) -> str:
    expression = complex_reusable_expression(str(value))
    if expression:
        try:
            if complex_calculator_value(expression) == value:
                return expression
        except (InvalidExpression, UndefinedExpression, CalculationLimit, ValueError):
            pass
    return ""


def complex_polar_note(value) -> str:
    if value.is_zero is True:
        return "Magnitude: 0 · Argument undefined at zero."
    return f"Magnitude: {abs(value)} · Principal argument (rad): {arg(value)}"


def _numeric_root(parsed, x, lower, upper, *, trace=None):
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
    if trace is not None:
        trace.append((a, b, fa, fb))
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
        if trace is not None:
            trace.append((a, b, mid, fm))
        if fm == 0 or width <= 1e-10 * max(1.0, abs(float(mid))):
            return (
                mid.evalf(16),
                f"Approximate bisection root; final bracket width {width:.3g} "
                "(numerically checked, not certified).",
            )
        if fm == fa:
            a, fa = mid, fm
        else:
            b = mid
    return (
        ((a + b) / 2).evalf(16),
        f"Approximate bisection root; final bracket width {float(b - a):.3g} "
        "(numerically checked, not certified).",
    )


NAMED_RESULTS = {
    AdvancedOperation.STATISTICS: (
        "Count",
        "Mean",
        "Median",
        "Population variance",
        "Population standard deviation",
        "Minimum",
        "Maximum",
    ),
    AdvancedOperation.SAMPLE_STATISTICS: (
        "Count",
        "Mean",
        "Median",
        "Sample variance",
        "Sample standard deviation",
        "Minimum",
        "Maximum",
    ),
    AdvancedOperation.LINEAR_REGRESSION: ("Slope", "Intercept", "R²"),
    AdvancedOperation.COMPLEX_POLAR: ("Magnitude", "Principal argument (radians)"),
}


def _paired_values(expression, maximum=64):
    parts = expression.split(";")
    if len(parts) != 2:
        raise InvalidExpression("Enter two comma-separated lists separated by a semicolon.")
    a, b = (_values(part, maximum) for part in parts)
    if len(a) != len(b):
        raise InvalidExpression("Both lists must contain the same number of values.")
    if any(max(abs(int(v.p)).bit_length(), int(v.q).bit_length()) > 256 for v in (*a, *b)):
        raise CalculationLimit("Paired data entries exceed the 256-bit rational limit.")
    return a, b


def _binomial_probability(expression, cumulative):
    parts = expression.split(",")
    if len(parts) != 3:
        raise InvalidExpression("Enter n,k,p (trials, successes, probability).")
    n, k = map(_integer, parts[:2])
    p = evaluate_arithmetic(parts[2])
    if not 0 <= k <= n <= 200 or not 0 <= p <= 1:
        raise InvalidExpression("Require 0 ≤ k ≤ n ≤ 200 and 0 ≤ p ≤ 1.")
    if n * max(abs(int(p.p)).bit_length(), int(p.q).bit_length()) > 12000:
        raise CalculationLimit("Binomial probability exceeds the exact arithmetic budget.")
    # Exact rational arithmetic, including the degenerate p=0 and p=1 cases.
    if p == 0:
        value = S.One if cumulative or k == 0 else S.Zero
    elif p == 1:
        value = S.One if k == n else S.Zero
    else:
        value = Add(
            *(
                binomial(n, j) * p**j * (1 - p) ** (n - j)
                for j in (range(k + 1) if cumulative else (k,))
            )
        )
    return (
        value,
        (
            "Exact binomial probability P(X ≤ k)."
            if cumulative
            else "Exact binomial probability P(X = k)."
        ),
        False,
    )


def evaluate_advanced(
    expression, operation, *, variable="x", order=1, lower="", upper="", point="", trace=None
):
    """Return (mathematical object, note, approximate flag)."""
    if operation in (
        AdvancedOperation.COMPLEX,
        AdvancedOperation.COMPLEX_CONJUGATE,
        AdvancedOperation.COMPLEX_POLAR,
    ):
        value = _complex(expression)
        if operation is AdvancedOperation.COMPLEX_CONJUGATE:
            return value.conjugate(), "Exact complex conjugate.", False
        if operation is AdvancedOperation.COMPLEX_POLAR:
            if value == 0:
                raise UndefinedExpression("The argument of zero is undefined.")
            return (
                Tuple(abs(value), arg(value)),
                "Magnitude and principal argument in radians, in (−π, π].",
                False,
            )
        return value, "Exact complex arithmetic; i² = -1.", False
    if operation in (AdvancedOperation.BINOMIAL_PMF, AdvancedOperation.BINOMIAL_CDF):
        return _binomial_probability(expression, operation is AdvancedOperation.BINOMIAL_CDF)
    if operation is AdvancedOperation.POLYNOMIAL_INTERPOLATION:
        xs, ys = _paired_values(expression, 10)
        if any(max(abs(int(v.p)).bit_length(), int(v.q).bit_length()) > 128 for v in (*xs, *ys)):
            raise CalculationLimit("Interpolation entries exceed the 128-bit rational limit.")
        if len(set(xs)) != len(xs):
            raise InvalidExpression("Interpolation abscissae must be distinct.")
        x = Symbol("x", real=True)
        polynomial = interpolate(list(zip(xs, ys, strict=True)), x).expand()
        if any(polynomial.subs(x, a) != b for a, b in zip(xs, ys, strict=True)):
            raise ArithmeticError("Interpolation failed exact verification.")
        return (
            polynomial,
            f"Exact interpolating polynomial through {len(xs)} points; all points verified.",
            False,
        )
    if operation is AdvancedOperation.LINEAR_REGRESSION:
        xs, ys = _paired_values(expression)
        n = len(xs)
        if n < 2:
            raise InvalidExpression("Regression requires at least two paired observations.")
        mx, my = Add(*xs) / n, Add(*ys) / n
        xx = Add(*((x - mx) ** 2 for x in xs))
        yy = Add(*((y - my) ** 2 for y in ys))
        xy = Add(*((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)))
        if xx == 0:
            raise UndefinedExpression("Regression requires nonconstant x values.")
        slope = xy / xx
        intercept = my - slope * mx
        if yy == 0:
            # A perfect constant fit has zero total variation; R² is undefined.
            return (
                Tuple(slope, intercept, S.NaN),
                "Exact least-squares fit y = slope*x + intercept; R² undefined for constant y.",
                False,
            )
        return (
            Tuple(slope, intercept, xy**2 / (xx * yy)),
            "Exact least-squares fit y = slope*x + intercept; coefficient of determination R².",
            False,
        )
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
    if operation in (AdvancedOperation.STATISTICS, AdvancedOperation.SAMPLE_STATISTICS):
        sample = operation is AdvancedOperation.SAMPLE_STATISTICS
        values = sorted(_values(expression))
        n = len(values)
        mean = Add(*values) / n
        median = (values[(n - 1) // 2] + values[n // 2]) / 2
        if sample and n < 2:
            raise InvalidExpression("Sample variance requires at least two observations.")
        variance = Add(*((v - mean) ** 2 for v in values)) / (n - 1 if sample else n)
        return (
            Tuple(n, mean, median, variance, sqrt(variance), values[0], values[-1]),
            (
                "(Count, mean, median, sample variance, sample standard deviation, min, max)."
                if sample
                else "(Count, mean, median, population variance, "
                "population standard deviation, min, max)."
            ),
            False,
        )
    if operation in (
        AdvancedOperation.VECTOR_DOT,
        AdvancedOperation.VECTOR_CROSS,
        AdvancedOperation.VECTOR_NORM,
        AdvancedOperation.VECTOR_UNIT,
        AdvancedOperation.VECTOR_ANGLE,
        AdvancedOperation.VECTOR_PROJECT,
    ):
        single = operation in (AdvancedOperation.VECTOR_NORM, AdvancedOperation.VECTOR_UNIT)
        parts = expression.split(";")
        if len(parts) != (1 if single else 2):
            raise InvalidExpression(
                "Enter one vector, or two comma-separated vectors separated by ;."
            )
        a = Matrix(_values(parts[0], 6))
        if operation is AdvancedOperation.VECTOR_NORM:
            return sqrt(a.dot(a)), "Exact Euclidean norm.", False
        if operation is AdvancedOperation.VECTOR_UNIT:
            length = sqrt(a.dot(a))
            if length == 0:
                raise UndefinedExpression("The zero vector has no unit direction.")
            return a / length, "Exact unit vector; Euclidean norm equals one.", False
        b = Matrix(_values(parts[1], 6))
        if len(a) != len(b):
            raise InvalidExpression("Vector dimensions must match.")
        if operation is AdvancedOperation.VECTOR_CROSS:
            if len(a) != 3:
                raise InvalidExpression("Cross product requires two 3D vectors.")
            return a.cross(b), "Exact cross product.", False
        if operation is AdvancedOperation.VECTOR_PROJECT:
            if b.dot(b) == 0:
                raise UndefinedExpression("Cannot project onto the zero vector.")
            return (
                a.dot(b) / b.dot(b) * b,
                "Orthogonal projection of vector A onto vector B.",
                False,
            )
        if operation is AdvancedOperation.VECTOR_ANGLE:
            if a.dot(a) == 0 or b.dot(b) == 0:
                raise UndefinedExpression("The zero vector has no angle.")
            return (
                acos(a.dot(b) / sqrt(a.dot(a) * b.dot(b))),
                "Exact angle in radians, between 0 and π.",
                False,
            )
        return a.dot(b), "Exact dot product.", False
    if operation not in PARAMETER_OPERATIONS or variable not in VARIABLES:
        raise InvalidExpression("Select a supported operation and variable.")
    x = Symbol(variable, real=True)
    expression = inspect_math_input(expression, variables=frozenset((variable,))).normalized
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
        value, note = _numeric_root(parsed, x, a, b, trace=trace)
        return value, note, True
    lo, hi = (a, b) if (b - a).is_nonnegative is True else (b, a)
    if not real_continuous_on_interval(parsed, x, Interval(lo, hi)):
        raise InvalidExpression("Could not verify continuity on the closed integration interval.")
    result = numeric_quadrature(f, x, a, b)
    return (
        result,
        "Numerical quadrature (20-digit working result); not a guaranteed error bound.",
        True,
    )
