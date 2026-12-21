"""Small exact rational matrices, interpreted without raw SymPy input."""

import re
from enum import StrEnum

from sympy import ImmutableMatrix, Matrix, S, Tuple, eye, simplify
from sympy.matrices import MatrixBase
from sympy.matrices.exceptions import NonInvertibleMatrixError

from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.parsing import (
    MAX_LITERAL_DIGITS,
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
)

MAX_MATRIX_SIZE = 6
MAX_CELL_LENGTH = 96
MAX_ENTRY_BITS = 256
MAX_EIGEN_SIZE = 4


class MatrixOperation(StrEnum):
    MATRIX_ADD = "matrix_add"
    MATRIX_SUBTRACT = "matrix_subtract"
    MATRIX_MULTIPLY = "matrix_multiply"
    TRANSPOSE = "transpose"
    DETERMINANT = "determinant"
    INVERSE = "inverse"
    RANK = "rank"
    RREF = "rref"
    EIGENVALUES = "eigenvalues"
    EIGENVECTORS = "eigenvectors"
    TRACE = "matrix_trace"
    POWER = "matrix_power"
    CHARACTERISTIC = "matrix_characteristic"
    NULLSPACE = "matrix_nullspace"
    COLUMNSPACE = "matrix_columnspace"
    ROWSPACE = "matrix_rowspace"
    SOLVE = "matrix_solve"
    LU = "matrix_lu"


BINARY_OPERATIONS = frozenset(
    {
        MatrixOperation.MATRIX_ADD,
        MatrixOperation.MATRIX_SUBTRACT,
        MatrixOperation.MATRIX_MULTIPLY,
        MatrixOperation.SOLVE,
    }
)


SQUARE_OPERATIONS = frozenset(
    {
        MatrixOperation.DETERMINANT,
        MatrixOperation.INVERSE,
        MatrixOperation.EIGENVALUES,
        MatrixOperation.EIGENVECTORS,
        MatrixOperation.TRACE,
        MatrixOperation.POWER,
        MatrixOperation.CHARACTERISTIC,
        MatrixOperation.LU,
    }
)
NEW_OPERATIONS = frozenset(
    {
        MatrixOperation.TRACE,
        MatrixOperation.POWER,
        MatrixOperation.CHARACTERISTIC,
        MatrixOperation.NULLSPACE,
        MatrixOperation.COLUMNSPACE,
        MatrixOperation.ROWSPACE,
        MatrixOperation.SOLVE,
        MatrixOperation.LU,
    }
)

# Worker-produced rational cells are plain canonical strings, never code.
RATIONAL_CELL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:/[1-9][0-9]*)?", re.ASCII)


def reusable_matrix(values: tuple[tuple[str, ...], ...]) -> bool:
    """Check canonical output against the existing input budgets without evaluating it."""
    if not values or not values[0] or len(values) > MAX_MATRIX_SIZE:
        return False
    if len(values[0]) > MAX_MATRIX_SIZE or any(len(row) != len(values[0]) for row in values):
        return False
    for row in values:
        for cell in row:
            if len(cell) > MAX_CELL_LENGTH or RATIONAL_CELL.fullmatch(cell) is None:
                return False
            for part in cell.lstrip("-").split("/"):
                if len(part) > MAX_LITERAL_DIGITS or int(part).bit_length() > MAX_ENTRY_BITS:
                    return False
    return True


def rational_matrix_values(result) -> tuple[tuple[str, ...], ...]:
    """Provide exact cells only when the result is one nonempty rational matrix."""
    if not isinstance(result, MatrixBase) or not result.rows or not result.cols:
        return ()
    if result.rows > MAX_MATRIX_SIZE or result.cols > MAX_MATRIX_SIZE:
        return ()
    if any(value.is_Rational is not True for value in result):
        return ()
    return tuple(tuple(str(result[i, j]) for j in range(result.cols)) for i in range(result.rows))


def _matrix(rows: tuple[tuple[str, ...], ...]) -> Matrix:
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise InvalidExpression("Enter a nonempty rectangular matrix.")
    if len(rows) > MAX_MATRIX_SIZE or len(rows[0]) > MAX_MATRIX_SIZE:
        raise CalculationLimit("Matrices are limited to 6 by 6.")
    values = []
    for row in rows:
        parsed = []
        for cell in row:
            if len(cell) > MAX_CELL_LENGTH:
                raise CalculationLimit("Matrix entry exceeds the 96-character limit.")
            value = evaluate_arithmetic(cell)
            if max(abs(int(value.p)).bit_length(), int(value.q).bit_length()) > MAX_ENTRY_BITS:
                raise CalculationLimit("Matrix entry exceeds the 256-bit rational limit.")
            parsed.append(value)
        values.append(parsed)
    return Matrix(values)


