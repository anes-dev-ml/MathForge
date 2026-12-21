"""Restricted disjoint interval syntax for explicit piecewise graph functions."""

import re

from sympy import FiniteSet, Interval, S

from mathforge.engine.functions import parse_function
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import MAX_INPUT_LENGTH, CalculationLimit, InvalidExpression

MAX_PIECEWISE_BRANCHES = 8
_PREFIX = re.compile(r"^piece\s*\(")
_COMPARISON = re.compile(r"(<=|>=|==|=|<|>)")


def is_piecewise(source: str) -> bool:
    return bool(_PREFIX.match(source.strip()))


def normalize_piecewise(source: str, *, parameters=False) -> str:
    """Normalize scalar branches and finite-constant interval comparisons."""
    if len(source) > MAX_INPUT_LENGTH:
        raise CalculationLimit("Piecewise expression exceeds 512 characters.")
    source = source.strip().replace("≤", "<=").replace("≥", ">=")
    match = _PREFIX.match(source)
    if not match or not source.endswith(")"):
        raise InvalidExpression("Use piece(expression, condition; expression, condition).")
    branches = source[match.end() : -1].split(";")
    if not 1 <= len(branches) <= MAX_PIECEWISE_BRANCHES:
        raise CalculationLimit("Use at most eight piecewise branches.")
    normalized = []
    params = frozenset("abc" if parameters else "")
    for branch in branches:
        parts = branch.split(",")
        if len(parts) != 2 or not all(part.strip() for part in parts):
            raise InvalidExpression("Each piece needs one expression and one condition.")
        body = inspect_math_input(parts[0], variables=frozenset("x") | params).normalized
        terms = _COMPARISON.split(parts[1])
        if len(terms) not in (3, 5):
            raise InvalidExpression("Use x<k, x>=k, x=k, or a chained interval such as a<x<=b.")
        operands = [
            "x" if term.strip() == "x" else inspect_math_input(term, variables=params).normalized
            for term in terms[::2]
        ]
        if operands.count("x") != 1 or (len(operands) == 3 and operands[1] != "x"):
            raise InvalidExpression("Conditions must compare x directly with constant bounds.")
        ops = terms[1::2]
        if len(ops) == 2 and any(op in ("=", "==") for op in ops):
            raise InvalidExpression("Use inequalities for chained interval conditions.")
        condition = operands[0] + "".join(
            op + value for op, value in zip(ops, operands[1:], strict=True)
        )
        normalized.append(body + "," + condition)
    result = "piece(" + ";".join(normalized) + ")"
    if len(result) > MAX_INPUT_LENGTH:
        raise CalculationLimit("Normalized piecewise expression exceeds 512 characters.")
    return result


def _comparison(left, op, right):
    if left != "x":
        left, right = right, left
        op = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "=": "=", "==": "=="}[op]
    assert left == "x"
    bound = parse_function(right, None).expression
    if bound.is_real is not True or bound.is_finite is not True:
        raise InvalidExpression("Piecewise bounds must be finite real constants.")
    if op in ("=", "=="):
        return FiniteSet(bound)
    if op in ("<", "<="):
        return Interval(-S.Infinity, bound, right_open=op == "<")
    return Interval(bound, S.Infinity, left_open=op == ">")


def parse_piecewise(source, x):
    """Return parsed expressions and disjoint exact domains; no precedence ambiguity."""
    normalized = normalize_piecewise(source)
    result = []
    occupied = S.EmptySet
    for branch in normalized[6:-1].split(";"):
        body, condition = branch.split(",")
        terms = _COMPARISON.split(condition)
        domain = _comparison(*terms[:3])
        if len(terms) == 5:
            domain = domain.intersect(_comparison(*terms[2:]))
        if domain.is_empty is not False:
            raise InvalidExpression(
                "Piecewise conditions must define nonempty intervals or points."
            )
        if domain.intersect(occupied).is_empty is not True:
            raise InvalidExpression("Piecewise conditions must not overlap, including endpoints.")
        if not isinstance(domain, Interval | FiniteSet):
            raise InvalidExpression("Could not verify the piecewise condition.")
        occupied = occupied.union(domain)
        result.append((parse_function(body, x), domain))
    return tuple(result)
