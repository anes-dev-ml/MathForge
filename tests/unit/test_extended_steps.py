"""Verified explanations for matrix and advanced operations."""

from dataclasses import replace

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, calculate
from mathforge.application.protocol import decode_result, encode_result

A = (("0", "2"), ("1", "3"))
B = (("2", "1"), ("1", "2"))
SINGULAR = (("1", "2"), ("2", "4"))


def assert_complete(request, rule):
    plain = calculate(request)
    assert plain.derivation is None
    explained = calculate(replace(request, explain=True))
    assert explained.derivation is not None, plain
    assert explained.derivation.status == "complete", explained.derivation.note
    assert rule in {s.rule for s in explained.derivation.steps}
    assert replace(explained, derivation=None) == plain
    assert decode_result(encode_result(explained)) == explained


@pytest.mark.parametrize(
    ("op", "a", "b", "rule"),
    [
        (Op.MATRIX_ADD, A, B, "matrix_entry"),
        (Op.MATRIX_SUBTRACT, A, B, "matrix_entry"),
        (Op.MATRIX_MULTIPLY, A, B, "matrix_entry"),
        (Op.TRANSPOSE, A, B, "transpose"),
        (Op.DETERMINANT, A, B, "det_swap"),
        (Op.DETERMINANT, SINGULAR, B, "zero_pivot"),
        (Op.MATRIX_TRACE, A, B, "trace"),
        (Op.MATRIX_POWER, A, B, "matrix_power"),
        (Op.MATRIX_CHARACTERISTIC, A, B, "characteristic_determinant"),
        (Op.MATRIX_NULLSPACE, SINGULAR, B, "free_variable"),
        (Op.MATRIX_COLUMNSPACE, SINGULAR, B, "space_basis"),
        (Op.MATRIX_ROWSPACE, SINGULAR, B, "echelon_basis"),
        (Op.MATRIX_SOLVE, A, B, "matrix_solution"),
        (Op.MATRIX_SOLVE, SINGULAR, (("1",), ("2",)), "matrix_solution"),
        (Op.MATRIX_SOLVE, SINGULAR, (("1",), ("3",)), "inconsistent_matrix"),
        (Op.MATRIX_LU, A, B, "lu_permute"),
    ],
)
def test_matrix_steps(op, a, b, rule):
    assert_complete(CalculationRequest("", op, matrix_a=a, matrix_b=b, order=3), rule)


@pytest.mark.parametrize(
    ("op", "expression", "fields", "rule"),
    [
        (Op.VECTOR_DOT, "1,2,3;4,5,6", {}, "dot_product"),
        (Op.VECTOR_CROSS, "1,2,3;4,5,6", {}, "cross_component"),
        (Op.VECTOR_NORM, "3,4", {}, "vector_norm"),
        (Op.VECTOR_UNIT, "3,4", {}, "unit_vector"),
        (Op.VECTOR_ANGLE, "1,0;0,1", {}, "vector_angle"),
        (Op.VECTOR_PROJECT, "1,2;3,4", {}, "projection"),
        (Op.STATISTICS, "1,2,3,4", {}, "variance"),
        (Op.SAMPLE_STATISTICS, "1,2,3", {}, "standard_deviation"),
        (Op.LINEAR_REGRESSION, "1,2,3;2,4,6", {}, "regression_r2"),
        (Op.LINEAR_REGRESSION, "1,2,3;5,5,5", {}, "regression_r2_undefined"),
        (Op.LINEAR_REGRESSION, "1,2,3;3,1,4", {}, "regression_slope"),
        (Op.COMBINATIONS, "5,2", {}, "count_formula"),
        (Op.PERMUTATIONS, "5,2", {}, "count_formula"),
        (Op.BINOMIAL_PMF, "5,2,1/3", {}, "binomial_term"),
        (Op.BINOMIAL_CDF, "5,2,1/3", {}, "binomial_sum"),
        (Op.BINOMIAL_CDF, "5,2,1", {}, "degenerate_binomial"),
        (Op.TAYLOR, "sin(x)", {"order": 5, "point": "0"}, "taylor_coefficient"),
        (Op.TAYLOR, "exp(x)", {"order": 3, "point": "1"}, "taylor_derivative"),
        (Op.SEQUENCE, "x^2", {"lower": "1", "upper": "4"}, "sequence_term"),
        (Op.SUMMATION, "x^2", {"lower": "1", "upper": "4"}, "finite_sum"),
        (Op.POLYNOMIAL_INTERPOLATION, "0,1,2;1,2,5", {}, "lagrange_term"),
        (Op.COMPLEX_CONJUGATE, "3+4i", {}, "conjugate"),
        (Op.COMPLEX_POLAR, "-3+4i", {}, "complex_argument"),
    ],
)
def test_advanced_steps(op, expression, fields, rule):
    assert_complete(CalculationRequest(expression, op, **fields), rule)


def test_large_sum_explanation_is_bounded():
    request = CalculationRequest("x", Op.SUMMATION, lower="1", upper="100")
    plain = calculate(request)
    explained = calculate(replace(request, explain=True))
    assert explained.derivation.status == "unsupported"
    assert not explained.derivation.steps
    assert replace(explained, derivation=None) == plain
