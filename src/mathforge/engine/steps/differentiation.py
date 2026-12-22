"""Recursively apply calculus rules, checking each local derivative."""

from sympy import (
    Add,
    Derivative,
    Mul,
    Pow,
    S,
    acos,
    asin,
    atan,
    cos,
    cosh,
    diff,
    exp,
    log,
    sin,
    sinh,
    tan,
    tanh,
)

from mathforge.engine.steps.models import UnsupportedStep, equivalent

_FUNCTIONS = {
    sin: lambda u: cos(u),
    cos: lambda u: -sin(u),
    tan: lambda u: 1 / cos(u) ** 2,
    exp: lambda u: exp(u),
    log: lambda u: 1 / u,
    asin: lambda u: 1 / (1 - u**2) ** S.Half,
    acos: lambda u: -1 / (1 - u**2) ** S.Half,
    atan: lambda u: 1 / (1 + u**2),
    sinh: lambda u: cosh(u),
    cosh: lambda u: sinh(u),
    tanh: lambda u: 1 / cosh(u) ** 2,
}


def differentiate(expr, x, builder, depth=0):
    builder.check(expr, depth)
    d = lambda arg: Derivative(arg, x, evaluate=False)  # noqa: E731
    children = ()
    if not expr.has(x):
        rule, title, reason, formal = (
            "constant",
            "Constant rule",
            "A constant has zero derivative.",
            S.Zero,
        )
        result = S.Zero
    elif expr == x:
        rule, title, reason, formal = (
            "variable",
            "Variable rule",
            "The derivative of the variable is one.",
            S.One,
        )
        result = S.One
    elif expr.is_Add:
        children = expr.args
        rule, title, reason = "sum", "Sum rule", "Differentiate each term separately."
        formal = Add(*(d(a) for a in children))
        result = Add(*(diff(a, x) for a in children))
    elif expr.is_Mul:
        coefficient, dependent = expr.as_independent(x, as_Add=False)
        n, den = expr.as_numer_denom()
        if den.has(x) and n.has(x):
            children = (n, den)
            rule, title = "quotient", "Quotient rule"
            reason = "Differentiate numerator and denominator, keeping the denominator squared."
            formal = (d(n) * den - n * d(den)) / den**2
            result = (diff(n, x) * den - n * diff(den, x)) / den**2
        elif coefficient != 1:
            children = (dependent,)
            rule, title, reason = (
                "constant_multiple",
                "Constant multiple rule",
                "Keep the constant factor outside.",
            )
            formal, result = coefficient * d(dependent), coefficient * diff(dependent, x)
        else:
            children = expr.args
            rule, title, reason = (
                "product",
                "Product rule",
                "Differentiate one factor at a time and sum the terms.",
            )
            formal = Add(
                *(d(a) * Mul(*children[:i], *children[i + 1 :]) for i, a in enumerate(children))
            )
            result = formal.doit()
    elif expr.is_Pow:
        base, power = expr.args
        if not power.has(x):
            children = (base,) if base != x else ()
            rule, title = "power", "Power rule" if base == x else "Power and chain rules"
            reason = "Multiply by the exponent, reduce it by one, and differentiate the base."
            factor = power * Pow(base, power - 1)
            formal = factor if base == x else factor * d(base)
            result = factor * diff(base, x)
        elif not base.has(x) and base.is_positive is True:
            children = (power,) if power != x else ()
            rule, title, reason = (
                "exponential",
                "Exponential rule",
                "Multiply by the logarithm of the base and the derivative of the exponent.",
            )
            formal = expr * log(base) * (d(power) if power != x else 1)
            result = expr * log(base) * diff(power, x)
        elif base.is_positive is True:
            children = (base, power)
            rule, title = "logarithmic_power", "Logarithmic differentiation"
            reason = (
                "The base is positive. Write the power as exp(exponent * log(base)), "
                "then apply the chain and product rules."
            )
            formal = expr * (d(power) * log(base) + power * d(base) / base)
            result = expr * (diff(power, x) * log(base) + power * diff(base, x) / base)
            builder.add(
                "logarithmic_rewrite",
                "Rewrite the positive-base power",
                "A positive real base permits the real logarithm.",
                expr,
                exp(power * log(base), evaluate=False),
                depth,
            )
        else:
            raise UnsupportedStep("Variable powers require a provably positive real base.")
    elif expr.func in _FUNCTIONS:
        arg = expr.args[0]
        children = (arg,) if arg != x else ()
        rule, title = "chain", "Chain rule" if arg != x else "Elementary derivative"
        reason = "Differentiate the outer function and multiply by the inner derivative."
        outer = _FUNCTIONS[expr.func](arg)
        formal = outer * d(arg) if arg != x else outer
        result = outer * diff(arg, x)
    else:
        raise UnsupportedStep(f"No supported derivative rule for {expr.func.__name__}.")
    if not equivalent(result, diff(expr, x)):
        raise UnsupportedStep("A derivative rule could not be verified symbolically.")
    builder.add(rule, title, reason, d(expr), formal, depth)
    for child in children:
        differentiate(child, x, builder, depth + 1)
    if formal != result:
        builder.add(
            "combine",
            "Combine derivatives",
            "Substitute the computed derivatives.",
            d(expr),
            result,
            depth,
        )
    return result
