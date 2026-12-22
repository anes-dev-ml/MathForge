"""Checked explanations for exact matrix operations."""

from sympy import Add, ImmutableMatrix, Matrix, Mul, S, Symbol, Tuple, eye, simplify

from mathforge.engine.matrices import _matrix
from mathforge.engine.steps.models import Builder, Derivation, UnsupportedStep
from mathforge.engine.steps.row_reduction import reduce_rows


def _determinant(a, builder):
    upper = a.copy()
    sign = S.One
    for col in range(a.cols):
        pivot = next((i for i in range(col, a.rows) if upper[i, col] != 0), None)
        if pivot is None:
            builder.add(
                "zero_pivot",
                "Singular matrix",
                "No nonzero pivot remains in this column; the determinant is zero.",
                Symbol("det(A)"),
                S.Zero,
            )
            return S.Zero
        if pivot != col:
            before = upper.copy()
            upper.row_swap(col, pivot)
            sign = -sign
            builder.add(
                "det_swap",
                "Swap rows",
                f"Swap R{col + 1} and R{pivot + 1}; the determinant changes sign.",
                before,
                upper,
                relation=r"\longrightarrow",
            )
        for i in range(col + 1, a.rows):
            factor = upper[i, col] / upper[col, col]
            if not factor:
                continue
            before = upper.copy()
            upper.row_op(i, lambda v, j, factor=factor, col=col: v - factor * upper[col, j])
            builder.add(
                "det_eliminate",
                "Eliminate below pivot",
                f"R{i + 1} ← R{i + 1} − ({factor})R{col + 1}; determinant unchanged.",
                before,
                upper,
                relation=r"\longrightarrow",
            )
    factors = list(upper.diagonal())
    value = sign * Mul(*factors)
    builder.add(
        "det_diagonal",
        "Multiply diagonal entries",
        f"The triangular determinant is the diagonal product; swap sign is {sign}.",
        Mul(sign, *factors, evaluate=False),
        value,
    )
    return value


def _entrywise(a, b, operation, builder):
    result = Matrix.zeros(a.rows, b.cols if operation == "matrix_multiply" else a.cols)
    for i in range(result.rows):
        for j in range(result.cols):
            if operation == "matrix_multiply":
                terms = [Mul(a[i, k], b[k, j], evaluate=False) for k in range(a.cols)]
                formula = Add(*terms, evaluate=False)
                explanation = f"Row {i + 1} of A dotted with column {j + 1} of B."
            elif operation == "matrix_add":
                formula = Add(a[i, j], b[i, j], evaluate=False)
                explanation = f"Add the corresponding entries at row {i + 1}, column {j + 1}."
            else:
                formula = Add(a[i, j], Mul(-1, b[i, j], evaluate=False), evaluate=False)
                explanation = f"Subtract the corresponding entries at row {i + 1}, column {j + 1}."
            value = formula.doit()
            result[i, j] = value
            builder.add("matrix_entry", f"Entry ({i + 1}, {j + 1})", explanation, formula, value)
    builder.add(
        "assemble_matrix",
        "Assemble the result",
        "Put each result in its computed position.",
        Symbol("C"),
        result,
    )
    return result


def _spaces(a, operation, builder):
    reduced, pivots = reduce_rows(a, builder)
    if operation == "matrix_columnspace":
        basis = [a[:, j] for j in pivots]
        reason = "Select the pivot columns of the ORIGINAL matrix, not the reduced matrix."
    elif operation == "matrix_rowspace":
        # The ordinary solver reports an echelon basis, not necessarily RREF.
        echelon = a.echelon_form()
        if echelon.rref()[0] != reduced:
            raise UnsupportedStep("The echelon and reduced forms have different row spaces.")
        basis = [echelon[i, :] for i in range(len(pivots))]
        builder.add(
            "echelon_basis",
            "Use an equivalent echelon basis",
            "Echelon and reduced echelon forms have the same row space; use the solver's basis.",
            reduced,
            echelon,
            relation=r"\longrightarrow",
        )
        reason = "The nonzero echelon rows form a basis for the row space."
    else:
        basis = []
        for j in range(a.cols):
            if j in pivots:
                continue
            vector = Matrix.zeros(a.cols, 1)
            vector[j] = 1
            for i, p in enumerate(pivots):
                vector[p] = -reduced[i, j]
            if a * vector != Matrix.zeros(a.rows, 1):
                raise UnsupportedStep("Nullspace basis vector failed exact verification.")
            basis.append(vector)
            builder.add(
                "free_variable",
                "Assign a free variable",
                f"Set free coordinate {j + 1} to one and other free coordinates to zero.",
                Symbol("v"),
                vector,
            )
        reason = "Each free coordinate supplies an independent nullspace basis vector."
    value = (
        (Matrix.vstack(*basis) if operation == "matrix_rowspace" else Matrix.hstack(*basis))
        if basis
        else Tuple()
    )
    builder.add(
        "space_basis",
        "Read the basis",
        reason if basis else "No basis vectors: dimension zero.",
        Symbol("B"),
        value,
    )
    return value


