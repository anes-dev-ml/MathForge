"""Exact educational adapters for the advanced mathematics workspace."""

from sympy import (
    Abs,
    Add,
    Derivative,
    DiracDelta,
    Matrix,
    Mul,
    Piecewise,
    Pow,
    S,
    Subs,
    Symbol,
    Tuple,
    acos,
    arg,
    binomial,
    diff,
    factorial,
    sign,
    sqrt,
)

from mathforge.engine.advanced import (
    _complex,
    _constant,
    _integer,
    _paired_values,
    _point_value,
    _values,
)
from mathforge.engine.functions import parse_function
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep, equivalent


def _sum(terms):
    return Add(*terms, evaluate=False)


def _dot(a, b, builder, label="dot"):
    terms = [Mul(u, v, evaluate=False) for u, v in zip(a, b, strict=True)]
    value = sum(u * v for u, v in zip(a, b, strict=True))
    builder.add(
        "dot_product",
        f"Compute {label}",
        "Multiply matching coordinates and add.",
        _sum(terms),
        value,
    )
    return value


def _vectors(request, builder):
    op = request.operation
    parts = request.expression.split(";")
    a = Matrix(_values(parts[0], 6))
    if op in ("vector_norm", "vector_unit"):
        squared = _dot(a, a, builder, "squared norm")
        length = sqrt(squared)
        builder.add(
            "vector_norm",
            "Take the square root",
            "The Euclidean norm is nonnegative.",
            Pow(squared, S.Half, evaluate=False),
            length,
        )
        if op == "vector_norm":
            return length
        value = a / length
        builder.add(
            "unit_vector",
            "Normalize the vector",
            "Divide each coordinate by the nonzero norm.",
            Symbol("u"),
            value,
        )
        return value
    b = Matrix(_values(parts[1], 6))
    if op == "vector_cross":
        values = []
        for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            value = a[j] * b[k] - a[k] * b[j]
            terms = Add(
                Mul(a[j], b[k], evaluate=False), -Mul(a[k], b[j], evaluate=False), evaluate=False
            )
            builder.add(
                "cross_component",
                f"Cross product coordinate {i + 1}",
                "Use the cyclic 2 × 2 determinant.",
                terms,
                value,
            )
            values.append(value)
        result = Matrix(values)
        if result.dot(a) != 0 or result.dot(b) != 0:
            raise UnsupportedStep("Cross product failed its orthogonality check.")
        builder.add(
            "cross_vector",
            "Assemble the cross product",
            "The result is orthogonal to both inputs.",
            Symbol("c"),
            result,
        )
        return result
    dot = _dot(a, b, builder, "A · B")
    if op == "vector_dot":
        return dot
    b2 = _dot(b, b, builder, "B · B")
    if op == "vector_project":
        scale = dot / b2
        value = scale * b
        builder.add(
            "projection_scale",
            "Compute projection coefficient",
            "Divide A · B by B · B.",
            Mul(dot, Pow(b2, -1, evaluate=False), evaluate=False),
            scale,
        )
        builder.add("projection", "Scale B", "The residual is orthogonal to B.", Symbol("p"), value)
        if (a - value).dot(b) != 0:
            raise UnsupportedStep("Projection failed its orthogonality check.")
        return value
    a2 = _dot(a, a, builder, "A · A")
    cosine = dot / sqrt(a2 * b2)
    builder.add(
        "angle_cosine",
        "Compute the cosine of the angle",
        "Divide the dot product by the product of the lengths.",
        Symbol("cos(theta)"),
        cosine,
    )
    value = acos(cosine)
    builder.add(
        "vector_angle",
        "Take inverse cosine",
        "Return the principal angle in radians.",
        acos(cosine, evaluate=False),
        value,
    )
    return value


