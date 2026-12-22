"""Exact elementary row operations shared by linear systems and matrix explanations."""

from sympy import FiniteSet, Matrix, S, Symbol, Tuple, eye

from mathforge.engine.equations import _equation, _variables
from mathforge.engine.matrices import _matrix
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep


def reduce_rows(matrix, builder):
    """Perform actual Gauss–Jordan elimination and record each elementary operation."""
    reduced = matrix.copy()
    row = 0
    pivots = []
    for col in range(reduced.cols):
        pivot = next((i for i in range(row, reduced.rows) if reduced[i, col] != 0), None)
        if pivot is None:
            continue
        if pivot != row:
            before = reduced.copy()
            reduced.row_swap(row, pivot)
            builder.add(
                "row_swap",
                "Swap rows",
                f"Swap R{row + 1} and R{pivot + 1}.",
                before,
                reduced,
                relation=r"\longrightarrow",
            )
        scale = reduced[row, col]
        if scale != 1:
            before = reduced.copy()
            reduced.row_op(row, lambda value, _, scale=scale: value / scale)
            builder.add(
                "row_scale",
                "Normalize the pivot",
                f"Divide R{row + 1} by the nonzero pivot {scale}.",
                before,
                reduced,
                relation=r"\longrightarrow",
            )
        for other in range(reduced.rows):
            if other == row or reduced[other, col] == 0:
                continue
            factor = reduced[other, col]
            before = reduced.copy()
            reduced.row_op(
                other, lambda value, j, factor=factor, row=row: value - factor * reduced[row, j]
            )
            builder.add(
                "row_add",
                "Eliminate a column entry",
                f"R{other + 1} ← R{other + 1} − ({factor})R{row + 1}.",
                before,
                reduced,
                relation=r"\longrightarrow",
            )
        pivots.append(col)
        row += 1
        if row == reduced.rows:
            break
    reference, columns = matrix.rref()
    if reference != reduced or columns != tuple(pivots):
        raise UnsupportedStep("Row reduction differs from the independent RREF result.")
    return reduced, tuple(pivots)


def explain_rows(request, exact, note):
    builder = Builder()
    try:
        operation = request.operation
        if operation == "linear_system":
            symbols = _variables(request.variables)
            polys = [
                _equation(line.strip(), symbols)
                for line in request.expression.splitlines()
                if line.strip()
            ]
            a = Matrix([[poly.coeff_monomial(x) for x in symbols] for poly in polys])
            b = Matrix([-poly.coeff_monomial(1) for poly in polys])
            augmented = a.row_join(b)
            builder.add(
                "augmented",
                "Construct the augmented matrix",
                "Coefficients occupy the left columns; constants occupy the final column.",
                Symbol("M"),
                augmented,
            )
            reduced, pivots = reduce_rows(augmented, builder)
            n = len(symbols)
            if n in pivots:
                value = S.EmptySet
                explanation = "A row has zero coefficients and a nonzero right-hand side."
            else:
                values = list(symbols)
                for row, col in enumerate(pivots):
                    values[col] = reduced[row, n] - sum(
                        reduced[row, j] * symbols[j] for j in range(n) if j not in pivots
                    )
                if a * Matrix(values) != b:
                    raise UnsupportedStep("The row-derived solution failed substitution.")
                value = FiniteSet(Tuple(*values))
                explanation = (
                    "Read pivot variables from the reduced rows; non-pivot variables remain free."
                )
            builder.add("system_solution", "Read the solution set", explanation, Symbol("S"), value)
        else:
            a = _matrix(request.matrix_a)
            initial = a.row_join(eye(a.rows)) if operation == "inverse" else a
            if operation == "inverse":
                builder.add(
                    "augment_identity",
                    "Augment with the identity",
                    "Perform the same row operations on both halves.",
                    Symbol("M"),
                    initial,
                )
            reduced, pivots = reduce_rows(initial, builder)
            if operation == "rref":
                value = reduced
                builder.add(
                    "rref",
                    "Reduced row echelon form",
                    "Each pivot is one and is the only nonzero entry in its column.",
                    Symbol("R"),
                    value,
                )
            elif operation == "rank":
                value = S(len(pivots))
                builder.add(
                    "rank",
                    "Count pivots",
                    "The number of pivots is the matrix rank.",
                    Symbol("rank"),
                    value,
                )
            elif operation == "inverse":
                if reduced[:, : a.cols] != eye(a.rows):
                    raise UnsupportedStep("The left half did not reduce to the identity.")
                value = reduced[:, a.cols :]
                if a * value != eye(a.rows):
                    raise UnsupportedStep(
                        "The resulting inverse failed multiplication verification."
                    )
                builder.add(
                    "inverse",
                    "Extract the inverse",
                    "The right half is the inverse; multiplication by A gives I.",
                    Symbol("A") ** -1,
                    value,
                )
            else:
                raise UnsupportedStep("No supported row reduction adapter.")
        if value != exact:
            raise UnsupportedStep("The row-derived result differs from the calculation.")
        return Derivation(
            "complete", tuple(builder.steps), "Exact row operations checked. " + note[:980]
        )
    except (ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