def _solve(a, b, exact, builder):
    augmented = a.row_join(b)
    builder.add(
        "augment_rhs",
        "Construct the augmented matrix",
        "Append all right-hand-side columns to the coefficient matrix.",
        Symbol("M"),
        augmented,
    )
    reduced, pivots = reduce_rows(augmented, builder)
    n = a.cols
    if any(p >= n for p in pivots):
        value = S.EmptySet
        builder.add(
            "inconsistent_matrix",
            "Detect an inconsistent row",
            "A zero coefficient row has a nonzero right-hand side.",
            Symbol("S"),
            value,
        )
        return value
    free = [j for j in range(n) if j not in pivots]
    value = Matrix.zeros(n, b.cols)
    # Reuse only the solver's free parameter names, not its pivot expressions.
    if free:
        names = [exact[j, k] for j in free for k in range(b.cols)]
        if any(not isinstance(v, Symbol) for v in names) or len(set(names)) != len(names):
            raise UnsupportedStep("Could not align independent free parameter names.")
        for j in free:
            for k in range(b.cols):
                value[j, k] = exact[j, k]
    for i, p in enumerate(pivots):
        for k in range(b.cols):
            value[p, k] = reduced[i, n + k] - sum(reduced[i, j] * value[j, k] for j in free)
    if any(simplify(v) != 0 for v in a * value - b):
        raise UnsupportedStep("Matrix solution failed substitution.")
    builder.add(
        "matrix_solution",
        "Read the solution matrix",
        "Read pivot variables from the reduced rows; free variables remain independent.",
        Symbol("X"),
        value,
    )
    return value


def _lu(a, builder):
    lower, upper, swaps = a.LUdecomposition()
    permutation = eye(a.rows).permuteFwd(swaps)
    # Replay elimination on the permuted matrix. L records the multipliers.
    current = permutation * a
    if permutation != eye(a.rows):
        builder.add(
            "lu_permute",
            "Apply pivot permutation",
            "Use the solver's row permutation before elimination.",
            a,
            current,
            relation=r"\longrightarrow",
        )
    reconstructed = eye(a.rows)
    for col in range(a.cols):
        if current[col, col] == 0:
            if any(current[i, col] != 0 for i in range(col + 1, a.rows)):
                raise UnsupportedStep("This LU pivot pattern needs a different trace.")
            continue
        for i in range(col + 1, a.rows):
            factor = current[i, col] / current[col, col]
            reconstructed[i, col] = factor
            if factor:
                before = current.copy()
                current.row_op(i, lambda v, j, factor=factor, col=col: v - factor * current[col, j])
                builder.add(
                    "lu_eliminate",
                    "Eliminate below pivot",
                    f"Use multiplier {factor} at L({i + 1},{col + 1}).",
                    before,
                    current,
                    relation=r"\longrightarrow",
                )
    if current != upper or reconstructed != lower or permutation * a != lower * upper:
        raise UnsupportedStep("The elimination trace differs from the checked LU factorization.")
    for name, mat in (("P", permutation), ("L", lower), ("U", upper)):
        builder.add(
            "lu_factor", f"Read {name}", "The factorization satisfies PA = LU.", Symbol(name), mat
        )
    return Tuple(*(ImmutableMatrix(m) for m in (permutation, lower, upper)))


