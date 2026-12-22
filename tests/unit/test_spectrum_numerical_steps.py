"""Coverage for spectral and approximate solution explanations."""

from dataclasses import replace

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, calculate
from mathforge.application.protocol import ProtocolError, decode_result, encode_result


@pytest.mark.parametrize("op", [Op.EIGENVALUES, Op.EIGENVECTORS])
@pytest.mark.parametrize(
    "matrix",
    [
        (("2", "1"), ("0", "2")),  # defective repeated root
        (("2", "0"), ("0", "2")),  # multidimensional eigenspace
        (("0", "-1"), ("1", "0")),  # complex pair
        (("1", "1"), ("1", "0")),  # irrational pair
    ],
)
def test_spectral_steps(op, matrix):
    request = CalculationRequest("", op, matrix_a=matrix)
    plain = calculate(request)
    result = calculate(replace(request, explain=True))
    assert result.derivation.status == "complete", result.derivation.note
    rules = {s.rule for s in result.derivation.steps}
    assert "eigen_factor" in rules
    if op == Op.EIGENVECTORS:
        assert "eigenvector_basis" in rules
    assert replace(result, derivation=None) == plain
    assert decode_result(encode_result(result)) == result


@pytest.mark.parametrize(
    ("op", "expr", "a", "b", "rule"),
    [
        (Op.NUMERIC_ROOT, "x^2-2", "0", "2", "bisection_midpoint"),
        (Op.NUMERIC_ROOT, "x-1", "1", "3", "endpoint_root"),
        (Op.NUMERIC_ROOT, "x-1", "0", "2", "bisection_midpoint"),
        (Op.NUMERIC_INTEGRAL, "exp(-x^2)", "0", "1", "quadrature_result"),
        (Op.NUMERIC_DEFINITE_INTEGRAL, "x^2", "1", "0", "quadrature_result"),
    ],
)
def test_approximate_steps(op, expr, a, b, rule):
    request = CalculationRequest(expr, op, lower=a, upper=b)
    plain = calculate(request)
    result = calculate(replace(request, explain=True))
    assert result.derivation.status == "approximate", result.derivation.note
    assert rule in {s.rule for s in result.derivation.steps}
    assert replace(result, derivation=None) == plain
    assert decode_result(encode_result(result)) == result
    with pytest.raises(ProtocolError):
        encode_result(replace(result, status="exact"))


def test_invalid_bracket_does_not_show_steps():
    result = calculate(
        CalculationRequest("x^2+1", Op.NUMERIC_ROOT, lower="-1", upper="1", explain=True)
    )
    assert result.status.value == "invalid"
    assert result.derivation is None


def test_quadrature_across_pole_is_not_explained_as_success():
    result = calculate(
        CalculationRequest("1/x", Op.NUMERIC_DEFINITE_INTEGRAL, lower="-1", upper="1", explain=True)
    )
    assert result.status.value == "unevaluated"
    assert result.derivation.status == "unsupported"
    assert not result.derivation.steps
