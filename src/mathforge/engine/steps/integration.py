"""Translate supported SymPy manual integration rules into checked steps."""

from sympy import Abs, Derivative, Dummy, Integral, S, Symbol, apart, diff, log
from sympy.integrals.manualintegrate import integral_steps

from mathforge.engine.steps.models import MAX_STEPS, Builder, UnsupportedStep, equivalent

_ELEMENTARY = {
    "ConstantRule": "Constant rule",
    "PowerRule": "Power rule",
    "ReciprocalRule": "Logarithmic rule",
    "ExpRule": "Exponential rule",
    "SinRule": "Sine rule",
    "CosRule": "Cosine rule",
    "ArctanRule": "Inverse tangent rule",
    "SinhRule": "Hyperbolic sine rule",
    "CoshRule": "Hyperbolic cosine rule",
}


def primitive_derivative(value, x):
    """Differentiate real log|g| on open intervals where g is real and nonzero."""

    def is_real_log_abs(term):
        return (
            term.func == log and term.args[0].func == Abs and (term.args[0].args[0].is_real is True)
        )

    real_x = x if x.is_real is True else Dummy(x.name, real=True)
    value = value.xreplace({x: real_x})
    formal = value.replace(is_real_log_abs, lambda term: log(term.args[0].args[0]))
    return diff(formal, real_x).xreplace({real_x: x})


def primitive(expr, x, builder):
    builder.check(expr)
    n, d = expr.as_numer_denom()
    if d.has(x) and n.is_polynomial(x) and d.is_polynomial(x):
        # Keep the existing manual-rule path for simple reciprocals.
        rewritten = apart(expr, x)
        if rewritten.is_Add and rewritten != expr and equivalent(expr, rewritten):
            builder.check(rewritten)
            trial = Builder()
            try:
                trial.add(
                    "partial_fractions",
                    "Partial fraction decomposition",
                    "Decompose the rational function into simpler terms. "
                    "The equality holds wherever the original denominator is nonzero.",
                    Integral(expr, x),
                    Integral(rewritten, x),
                )
                value = _walk(integral_steps(rewritten, x), trial)
                if equivalent(primitive_derivative(value, x), expr):
                    if len(builder.steps) + len(trial.steps) <= MAX_STEPS:
                        builder.steps.extend(trial.steps)
                        return value
            except UnsupportedStep:
                pass
    return _walk(integral_steps(expr, x), builder)