def _spectrum(a, exact, builder, vectors):
    lam = a.charpoly().gen
    shifted = lam * eye(a.rows) - a
    polynomial = shifted.det().expand()
    builder.add(
        "eigen_characteristic",
        "Construct the characteristic matrix",
        "Eigenvalues make the determinant of λI − A zero.",
        Symbol("M"),
        shifted,
    )
    builder.add(
        "eigen_polynomial",
        "Characteristic polynomial",
        "Expand the determinant.",
        Symbol("p"),
        polynomial,
    )
    factors = []
    for entry in exact:
        value, count = entry[:2]
        factors.append((lam - value) ** count)
    if (
        sum(int(entry[1]) for entry in exact) != a.rows
        or simplify(Mul(*factors).expand() - polynomial) != 0
    ):
        raise UnsupportedStep(
            "The eigenvalues could not be verified against the characteristic polynomial."
        )
    builder.add(
        "eigen_factor",
        "Factor the characteristic polynomial",
        "The verified factors give the eigenvalues and their algebraic multiplicities.",
        polynomial,
        Mul(*factors, evaluate=False),
    )
    for entry in exact:
        value, count = entry[:2]
        builder.add(
            "eigen_root", "Read an eigenvalue", f"Algebraic multiplicity: {count}.", lam, value
        )
        if not vectors:
            continue
        basis = entry[2]
        system = a - value * eye(a.rows)
        builder.add(
            "eigen_system",
            "Construct the eigenspace system",
            "Solve (A − λI)v = 0.",
            Symbol("A-λI"),
            system,
        )
        if all(cell.is_Rational for cell in system):
            _, pivots = reduce_rows(system, builder)
            if len(basis) != a.cols - len(pivots):
                raise UnsupportedStep("Eigenspace dimension differs from the row reduction.")
        elif len(basis) != len(system.nullspace()):
            raise UnsupportedStep("Eigenspace dimension could not be verified.")
        if not basis or Matrix.hstack(*basis).rank() != len(basis):
            raise UnsupportedStep("Eigenspace basis is not independent.")
        for i, v in enumerate(basis, 1):
            if any(simplify(cell) != 0 for cell in system * v):
                raise UnsupportedStep("An eigenvector failed substitution.")
            builder.add(
                "eigenvector_basis",
                f"Basis vector {i}",
                "This nonzero vector satisfies Av = λv.",
                Symbol(f"v_{i}"),
                v,
            )
    return exact


def explain_matrix(request, exact, note):
    builder = Builder()
    try:
        op = request.operation
        a = _matrix(request.matrix_a)
        if op in ("matrix_add", "matrix_subtract", "matrix_multiply"):
            value = _entrywise(a, _matrix(request.matrix_b), op, builder)
        elif op == "transpose":
            value = Matrix(a.cols, a.rows, lambda i, j: a[j, i])
            builder.add(
                "transpose",
                "Exchange rows and columns",
                "Entry (i,j) becomes entry (j,i).",
                a,
                value,
                relation=r"\longrightarrow",
            )
        elif op == "determinant":
            value = _determinant(a, builder)
        elif op in ("eigenvalues", "eigenvectors"):
            value = _spectrum(a, exact, builder, op == "eigenvectors")
        elif op == "matrix_trace":
            terms = list(a.diagonal())
            value = sum(terms)
            builder.add(
                "trace",
                "Sum the main diagonal",
                "The trace sums only entries with equal row and column indices.",
                Add(*terms, evaluate=False),
                value,
            )
        elif op == "matrix_power":
            value = eye(a.rows)
            for power in range(1, request.order + 1):
                value = value * a
                builder.add(
                    "matrix_power",
                    f"Power {power}",
                    "Multiply the preceding power by A.",
                    Symbol("A") ** power,
                    value,
                )
        elif op == "matrix_characteristic":
            lam = a.charpoly().gen
            shifted = lam * eye(a.rows) - a
            builder.add(
                "characteristic_matrix",
                "Construct λI − A",
                "Subtract A from λ times the identity.",
                Symbol("M"),
                shifted,
            )
            value = shifted.det().expand()
            builder.add(
                "characteristic_determinant",
                "Evaluate the determinant",
                "Expand det(λI − A) as a polynomial.",
                Symbol("p"),
                value,
            )
        elif op in ("matrix_nullspace", "matrix_columnspace", "matrix_rowspace"):
            value = _spaces(a, op, builder)
        elif op == "matrix_solve":
            value = _solve(a, _matrix(request.matrix_b), exact, builder)
        elif op == "matrix_lu":
            value = _lu(a, builder)
        else:
            raise UnsupportedStep("No matrix adapter for this operation.")
        if value != exact:
            raise UnsupportedStep("The derivation differs from the calculated result.")
        return Derivation(
            "complete", tuple(builder.steps), "Exact matrix result checked. " + note[:980]
        )
    except (ValueError, TypeError, NotImplementedError, RecursionError) as error:
        return Derivation("unsupported", note=str(error)[:512])
