"""Exactness, domain, shape and resource-limit coverage for both new engines."""

import pytest
from sympy import I, Matrix, Rational, S, Symbol, Tuple

from mathforge.application.calculator import (
    CalculationOperation as Op,
)
from mathforge.application.calculator import CalculationRequest, calculate
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.application.protocol import decode_request, encode_request
from mathforge.engine.equations import EquationOperation, solve_equations
from mathforge.engine.matrices import MatrixOperation, calculate_matrix


@pytest.mark.parametrize(
    ("expression", "domain", "expected"),
    [
        ("x^2=4", "real", "{-2, 2}"),
        ("(x-1)^3=0", "real", "{1}"),
        ("x^2+1=0", "real", "EmptySet"),
        ("x^2+1=0", "complex", "{-I, I}"),
        ("x=x", "real", "Reals"),
        ("0=0", "complex", "Complexes"),
        ("2=1", "real", "EmptySet"),
        ("3*x=1", "real", "{1/3}"),
        ("x^2-4", "real", "{-2, 2}"),
    ],
)
def test_single_equations(expression, domain, expected):
    result = calculate(CalculationRequest(expression, Op.SOLVE, domain=domain))
    assert result.status is Status.EXACT
    assert result.text == expected


def test_higher_degree_exact_roots():
    result, _ = solve_equations("x^5-x-1=0", EquationOperation.SOLVE, "x", "real")
    assert len(result) == 1
    assert "CRootOf" in str(result)


@pytest.mark.parametrize(
    ("expression", "variables", "expected"),
    [
        ("x+y=5\n2*x-y=1", "x,y", "{(2, 3)}"),
        ("x+y=5\n2*x-y=1", "y,x", "{(3, 2)}"),
        ("x+y=2", "x,y", "{(2 - y, y)}"),
        ("x+y=2\nx+y=3", "x,y", "EmptySet"),
        ("0=0", "x,y", "{(x, y)}"),
        ("x=1\ny=2\nz=3\nx+y=3", "x,y,z", "{(1, 2, 3)}"),
    ],
)
def test_linear_systems(expression, variables, expected):
    result = calculate(CalculationRequest(expression, Op.LINEAR_SYSTEM, variables=variables))
    assert result.status is Status.EXACT
    assert result.text == expected
    if expected != "EmptySet":
        assert "Tuple order" in result.note


@pytest.mark.parametrize(
    ("expression", "operation", "variables", "status"),
    [
        ("x/x=1", Op.SOLVE, "x", Status.INVALID),
        ("x=1=2", Op.SOLVE, "x", Status.INVALID),
        ("x=", Op.SOLVE, "x", Status.INVALID),
        ("y=1", Op.SOLVE, "x", Status.INVALID),
        ("sin(x)=0", Op.SOLVE, "x", Status.INVALID),
        ("x=1", Op.SOLVE, "x,x", Status.INVALID),
        ("x=1", Op.SOLVE, "x,y", Status.INVALID),
        ("x*y=2", Op.LINEAR_SYSTEM, "x,y", Status.INVALID),
        ("x=1\n" * 7, Op.LINEAR_SYSTEM, "x", Status.LIMIT),
        ("x/0=1", Op.SOLVE, "x", Status.UNDEFINED),
        ("x^13=0", Op.SOLVE, "x", Status.LIMIT),
    ],
)
def test_equation_errors(expression, operation, variables, status):
    assert (
        calculate(CalculationRequest(expression, operation, variables=variables)).status is status
    )


A = (("1", "2"), ("3", "4"))
B = (("1/2", "0"), ("0", "2"))


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        (MatrixOperation.MATRIX_ADD, Matrix([[Rational(3, 2), 2], [3, 6]])),
        (MatrixOperation.MATRIX_SUBTRACT, Matrix([[Rational(1, 2), 2], [3, 2]])),
        (MatrixOperation.MATRIX_MULTIPLY, Matrix([[Rational(1, 2), 4], [Rational(3, 2), 8]])),
        (MatrixOperation.TRANSPOSE, Matrix([[1, 3], [2, 4]])),
        (MatrixOperation.DETERMINANT, -2),
        (MatrixOperation.INVERSE, Matrix([[-2, 1], [Rational(3, 2), Rational(-1, 2)]])),
        (MatrixOperation.RANK, 2),
        (MatrixOperation.RREF, Matrix.eye(2)),
    ],
)
def test_matrix_operations(operation, expected):
    exact, _ = calculate_matrix(operation, A, B)
    assert exact == expected


def test_eigenspaces_and_multiplicity():
    values, _ = calculate_matrix(MatrixOperation.EIGENVALUES, (("0", "-1"), ("1", "0")))
    assert set(values) == {Tuple(-I, 1), Tuple(I, 1)}
    matrix = Matrix([[2, 1], [0, 2]])
    vectors, _ = calculate_matrix(MatrixOperation.EIGENVECTORS, (("2", "1"), ("0", "2")))
    eigenvalue, multiplicity, basis = vectors[0]
    assert eigenvalue == 2
    assert multiplicity == 2
    assert len(basis) == 1
    assert matrix * basis[0] == eigenvalue * basis[0]


