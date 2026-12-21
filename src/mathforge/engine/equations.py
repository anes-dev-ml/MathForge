"""Exact polynomial equations and rational linear systems."""

from enum import StrEnum

from sympy import FiniteSet, Poly, S, Symbol, linsolve
from sympy.core.basic import Basic

from mathforge.engine.algebra import ALLOWED_SYMBOLS, MAX_VARIABLES, _bounded, parse_polynomial
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import MAX_INPUT_LENGTH, CalculationLimit, InvalidExpression


class EquationOperation(StrEnum):
    SOLVE = "solve"
    LINEAR_SYSTEM = "linear_system"


def _variables(source: str) -> tuple[Symbol, ...]:
    names = [name.strip() for name in source.split(",")]
    if any(name not in ALLOWED_SYMBOLS for name in names) or len(set(names)) != len(names):
        raise InvalidExpression("Declare distinct variables from a, b, c, t, x, y, z.")
    if len(names) > MAX_VARIABLES:
        raise CalculationLimit("Declare at most three variables.")
    return tuple(Symbol(name) for name in names)


def _equation(source: str, symbols: tuple[Symbol, ...]) -> Poly:
    parts = source.split("=")
    if len(parts) > 2 or any(not part.strip() for part in parts):
        raise InvalidExpression("Use one equals sign per equation, or an expression equal to zero.")

    def polynomial(side):
        normalized = inspect_math_input(
            side,
            variables=frozenset(map(str, symbols)),
            functions=frozenset(),
            constants=frozenset(),
        ).normalized
        return parse_polynomial(normalized, symbols)

    left = polynomial(parts[0])
    right = polynomial(parts[1]) if len(parts) == 2 else left * 0
    return _bounded(left - right)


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
    if operation is EquationOperation.SOLVE:
        if len(symbols) != 1 or len(lines) != 1:
            raise InvalidExpression("Single equations require one variable and one equation.")
        poly = _equation(lines[0], symbols)
        if poly.is_zero:
            return universe, f"Identity: every {domain} value is a solution."
        roots = poly.real_roots() if domain == "real" else poly.all_roots()
        result = FiniteSet(*roots)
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
    if result.free_symbols:
        note += f" Free variables range over the {domain} numbers."
    return result, note
