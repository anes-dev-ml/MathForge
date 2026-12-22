"""Restricted real-function grammar for the calculus workspace."""

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from sympy import (
    Abs,
    E,
    Expr,
    FiniteSet,
    Rational,
    S,
    Symbol,
    acos,
    asin,
    atan,
    cos,
    cosh,
    exp,
    log,
    oo,
    pi,
    sin,
    sinh,
    solveset,
    sqrt,
    tan,
    tanh,
)
from sympy.calculus.util import continuous_domain
from sympy.solvers.inequalities import solve_univariate_inequality

from mathforge.engine.parsing import (
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    check_depth,
    parse_expression,
    read_literal,
)

VARIABLES = ("x", "t", "y", "z", "a", "b", "c", "n", "k")
_FUNCTIONS = {
    "sin": sin,
    "cos": cos,
    "tan": tan,
    "asin": asin,
    "acos": acos,
    "atan": atan,
    "exp": exp,
    "log": log,
    "ln": log,
    "sqrt": sqrt,
    "abs": Abs,
    "sinh": sinh,
    "cosh": cosh,
    "tanh": tanh,
}
_CONSTANTS = {"e": E, "pi": pi}


@dataclass(frozen=True, slots=True)
class ParsedFunction:
    expression: Expr
    guards: tuple[Expr, ...]
    conditions: tuple[tuple[Expr, str], ...] = ()


def parse_function(
    source: str,
    variable: Symbol | Mapping[str, Expr] | None,
    *,
    infinity: bool = False,
    smooth: bool = False,
    numeric_functions: Mapping[str, Callable[[Expr], Expr]] | None = None,
) -> ParsedFunction:
    """Construct SymPy expressions explicitly; preserve domain-sensitive subexpressions."""
    tree, normalized = parse_expression(source, symbolic=True)
    guards: list[Expr] = []
    conditions: list[tuple[Expr, str]] = []
    if numeric_functions is not None and (variable is not None or infinity or smooth):
        raise InvalidExpression("Custom functions are restricted to numeric expressions.")
    result = _evaluate(
        tree, normalized, variable, infinity, guards, conditions, 0, smooth, numeric_functions
    )
    return ParsedFunction(result, tuple(guards), tuple(conditions))


def real_continuous_domain(parsed: ParsedFunction, variable: Symbol, base_domain=S.Reals):
    """Intersect continuity sets for the expression and original domain guards."""
    domain = base_domain
    # Identical symbolic guards have identical continuity sets. Avoid expensive
    # repeated periodic-set intersections, especially for standalone tan(x).
    for expression in dict.fromkeys((*parsed.guards, parsed.expression)):
        if domain.is_empty is True:
            return S.EmptySet
        allowed = continuous_domain(expression, variable, base_domain)
        if allowed == base_domain or allowed == domain:
            continue
        domain = allowed if domain == base_domain else domain.intersect(allowed)
    return domain


def real_continuous_on_interval(parsed: ParsedFunction, variable: Symbol, interval) -> bool:
    """Check both continuity and original real-domain conditions, before simplification."""
    if isinstance(interval, FiniteSet):
        for point in interval:
            for expr, kind in parsed.conditions:
                val = expr.subs(variable, point)
                valid = (
                    val.is_positive
                    if kind == "positive"
                    else val.is_nonnegative
                    if kind == "nonnegative"
                    else val.is_nonzero
                )
                if valid is not True:
                    return False
            result = parsed.expression.subs(variable, point)
            if result.is_real is not True or result.is_finite is not True:
                return False
        return True
    try:
        if interval.is_subset(real_continuous_domain(parsed, variable, interval)) is not True:
            return False
        for expr, kind in parsed.conditions:
            if kind == "nonzero":
                if solveset(expr, variable, domain=interval).is_empty is not True:
                    return False
            else:
                relation = expr > 0 if kind == "positive" else expr >= 0
                allowed = solve_univariate_inequality(
                    relation, variable, relational=False, domain=interval
                )
                if interval.is_subset(allowed) is not True:
                    return False
        return True
    except (NotImplementedError, ValueError, TypeError):
        return False