@pytest.mark.parametrize(
    ("op", "a", "b", "status"),
    [
        (Op.INVERSE, (("1", "2"), ("2", "4")), (), Status.UNDEFINED),
        (Op.DETERMINANT, (("1", "2"),), (), Status.INVALID),
        (Op.MATRIX_ADD, A, (("1",),), Status.INVALID),
        (Op.MATRIX_MULTIPLY, A, (("1",),), Status.INVALID),
        (Op.RANK, (("1", "2"), ("3",)), (), Status.INVALID),
        (Op.RANK, (("x",),), (), Status.INVALID),
        (Op.RANK, (("1/0",),), (), Status.UNDEFINED),
        (Op.RANK, (("2^128*2^128",),), (), Status.LIMIT),
        (Op.RANK, (("1",) * 7,), (), Status.LIMIT),
        (Op.EIGENVALUES, tuple(("0",) * 5 for _ in range(5)), (), Status.LIMIT),
        (Op.RANK, (), (), Status.INVALID),
    ],
)
def test_matrix_errors(op, a, b, status):
    assert calculate(CalculationRequest("", op, matrix_a=a, matrix_b=b)).status is status


def test_matrix_request_round_trip():
    request = CalculationRequest("", Op.MATRIX_MULTIPLY, matrix_a=A, matrix_b=B)
    assert decode_request(encode_request(request)) == request


def test_rank_and_rref_rectangular():
    a = (("1", "2", "3"), ("2", "4", "6"))
    result, note = calculate_matrix(MatrixOperation.RREF, a)
    assert result == Matrix([[1, 2, 3], [0, 0, 0]])
    assert "1." in note
    assert calculate_matrix(MatrixOperation.RANK, a)[0] == 1


def test_free_variable_note():
    result, note = solve_equations("x=1", EquationOperation.LINEAR_SYSTEM, "y,x", "complex")
    assert result.free_symbols == {Symbol("y")}
    assert "complex" in note
    assert solve_equations("1=0", EquationOperation.SOLVE, "x", "real")[0] == S.EmptySet


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2x=6", "{3}"),
        ("2(x+1)=6", "{2}"),
        ("(x-2)(x+1)=0", "{-1, 2}"),
        ("2×x−4=0", "{2}"),
    ],
)
def test_equation_uses_safe_implicit_multiplication(expression, expected):
    result = calculate(CalculationRequest(expression, Op.SOLVE))
    assert result.status is Status.EXACT
    assert result.text == expected


def test_linear_system_implicit_products_and_total_input_budget():
    result = calculate(
        CalculationRequest(
            "x+y=5\n2x-y=1",
            Op.LINEAR_SYSTEM,
            variables="x,y",
        )
    )
    assert result.status is Status.EXACT
    assert result.text == "{(2, 3)}"
    assert (
        calculate(
            CalculationRequest(
                "x=1\n" + " " * 512,
                Op.LINEAR_SYSTEM,
            )
        ).status
        is Status.LIMIT
    )


@pytest.mark.parametrize("expression", ["sin(x)=0", "2xy=1", "2x/y=1", "x.__class__=1"])
def test_equation_adapter_does_not_relax_polynomial_safety(expression):
    result = calculate(CalculationRequest(expression, Op.SOLVE, variables="x"))
    assert result.status is Status.INVALID


@pytest.mark.parametrize(
    ("expression", "domain", "expected"),
    [
        ("1/x=2", "real", "{1/2}"),
        ("(x^2-1)/(x-1)=0", "real", "{-1}"),
        ("(x^2-1)/(x-1)=2", "real", "EmptySet"),
        ("1/(1/x)=0", "real", "EmptySet"),
        ("x/x=x", "real", "{1}"),
        ("(x^2+1)/(x^2+1)=1", "complex", "Complement(Complexes, {-I, I})"),
        ("x/x=1", "complex", "Complement(Complexes, {0})"),
        ("(x^2+1)/(x^2+1)=1", "real", "Reals"),
        ("(x^2-1)^2/(x-1)=0", "real", "{-1}"),
        ("x^0=1", "complex", "Complement(Complexes, {0})"),
        ("x^-1=2", "real", "{1/2}"),
    ],
)
def test_rational_equations_preserve_original_domain(expression, domain, expected):
    result = calculate(CalculationRequest(expression, Op.SOLVE_RATIONAL, domain=domain))
    assert result.status is Status.EXACT
    assert result.text == expected


@pytest.mark.parametrize(
    ("expression", "status"),
    [
        ("1/(x-x)=0", Status.UNDEFINED),
        ("sin(x)=0", Status.INVALID),
        ("x/y=0", Status.INVALID),
        ("x^13/x=0", Status.LIMIT),
        ("x=1=2", Status.INVALID),
    ],
)
def test_rational_equation_validation(expression, status):
    assert calculate(CalculationRequest(expression, Op.SOLVE_RATIONAL)).status is status


@pytest.mark.parametrize(
    ("expression", "note"),
    [
        ("x+y=2\nx-y=0", "Unique solution"),
        ("x+y=2", "Infinitely many solutions"),
        ("x+y=2\nx+y=3", "Inconsistent system"),
    ],
)
def test_linear_solution_classification(expression, note):
    result = calculate(CalculationRequest(expression, Op.LINEAR_SYSTEM, variables="x,y"))
    assert note in result.note
    if "Inconsistent" not in note:
        assert "exact substitution" in result.note