def _statistics(request, builder):
    values = sorted(_values(request.expression))
    n = len(values)
    mean = sum(values) / n
    builder.add(
        "sort_values",
        "Sort the observations",
        "Sort for median and extrema.",
        Symbol("data"),
        Tuple(*values),
    )
    builder.add(
        "mean",
        "Calculate the mean",
        f"Sum the {n} observations and divide by {n}.",
        Mul(_sum(values), S.One / n, evaluate=False),
        mean,
    )
    middle = (values[(n - 1) // 2], values[n // 2])
    median = sum(middle) / 2
    builder.add(
        "median",
        "Find the median",
        "Use the middle observation for odd n, or average the middle two for even n.",
        Mul(_sum(middle), S.Half, evaluate=False),
        median,
    )
    sample = request.operation == "sample_statistics"
    denominator = n - 1 if sample else n
    squares = [(v - mean) ** 2 for v in values]
    squared_sum = sum(squares)
    builder.add(
        "squared_deviations",
        "Sum squared deviations",
        "Subtract the mean and square each difference.",
        _sum([Pow(Add(v, -mean, evaluate=False), 2, evaluate=False) for v in values]),
        squared_sum,
    )
    variance = squared_sum / denominator
    builder.add(
        "variance",
        "Calculate variance",
        f"Divide by {denominator} ({'sample n − 1' if sample else 'population n'}).",
        Mul(squared_sum, S.One / denominator, evaluate=False),
        variance,
    )
    deviation = sqrt(variance)
    builder.add(
        "standard_deviation",
        "Calculate standard deviation",
        "Take the nonnegative square root.",
        Pow(variance, S.Half, evaluate=False),
        deviation,
    )
    value = Tuple(n, mean, median, variance, deviation, values[0], values[-1])
    builder.add(
        "statistics_result",
        "Collect the statistics",
        "Order: count, mean, median, variance, standard deviation, minimum, maximum.",
        Symbol("S"),
        value,
    )
    return value


def _combinatorics(request, builder):
    op = request.operation
    parts = request.expression.split(",")
    n, k = map(_integer, parts[:2])
    if op in ("combinations", "permutations"):
        denominator = factorial(n - k) * (factorial(k) if op == "combinations" else 1)
        value = factorial(n) / denominator
        factors = [factorial(n - k, evaluate=False)]
        if op == "combinations":
            factors.append(factorial(k, evaluate=False))
        formula = Mul(
            factorial(n, evaluate=False),
            Pow(Mul(*factors, evaluate=False), -1, evaluate=False),
            evaluate=False,
        )
        builder.add(
            "count_formula",
            "Apply the counting formula",
            "Order does not matter." if op == "combinations" else "Order matters.",
            formula,
            value,
        )
        return value
    p = _values(parts[2], 1)[0]
    # Treat the degenerate distributions explicitly, avoiding 0**0.
    if p in (0, 1):
        success = 0 if p == 0 else n
        value = S(int(success <= k if op == "binomial_cdf" else success == k))
        builder.add(
            "degenerate_binomial",
            "Certain outcome",
            f"With p = {p}, the number of successes is always {success}.",
            Symbol("P"),
            value,
        )
        return value
    indices = range(k + 1) if op == "binomial_cdf" else (k,)
    values = []
    for j in indices:
        term = binomial(n, j) * p**j * (1 - p) ** (n - j)
        formula = Mul(
            binomial(n, j, evaluate=False),
            Pow(p, j, evaluate=False),
            Pow(1 - p, n - j, evaluate=False),
            evaluate=False,
        )
        builder.add(
            "binomial_term",
            f"Exactly {j} successes",
            "Choose the successful trials and multiply their probability factors.",
            formula,
            term,
        )
        values.append(term)
    value = sum(values)
    if op == "binomial_cdf":
        builder.add(
            "binomial_sum",
            "Add the probabilities",
            "Sum the mutually exclusive outcomes from zero through k.",
            _sum(values),
            value,
        )
    return value


def _function_steps(request, builder):
    op = request.operation
    x = Symbol(request.variable, real=True)
    normalized = inspect_math_input(
        request.expression, variables=frozenset((request.variable,))
    ).normalized
    parsed = parse_function(normalized, x)
    f = parsed.expression
    builder.check(f)
    if op == "taylor":
        center = _constant(request.point)
        terms = []
        current = f
        for n in range(request.order + 1):
            builder.check(current)
            if current.has(Abs, sign, Piecewise, DiracDelta, Derivative):
                raise UnsupportedStep("A smooth Taylor rule could not be established.")
            d = current.subs(x, center)
            if d.is_real is not True or d.is_finite is not True:
                raise UnsupportedStep(
                    "An ordinary derivative at the center could not be established."
                )
            builder.add(
                "taylor_derivative",
                f"Evaluate derivative order {n}",
                "Evaluate the derivative at the expansion center.",
                Subs(Derivative(f, (x, n), evaluate=False) if n else f, x, center),
                d,
            )
            coefficient = d / factorial(n)
            term = coefficient * (x - center) ** n
            builder.add(
                "taylor_coefficient",
                f"Coefficient of degree {n}",
                f"Evaluate derivative order {n} at the center, then divide by {n}!.",
                Mul(d, Pow(factorial(n, evaluate=False), -1, evaluate=False), evaluate=False),
                coefficient,
            )
            terms.append(term)
            if n < request.order:
                current = diff(current, x)
        value = Add(*terms)
        builder.add(
            "taylor_polynomial",
            "Assemble the Taylor polynomial",
            "Sum the coefficients times the corresponding powers of x minus the center.",
            _sum(terms),
            value,
        )
        return value
    lo, hi = _integer(request.lower), _integer(request.upper)
    values = []
    for i in range(lo, hi + 1):
        value = _point_value(parsed, x, S(i))
        builder.add(
            "sequence_term",
            f"Index {i}",
            f"Substitute {x} = {i} in the original rule.",
            Subs(f, x, S(i)),
            value,
        )
        values.append(value)
    if op == "sequence":
        return Tuple(*values)
    value = sum(values)
    builder.add(
        "finite_sum",
        "Add the sequence terms",
        "Sum only the indicated finite index range.",
        _sum(values),
        value,
    )
    return value


def _interpolate(request, builder):
    xs, ys = _paired_values(request.expression, 10)
    x = Symbol("x", real=True)
    terms = []
    for i, (a, b) in enumerate(zip(xs, ys, strict=True)):
        basis = Mul(*((x - c) / (a - c) for j, c in enumerate(xs) if j != i))
        term = b * basis
        builder.add(
            "lagrange_term",
            f"Lagrange term {i + 1}",
            "Multiply the Lagrange basis (one at its node, zero at the others) by its y value.",
            Symbol(f"T_{i + 1}"),
            term,
        )
        terms.append(term)
    value = Add(*terms).expand()
    if any(value.subs(x, a) != b for a, b in zip(xs, ys, strict=True)):
        raise UnsupportedStep("Interpolation failed point verification.")
    builder.add(
        "interpolation",
        "Sum and expand the terms",
        "The polynomial passes through every input point.",
        _sum(terms),
        value,
    )
    return value


def _regression(request, builder):
    xs, ys = _paired_values(request.expression)
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    builder.add(
        "regression_mean_x",
        "Mean of x",
        "Add the x values and divide by their count.",
        Mul(_sum(xs), S.One / n, evaluate=False),
        mx,
    )
    builder.add(
        "regression_mean_y",
        "Mean of y",
        "Add the y values and divide by their count.",
        Mul(_sum(ys), S.One / n, evaluate=False),
        my,
    )
    xx = sum((x - mx) ** 2 for x in xs)
    yy = sum((y - my) ** 2 for y in ys)
    xy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    builder.add(
        "regression_xx",
        "Variation in x",
        "Sum the squared x deviations from their mean.",
        _sum([Pow(Add(x, -mx, evaluate=False), 2, evaluate=False) for x in xs]),
        xx,
    )
    builder.add(
        "regression_xy",
        "Joint variation",
        "Sum each product of paired deviations.",
        _sum(
            [
                Mul(Add(x, -mx, evaluate=False), Add(y, -my, evaluate=False), evaluate=False)
                for x, y in zip(xs, ys, strict=True)
            ]
        ),
        xy,
    )
    slope = xy / xx
    intercept = my - slope * mx
    builder.add(
        "regression_slope",
        "Calculate the slope",
        "Divide joint variation by x variation.",
        Mul(xy, Pow(xx, -1, evaluate=False), evaluate=False),
        slope,
    )
    builder.add(
        "regression_intercept",
        "Calculate the intercept",
        "Subtract slope times mean x from mean y.",
        Add(my, -slope * mx, evaluate=False),
        intercept,
    )
    if yy == 0:
        builder.add(
            "regression_r2_undefined",
            "R² is undefined",
            "All y values are equal, so total y variation is zero.",
            Symbol("S_yy"),
            S.Zero,
        )
        r2 = S.NaN
    else:
        builder.add(
            "regression_yy",
            "Variation in y",
            "Sum the squared y deviations from their mean.",
            _sum([Pow(Add(y, -my, evaluate=False), 2, evaluate=False) for y in ys]),
            yy,
        )
        r2 = xy**2 / (xx * yy)
        builder.add(
            "regression_r2",
            "Calculate R²",
            "Divide squared joint variation by the product of the variations.",
            Mul(Pow(xy, 2, evaluate=False), Pow(xx * yy, -1, evaluate=False), evaluate=False),
            r2,
        )
    return Tuple(slope, intercept, r2)


def explain_advanced(request, exact, note):
    builder = Builder()
    try:
        op = request.operation
        if op.startswith("vector_"):
            value = _vectors(request, builder)
        elif op in ("statistics", "sample_statistics"):
            value = _statistics(request, builder)
        elif op == "linear_regression":
            value = _regression(request, builder)
        elif op in ("combinations", "permutations", "binomial_pmf", "binomial_cdf"):
            value = _combinatorics(request, builder)
        elif op in ("taylor", "sequence", "summation"):
            value = _function_steps(request, builder)
        elif op == "polynomial_interpolation":
            value = _interpolate(request, builder)
        elif op in ("complex_conjugate", "complex_polar"):
            z = _complex(request.expression)
            a, b = z.as_real_imag()
            if op == "complex_conjugate":
                value = z.conjugate()
                builder.add(
                    "conjugate",
                    "Negate the imaginary part",
                    f"Keep real part {a} and change imaginary part {b} to {-b}.",
                    Symbol("conjugate"),
                    value,
                )
            else:
                radius = sqrt(a * a + b * b)
                builder.add(
                    "complex_magnitude",
                    "Calculate magnitude",
                    "Use the Euclidean length.",
                    Pow(Add(a * a, b * b, evaluate=False), S.Half, evaluate=False),
                    radius,
                )
                angle = arg(z)
                builder.add(
                    "complex_argument",
                    "Find the principal argument",
                    "Use both coordinates to select the correct quadrant, in radians.",
                    Symbol("theta"),
                    angle,
                )
                value = Tuple(radius, angle)
        else:
            raise UnsupportedStep("No verified explanation adapter for this operation.")
        if value != exact and not (
            op in ("taylor", "polynomial_interpolation") and equivalent(value, exact)
        ):
            raise UnsupportedStep("The derivation differs from the calculation.")
        return Derivation("complete", tuple(builder.steps), "Exact result checked. " + note[:980])
    except (ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