def _evaluate(
    node: ast.expr,
    source: str,
    variable: Symbol | Mapping[str, Expr] | None,
    infinity: bool,
    guards: list[Expr],
    conditions: list[tuple[Expr, str]],
    depth: int,
    smooth: bool = False,
    numeric_functions: Mapping[str, Callable[[Expr], Expr]] | None = None,
) -> Expr:
    check_depth(depth)

    def child(item: ast.expr) -> Expr:
        return _evaluate(
            item,
            source,
            variable,
            infinity,
            guards,
            conditions,
            depth + 1,
            smooth,
            numeric_functions,
        )

    if isinstance(node, ast.Constant):
        result = read_literal(node, source)
    elif isinstance(node, ast.Name):
        if isinstance(variable, Mapping) and node.id in variable:
            result = variable[node.id]
        elif isinstance(variable, Symbol) and node.id == variable.name:
            result = variable
        elif node.id in _CONSTANTS:
            result = _CONSTANTS[node.id]
        elif infinity and node.id == "oo":
            result = oo
        else:
            raise InvalidExpression(
                f"Unknown name: {node.id}. Select the variable and use supported functions."
            )
    elif isinstance(node, ast.Call):
        functions = _FUNCTIONS if numeric_functions is None else numeric_functions
        if (
            not isinstance(node.func, ast.Name)
            or node.func.id not in functions
            or len(node.args) != 1
            or node.keywords
        ):
            raise InvalidExpression("Use a supported function with one argument.")
        argument = child(node.args[0])
        name = node.func.id
        if numeric_functions is None:
            if name in ("log", "ln"):
                conditions.append((argument, "positive"))
            elif name == "sqrt":
                conditions.append((argument, "nonnegative"))
            elif name in ("asin", "acos"):
                conditions.extend(((1 - argument, "nonnegative"), (1 + argument, "nonnegative")))
            elif name == "tan":
                conditions.append((cos(argument), "nonzero"))
            elif name == "abs" and smooth:
                conditions.append((argument, "nonzero"))
        result = functions[name](argument)
        # Check the function before subsequent operations can cancel its restrictions.
        guards.append(result)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        value = child(node.operand)
        result = value if isinstance(node.op, ast.UAdd) else -value
    elif isinstance(node, ast.BinOp) and isinstance(
        node.op, ast.Add | ast.Sub | ast.Mult | ast.Div | ast.Pow
    ):
        left, right = child(node.left), child(node.right)
        match node.op:
            case ast.Add():
                result = left + right
            case ast.Sub():
                result = left - right
            case ast.Mult():
                result = left * right
            case ast.Div():
                if right.is_zero:
                    raise UndefinedExpression("Division by zero is undefined.")
                guards.append(1 / right)
                conditions.append((right, "nonzero"))
                result = left / right
            case ast.Pow():
                if right.is_number:
                    if not isinstance(right, Rational):
                        raise InvalidExpression("Numeric powers must have rational exponents.")
                    if abs(right) > 128 or right.q > 128:
                        raise CalculationLimit("Power exponent or root degree exceeds the limit.")
                    if left.is_zero and right <= 0:
                        raise UndefinedExpression("Zero to a zero or negative power is undefined.")
                    if isinstance(left, Rational):
                        bits = max(abs(int(left.p)).bit_length(), int(left.q).bit_length())
                        if bits * abs(int(right.p)) > 4096:
                            raise CalculationLimit("Power exceeds the exact size limit.")
                    if smooth and right == 0:
                        conditions.append((left, "nonzero"))
                    if right < 0:
                        guards.append(1 / left)
                        conditions.append((left, "nonzero"))
                    if right.q != 1:
                        # SymPy's principal non-integer power may be complex on
                        # negative bases. Keep a conservative real-base guard.
                        guards.append(sqrt(left) if right > 0 else 1 / sqrt(left))
                        conditions.append((left, "nonnegative" if right > 0 else "positive"))
                        if left.is_negative is True:
                            raise UndefinedExpression(
                                "Fractional powers require a nonnegative real base."
                            )
                else:
                    if smooth:
                        raise InvalidExpression("Surface powers require constant exponents.")
                    # General real variable powers require a positive base.
                    if left.is_nonpositive is True:
                        raise UndefinedExpression("Variable powers require a positive real base.")
                    guards.append(log(left))
                    conditions.append((left, "positive"))
                result = left**right
                guards.append(result)
    else:
        raise InvalidExpression("Use explicit multiplication and supported mathematical functions.")

    if result.has(S.NaN, S.ComplexInfinity):
        raise UndefinedExpression("Expression is undefined.")
    if result in (oo, -oo):
        if not infinity:
            raise UndefinedExpression("Infinite values are only allowed as limit targets.")
    elif result.is_real is False:
        raise UndefinedExpression("Expression is not real-valued.")
    if isinstance(result, Rational):
        if max(abs(int(result.p)).bit_length(), int(result.q).bit_length()) > 4096:
            raise CalculationLimit("Exact number exceeds the size limit.")
    if result.count_ops() > 256:
        raise CalculationLimit("Expression exceeds the symbolic complexity limit.")
    return result
