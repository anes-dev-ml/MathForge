"""Exact polynomial and rational equations, and rational-coefficient linear systems."""

from enum import StrEnum

from sympy import Complement, FiniteSet, Poly, S, Symbol, linsolve
from sympy.core.basic import Basic

from mathforge.engine.algebra import (
    ALLOWED_SYMBOLS,
    MAX_VARIABLES,
    _bounded,
    parse_polynomial,
    parse_rational,
)
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import MAX_INPUT_LENGTH, CalculationLimit, InvalidExpression


class EquationOperation(StrEnum):
    SOLVE = "solve"
    LINEAR_SYSTEM = "linear_system"
    SOLVE_RATIONAL = "solve_rational"


def _variables(source: str) -> tuple[Symbol, ...]:
    names = [name.strip() for name in source.split(",")]
    if any(name not in ALLOWED_SYMBOLS for name in names) or len(set(names)) != len(names):
        raise InvalidExpression("Declare distinct variables from a, b, c, t, x, y, z.")
    if len(names) > MAX_VARIABLES:
        raise CalculationLimit("Declare at most three variables.")
    return tuple(Symbol(name) for name in names)


def normalize_equation(source: str, variables: frozenset[str]) -> tuple[str, str]:
    """Normalize each side using the same restricted equation input grammar."""
    parts = source.split("=")
    if len(parts) > 2 or any(not part.strip() for part in parts):
        raise InvalidExpression("Use one equals sign per equation, or an expression equal to zero.")
    sides = [
        inspect_math_input(
            side, variables=variables, functions=frozenset(), constants=frozenset()
        ).normalized
        for side in parts
    ]
    return sides[0], sides[1] if len(sides) == 2 else "0"


def _equation(source: str, symbols: tuple[Symbol, ...]) -> Poly:
    left, right = normalize_equation(source, frozenset(map(str, symbols)))
    return _bounded(parse_polynomial(left, symbols) - parse_polynomial(right, symbols))


def _roots(poly: Poly, domain: str) -> FiniteSet:
    if poly.total_degree() == 0:
        return S.EmptySet
    poly = poly.sqf_part()
    return FiniteSet(*(poly.real_roots() if domain == "real" else poly.all_roots()))


def _solve_rational(source: str, symbols: tuple[Symbol, ...], domain: str):
    left, right = normalize_equation(source, frozenset(map(str, symbols)))
    # Parse the full difference so all original guards survive cancellation.
    difference, guards = parse_rational(f"({left})-({right})", symbols)
    numerator = difference.numerator
    universe = S.Reals if domain == "real" else S.Complexes
    restrictions = (
        " Restrictions: " + "; ".join(f"({guard.as_expr()}) != 0" for guard in guards) + "."
        if guards
        else ""
    )
    if numerator.is_zero:
        excluded = S.EmptySet
        for guard in guards:
            excluded = excluded.union(_roots(guard, domain))
        return Complement(universe, excluded), (
            f"Identity on its original {domain} domain; excluded denominator and power zeros "
            "are removed from the solution set." + restrictions
        )
    # Remove common factors exactly instead of testing approximate roots.
    candidate = numerator.sqf_part()
    for guard in guards:
        candidate = candidate.exquo(candidate.gcd(guard))
    result = _roots(candidate, domain)
    note = (
        f"No {domain} solutions."
        if result == S.EmptySet
        else f"Exact {domain} solutions for {symbols[0]}."
    )
    return (
        result,
        note + " Original nonzero restrictions checked by exact polynomial GCD." + restrictions,
    )


def solve_equations(
    expression: str, operation: EquationOperation, variables: str, domain: str
) -> tuple[Basic, str]:
    """Return an exact solution set and an interpretation note."""
    if domain not in ("real", "complex"):
        raise InvalidExpression("Choose the real or complex domain.")
    if len(expression) > MAX_INPUT_LENGTH:
        raise CalculationLimit("Equation input exceeds 512 total characters.")
    symbols = _variables(variables)
    lines = [line.strip() for line in expression.splitlines() if line.strip()]
    if not lines:
        raise InvalidExpression("Enter at least one equation.")
    universe = S.Reals if domain == "real" else S.Complexes
    if operation in (EquationOperation.SOLVE, EquationOperation.SOLVE_RATIONAL):
        if len(symbols) != 1 or len(lines) != 1:
            raise InvalidExpression("Single equations require one variable and one equation.")
        if operation is EquationOperation.SOLVE_RATIONAL:
            return _solve_rational(lines[0], symbols, domain)
        poly = _equation(lines[0], symbols)
        if poly.is_zero:
            return universe, f"Identity: every {domain} value is a solution."
        result = _roots(poly, domain)
        return result, (
            f"No {domain} solutions."
            if result == S.EmptySet
            else f"Exact {domain} solutions for {symbols[0]}; repeated roots listed once."
        )
    if len(lines) > 6:
        raise CalculationLimit("Use at most six equations in a linear system.")
    polys = [_equation(line, symbols) for line in lines]
    if any(poly.total_degree() > 1 for poly in polys):
        raise InvalidExpression("Nonlinear systems are not supported yet.")
    result = linsolve([poly.as_expr() for poly in polys], symbols)
    if result == S.EmptySet:
        return result, "Inconsistent system: no solutions."
    note = f"Tuple order: ({', '.join(map(str, symbols))})."
    solution = next(iter(result))
    free = tuple(symbol for symbol in symbols if symbol in result.free_symbols)
    if free:
        note = "Infinitely many solutions. " + note
        note += f" Free variables: {', '.join(map(str, free))}; range over the {domain} numbers."
    else:
        note = "Unique solution. " + note
        assignments = "; ".join(
            f"{symbol} = {value}" for symbol, value in zip(symbols, solution, strict=True)
        )
        if len(assignments) <= 700:
            note += f" {assignments}."
    # Substitution into the original linear residuals also verifies parametric families.
    substituted = dict(zip(symbols, solution, strict=True))
    if not all(poly.as_expr().subs(substituted, simultaneous=True).expand() == 0 for poly in polys):
        raise ArithmeticError("Linear solution failed exact verification.")
    return result, note + " All equations verified by exact substitution."
