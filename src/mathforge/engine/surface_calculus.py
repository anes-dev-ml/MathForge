"""Symbolic derivatives on explicit real surfaces, with conservative smoothness guards."""

from dataclasses import dataclass

from sympy import Abs, Derivative, DiracDelta, Poly, Rational, Symbol, diff, sign

from mathforge.engine.functions import parse_function
from mathforge.engine.graphing import MAX_X, MAX_Y
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression
from mathforge.engine.surfaces import normalize_surface, validate_surface_parameters


@dataclass(frozen=True, slots=True)
class SurfaceDifferential:
    x: float
    y: float
    z: float
    dx: float
    dy: float


@dataclass(frozen=True, slots=True)
class SurfaceCalculus:
    text: str
    differential: SurfaceDifferential
    note: str


def validate_surface_point(point):
    if (
        not isinstance(point, tuple | list)
        or len(point) != 2
        or any(type(value) not in (int, float) or not -MAX_X <= value <= MAX_X for value in point)
    ):
        raise InvalidExpression("Choose finite X/Y coordinates within ±10000.")
    return tuple(float(value) for value in point)


def _smooth_at(parsed, at):
    # Every original primitive must be smooth on an open neighborhood.
    # A nonnegative guard at zero is intentionally not certified, even if
    # algebraic cancellation makes the final expression look differentiable.
    for expression, kind in parsed.conditions:
        value = expression.subs(at)
        good = value.is_nonzero if kind == "nonzero" else value.is_positive
        if good is not True or value.is_real is not True or value.is_finite is not True:
            return False
    for expression in (*parsed.guards, parsed.expression):
        value = expression.subs(at)
        if value.is_real is not True or value.is_finite is not True:
            return False
    return True


def _finite(value):
    if value.is_real is not True or value.is_finite is not True:
        raise UndefinedExpression("A derivative is not a finite real value at this point.")
    numeric = float(value)
    if not -MAX_Y <= numeric <= MAX_Y:
        raise CalculationLimit("Point or slope exceeds the numerical overlay range.")
    return numeric


def _classification(dx, dy, xx, xy, yy):
    if dx.is_zero is False or dy.is_zero is False:
        return "Not stationary"
    if dx.is_zero is not True or dy.is_zero is not True:
        return "Stationarity inconclusive"
    determinant = xx * yy - xy**2
    if determinant.is_negative is True:
        return "Saddle point"
    if determinant.is_positive is True:
        if xx.is_positive is True:
            return "Strict local minimum"
        if xx.is_negative is True:
            return "Strict local maximum"
    return "Stationary point; Hessian test inconclusive"


def evaluate_surface_calculus(expression, point, parameters):
    x0, y0 = validate_surface_point(point)
    x, y = Symbol("x", real=True), Symbol("y", real=True)
    bindings = {"x": x, "y": y}
    bindings.update(
        zip("abc", (Rational(v, 10) for v in validate_surface_parameters(parameters)), strict=True)
    )
    parsed = parse_function(normalize_surface(expression), bindings, smooth=True)
    at = {x: Rational(str(x0)), y: Rational(str(y0))}
    if not _smooth_at(parsed, at):
        raise UndefinedExpression(
            "Original domain or smoothness is not established at this point. "
            "Choose an interior smooth point away from poles, cusps and root boundaries."
        )
    f = parsed.expression
    fx, fy = diff(f, x), diff(f, y)
    fxx, fxy, fyy = diff(fx, x), diff(fx, y), diff(fy, y)
    formulas = (fx, fy, fxx, fxy, fyy)
    if any(t.count_ops() > 512 or t.has(Derivative, DiracDelta) for t in formulas):
        raise CalculationLimit("Derivatives exceed the supported symbolic complexity.")
    z = f.subs(at)
    dx, dy, xx, xy, yy = (t.subs(at) for t in formulas)
    if any(
        t.has(Derivative, DiracDelta, sign, Abs) or t.is_real is not True or t.is_finite is not True
        for t in (dx, dy, xx, xy, yy)
    ):
        raise UndefinedExpression("Unable to establish ordinary real derivatives at this point.")
    data = SurfaceDifferential(x0, y0, _finite(z), _finite(dx), _finite(dy))
    classification = _classification(dx, dy, xx, xy, yy)
    text = (
        f"∂f/∂x = {fx}\n∂f/∂y = {fy}\n"
        f"At ({at[x]}, {at[y]}): z = {z}\n"
        f"Gradient: ({dx}, {dy})\n"
        f"Hessian: [[{xx}, {xy}], [{xy}, {yy}]]\n"
        f"det(H) = {xx * yy - xy**2}\n"
        f"Tangent: z = {z} + ({dx})(x - ({at[x]})) + ({dy})(y - ({at[y]}))\n"
        f"Normal: ({-dx}, {-dy}, 1)\n"
        f"Classification: {classification}"
    )
    # A unique critical point can be solved without a general symbolic root
    # search for quadratic polynomials. Check original domain at the candidate.
    if f.is_polynomial(x, y) and Poly(f, x, y).total_degree() <= 2:
        determinant = xx * yy - xy**2
        if determinant.is_zero is False:
            p = at[x] + (xy * dy - yy * dx) / determinant
            q = at[y] + (xy * dx - xx * dy) / determinant
            if _smooth_at(parsed, {x: p, y: q}):
                text += f"\nUnique stationary candidate of quadratic: ({p}, {q})"
        else:
            text += "\nSingular quadratic Hessian; no unique stationary candidate established."
    return SurfaceCalculus(
        text,
        data,
        "Symbolic derivatives with fixed parameter values. "
        "Hessian classification applies at the chosen smooth point; overlay is numerical.",
    )