def _walk(rule, builder, depth=0):
    f, x = rule.integrand, rule.variable
    builder.check(f, depth)
    name = type(rule).__name__
    integral = Integral(f, x)
    if name == "AlternativeRule":
        # Choose one fully supported, verified branch. Never show failed attempts.
        for alternative in sorted(
            rule.alternatives[:6], key=lambda item: type(item).__name__ != "RewriteRule"
        ):
            trial = Builder()
            try:
                value = _walk(alternative, trial, depth)
            except UnsupportedStep:
                continue
            if len(builder.steps) + len(trial.steps) <= MAX_STEPS:
                builder.steps.extend(trial.steps)
                return value
        raise UnsupportedStep("No supported integration strategy could be verified.")
    if name in _ELEMENTARY:
        value = rule.eval()
        if name == "ReciprocalRule":
            # Real logarithmic primitive on each nonzero interval.
            value = log(Abs(rule.base))
        builder.add(
            name,
            _ELEMENTARY[name],
            "Use log|g| on real intervals where g is nonzero."
            if name == "ReciprocalRule"
            else "Apply the elementary antiderivative rule.",
            integral,
            value,
            depth,
        )
    elif name == "AddRule":
        builder.add(
            name,
            "Sum rule",
            "Integrate each term separately.",
            integral,
            sum(Integral(s.integrand, x) for s in rule.substeps),
            depth,
        )
        value = sum(_walk(s, builder, depth + 1) for s in rule.substeps)
    elif name == "ConstantTimesRule":
        builder.add(
            name,
            "Constant multiple rule",
            "Move the constant outside the integral.",
            integral,
            rule.constant * Integral(rule.other, x),
            depth,
        )
        value = rule.constant * _walk(rule.substep, builder, depth + 1)
    elif name == "RewriteRule":
        if not equivalent(f, rule.rewritten):
            raise UnsupportedStep("The integration rewrite could not be verified.")
        builder.add(
            name,
            "Rewrite the integrand",
            "Use an equivalent integrand.",
            integral,
            Integral(rule.rewritten, x),
            depth,
        )
        value = _walk(rule.substep, builder, depth + 1)
    elif name == "URule":
        u, g = rule.u_var, rule.u_func
        if not equivalent(rule.substep.integrand.subs(u, g) * diff(g, x), f):
            raise UnsupportedStep("The substitution could not be verified.")
        builder.add(
            "substitution", "Substitution", "Choose a new integration variable.", u, g, depth
        )
        builder.add(
            "differential",
            "Differentiate the substitution",
            "Calculate the derivative of the chosen substitution.",
            Derivative(g, x, evaluate=False),
            diff(g, x),
            depth,
        )
        builder.add(
            "substitute_integral",
            "Transform the integral",
            f"Since d{u}/d{x} = {diff(g, x)}, transform the integrand and differential.",
            integral,
            Integral(rule.substep.integrand, u),
            depth,
        )
        inner = _walk(rule.substep, builder, depth + 1)
        value = inner.subs(u, g)
        builder.add(
            "back_substitution",
            "Substitute back",
            "Replace the temporary variable.",
            integral,
            value,
            depth,
        )
    elif name == "CyclicPartsRule":
        coefficient = rule.coefficient
        if coefficient.has(x) or (1 - coefficient).is_zero is not False:
            raise UnsupportedStep("The cyclic integral coefficient cannot be safely isolated.")
        current = f
        total = S.Zero
        sign = S.One
        for index, part in enumerate(rule.parts_rules, 1):
            u, dv = part.u, part.dv
            if not equivalent(u * dv, current):
                raise UnsupportedStep("A cyclic integration by parts factor could not be verified.")
            builder.add(
                "cyclic_choose_u",
                f"Choose factors for pass {index}",
                f"Take dv = ({dv}) d{x}; the next step finds its antiderivative.",
                Symbol("u"),
                u,
                depth,
            )
            v = _walk(part.v_step, builder, depth + 1)
            du = diff(u, x)
            builder.add(
                "cyclic_du",
                "Differentiate the chosen factor",
                "Differentiate u to obtain du/dx.",
                Derivative(u, x, evaluate=False),
                du,
                depth + 1,
            )
            remainder = v * du
            builder.add(
                "cyclic_parts",
                f"Integration by parts, pass {index}",
                f"Choose u = {u} and dv = ({dv}) d{x}; differentiate u and integrate dv.",
                Integral(current, x),
                u * v - Integral(remainder, x),
                depth,
            )
            total += sign * u * v
            current = remainder
            sign = -sign
        if not equivalent(sign * current, coefficient * f):
            raise UnsupportedStep("The recurring integral could not be verified.")
        builder.add(
            "cyclic_identity",
            "Recognize the original integral",
            "The remaining integral is a constant multiple of the original integral.",
            integral,
            total + coefficient * integral,
            depth,
        )
        value = total / (1 - coefficient)
        builder.add(
            "cyclic_solve",
            "Solve for the integral",
            "Move the recurring integral to the left and divide by its nonzero coefficient.",
            integral,
            value,
            depth,
        )
    elif name == "PartsRule":
        u, dv = rule.u, rule.dv
        if not equivalent(u * dv, f):
            raise UnsupportedStep("The integration by parts factors could not be verified.")
        builder.add(
            "parts_u",
            "Integration by parts",
            "Choose the factor to differentiate.",
            Symbol("u"),
            u,
            depth,
        )
        builder.add(
            "parts_dv",
            "Choose dv",
            "The remaining factor is integrated to obtain v.",
            Symbol("dv"),
            dv,
            depth,
        )
        v = _walk(rule.v_step, builder, depth + 1)
        builder.add(
            "parts_du",
            "Differentiate u",
            "Calculate the derivative of the first factor.",
            Derivative(u, x, evaluate=False),
            diff(u, x),
            depth,
        )
        if not equivalent(rule.second_step.integrand, v * diff(u, x)):
            raise UnsupportedStep("The remaining parts integral could not be verified.")
        builder.add(
            "parts",
            "Apply integration by parts",
            "Use integral u dv = uv - integral v du.",
            integral,
            u * v - Integral(v * diff(u, x), x),
            depth,
        )
        value = u * v - _walk(rule.second_step, builder, depth + 1)
    else:
        raise UnsupportedStep(f"No supported explanation for {name}.")
    builder.check(value, depth)
    if value.has(Integral) or not equivalent(primitive_derivative(value, x), f):
        raise UnsupportedStep("The antiderivative could not be verified symbolically.")
    if name not in _ELEMENTARY:
        builder.add(
            "combine_integral",
            "Combine antiderivatives",
            "Substitute the evaluated integrals.",
            integral,
            value,
            depth,
        )
    return value