def calculate_matrix(operation: MatrixOperation, rows_a, rows_b=(), *, order=1):
    """Return a mathematical object and an optional interpretation note."""
    a = _matrix(rows_a)
    if operation in BINARY_OPERATIONS:
        b = _matrix(rows_b)
        if operation is MatrixOperation.SOLVE:
            if a.rows != b.rows:
                raise InvalidExpression("A and B must have the same number of rows.")
            try:
                solution, parameters = a.gauss_jordan_solve(b)
            except ValueError:
                return S.EmptySet, "Inconsistent matrix equation: no X satisfies AX = B."
            if any(simplify(value) != 0 for value in a * solution - b):
                raise ArithmeticError("Matrix solution failed exact verification.")
            if parameters.rows:
                return solution, (
                    "Infinitely many solutions. Each tau parameter is independent over the "
                    "real numbers; AX = B verified exactly."
                )
            return solution, "Unique solution X; AX = B verified exactly."
        if operation is MatrixOperation.MATRIX_MULTIPLY:
            if a.cols != b.rows:
                raise InvalidExpression("Columns of A must equal rows of B.")
            return a * b, f"Matrix product: {a.rows} × {b.cols}; rows of A times columns of B."
        if a.shape != b.shape:
            raise InvalidExpression("Addition and subtraction require matching dimensions.")
        return (
            a + b if operation is MatrixOperation.MATRIX_ADD else a - b
        ), "Entrywise arithmetic."
    if operation is MatrixOperation.TRANSPOSE:
        return a.T, f"Rows and columns exchanged: {a.cols} × {a.rows}."
    if operation is MatrixOperation.RANK:
        return a.rank(), "Number of independent columns (equivalently, independent rows)."
    if operation is MatrixOperation.RREF:
        reduced, pivots = a.rref()
        return (
            reduced,
            f"Pivot columns (1-based): {', '.join(str(p + 1) for p in pivots) or 'none'}.",
        )
    if operation in (
        MatrixOperation.NULLSPACE,
        MatrixOperation.COLUMNSPACE,
        MatrixOperation.ROWSPACE,
    ):
        basis = {
            MatrixOperation.NULLSPACE: a.nullspace,
            MatrixOperation.COLUMNSPACE: a.columnspace,
            MatrixOperation.ROWSPACE: a.rowspace,
        }[operation]()
        dimension = len(basis)
        if not basis:
            return Tuple(), "Dimension 0; the subspace contains only the zero vector (empty basis)."
        if operation is MatrixOperation.ROWSPACE:
            return Matrix.vstack(*basis), f"Dimension {dimension}; each row is one basis vector."
        return Matrix.hstack(*basis), f"Dimension {dimension}; each column is one basis vector."
    if not a.is_square:
        raise InvalidExpression("This operation requires a square matrix.")
    if operation is MatrixOperation.TRACE:
        return a.trace(), "Sum of the main diagonal entries."
    if operation is MatrixOperation.POWER:
        if type(order) is not int or not 1 <= order <= 10:
            raise InvalidExpression("Choose an integer matrix power from 1 to 10.")
        return a**order, f"Matrix power A^{order}, using matrix multiplication."
    if operation is MatrixOperation.CHARACTERISTIC:
        return (
            a.charpoly().as_expr(),
            "Characteristic polynomial det(λI − A); its roots are the eigenvalues.",
        )
    if operation is MatrixOperation.LU:
        lower, upper, swaps = a.LUdecomposition()
        permutation = eye(a.rows).permuteFwd(swaps)
        if permutation * a != lower * upper:
            raise ArithmeticError("LU decomposition failed exact verification.")
        return Tuple(*(ImmutableMatrix(m) for m in (permutation, lower, upper))), (
            "Tuple order: (P, L, U). Exact factorization PA = LU verified."
        )
    if operation is MatrixOperation.DETERMINANT:
        value = a.det()
        return value, (
            "Singular matrix: determinant is zero."
            if value == 0
            else "Nonzero determinant: A is invertible."
        )
    if operation is MatrixOperation.INVERSE:
        try:
            inverse = a.inv()
            if a * inverse != eye(a.rows):
                raise ArithmeticError("Inverse failed exact verification.")
            return inverse, "Exact inverse; A × A⁻¹ = I verified."
        except NonInvertibleMatrixError as error:
            raise UndefinedExpression("Singular matrix: inverse does not exist.") from error
    if a.rows > MAX_EIGEN_SIZE:
        raise CalculationLimit("Eigenvalue and eigenvector calculations are limited to 4 by 4.")
    if operation is MatrixOperation.EIGENVALUES:
        values = a.eigenvals()
        return Tuple(*(Tuple(value, count) for value, count in values.items())), (
            "Each pair contains (eigenvalue, algebraic multiplicity)."
        )
    if operation is MatrixOperation.EIGENVECTORS:
        vectors = a.eigenvects()
        return Tuple(*(Tuple(value, count, Tuple(*basis)) for value, count, basis in vectors)), (
            "Each entry contains (eigenvalue, algebraic multiplicity, eigenspace basis)."
        )
    raise InvalidExpression("Unknown matrix operation.")
