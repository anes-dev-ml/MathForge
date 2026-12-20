"""Small exact rational matrices, interpreted without raw SymPy input."""

from enum import StrEnum

from sympy import Matrix, Tuple
from sympy.matrices.exceptions import NonInvertibleMatrixError

from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression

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


BINARY_OPERATIONS = frozenset(
    {MatrixOperation.MATRIX_ADD, MatrixOperation.MATRIX_SUBTRACT, MatrixOperation.MATRIX_MULTIPLY}
)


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


def calculate_matrix(operation: MatrixOperation, rows_a, rows_b=()):
    """Return a mathematical object and an optional interpretation note."""
    a = _matrix(rows_a)
    if operation in BINARY_OPERATIONS:
        b = _matrix(rows_b)
        if operation is MatrixOperation.MATRIX_MULTIPLY:
            if a.cols != b.rows:
                raise InvalidExpression("Columns of A must equal rows of B.")
            return a * b, ""
        if a.shape != b.shape:
            raise InvalidExpression("Addition and subtraction require matching dimensions.")
        return (a + b if operation is MatrixOperation.MATRIX_ADD else a - b), ""
    if operation is MatrixOperation.TRANSPOSE:
        return a.T, ""
    if operation is MatrixOperation.RANK:
        return a.rank(), ""
    if operation is MatrixOperation.RREF:
        reduced, pivots = a.rref()
        return (
            reduced,
            f"Pivot columns (1-based): {', '.join(str(p + 1) for p in pivots) or 'none'}.",
        )
    if not a.is_square:
        raise InvalidExpression("This operation requires a square matrix.")
    if operation is MatrixOperation.DETERMINANT:
        return a.det(), ""
    if operation is MatrixOperation.INVERSE:
        try:
            return a.inv(), ""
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
