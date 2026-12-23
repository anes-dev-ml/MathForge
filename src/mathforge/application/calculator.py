"""Typed request/result boundary for calculator and algebra workspaces."""

import logging
from dataclasses import dataclass
from enum import StrEnum

from sympy import Integer, latex, pretty

from mathforge.engine.advanced import (
    NAMED_RESULTS,
    AdvancedOperation,
    checked_complex_reuse,
    complex_calculator_value,
    complex_polar_note,
    evaluate_advanced,
)
from mathforge.engine.algebra import (
    AlgebraOperation,
    evaluate_algebra,
    simplify_rational,
    substitute_polynomial,
)
from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.calculus import CalculusOperation, evaluate_calculus
from mathforge.engine.equations import EquationOperation, solve_equations
from mathforge.engine.graph_analysis import GraphLandmark, analyze_graph
from mathforge.engine.graph_calculus import GraphCalculusOperation, visual_calculus
from mathforge.engine.graphing import GraphSeries, sample_graph
from mathforge.engine.matrices import MatrixOperation, calculate_matrix, rational_matrix_values
from mathforge.engine.parametric_surfaces import sample_parametric_geometry
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression
from mathforge.engine.programmer import (
    DEFAULT_SIGNED,
    DEFAULT_WORD_SIZE,
    evaluate_programmer,
    validate_word_settings,
)
from mathforge.engine.scientific import (
    DEFAULT_ANGLE_MODE,
    cached_decimal,
    checked_reusable_value,
    scientific_note,
    scientific_value,
    validate_angle_mode,
)
from mathforge.engine.steps.models import SUPPORTED_OPERATIONS, Derivation
from mathforge.engine.surface_calculus import SurfaceDifferential, evaluate_surface_calculus
from mathforge.engine.surfaces import (
    DEFAULT_SURFACE_PARAMETERS,
    DEFAULT_VOLUME_Z,
    SURFACE_SIZE,
    Geometry3D,
    SurfaceScene,
    is_implicit_surface,
    parametric_kind,
    sample_surface,
)
from mathforge.engine.volume_surfaces import sample_volume_surface

logger = logging.getLogger(__name__)

MAX_RESULT_TEXT = 8192
MAX_FORMATTED = 8192
MAX_LATEX = 16384
MAX_NOTE = 1024


class CalculationStatus(StrEnum):
    EXACT = "exact"
    APPROXIMATE = "approximate"
    INVALID = "invalid"
    UNDEFINED = "undefined"
    LIMIT = "limit"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"
    UNEVALUATED = "unevaluated"
    CONDITIONAL = "conditional"
    DIVERGENT = "divergent"


class CalculationOperation(StrEnum):
    ARITHMETIC = "arithmetic"
    SCIENTIFIC = "scientific"
    CALCULATOR_COMPLEX = "calculator_complex"
    PROGRAMMER = "programmer"
    SIMPLIFY = "simplify"
    EXPAND = "expand"
    FACTOR = "factor"
    CANCEL_RATIONAL = "cancel_rational"
    SUBSTITUTE = "substitute"
    DERIVATIVE = "derivative"
    DERIVATIVE_AT = "derivative_at"
    ANTIDERIVATIVE = "antiderivative"
    DEFINITE_INTEGRAL = "definite_integral"
    NUMERIC_DEFINITE_INTEGRAL = "numeric_definite_integral"
    LIMIT = "limit"
    LIMIT_LHOPITAL = "limit_lhopital"
    SOLVE = "solve"
    SOLVE_RATIONAL = "solve_rational"
    LINEAR_SYSTEM = "linear_system"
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
    MATRIX_TRACE = "matrix_trace"
    MATRIX_POWER = "matrix_power"
    MATRIX_CHARACTERISTIC = "matrix_characteristic"
    MATRIX_NULLSPACE = "matrix_nullspace"
    MATRIX_COLUMNSPACE = "matrix_columnspace"
    MATRIX_ROWSPACE = "matrix_rowspace"
    MATRIX_SOLVE = "matrix_solve"
    MATRIX_LU = "matrix_lu"
    GRAPH = "graph"
    SURFACE = "surface"
    SURFACE_CALCULUS = "surface_calculus"
    GRAPH_ANALYSIS = "graph_analysis"
    GRAPH_DERIVATIVE = "graph_derivative"
    GRAPH_TANGENT = "graph_tangent"
    GRAPH_INTEGRAL = "graph_integral"
    GRAPH_AREA = "graph_area"
    TAYLOR = "taylor"
    SEQUENCE = "sequence"
    SUMMATION = "summation"
    VECTOR_DOT = "vector_dot"
    VECTOR_CROSS = "vector_cross"
    VECTOR_NORM = "vector_norm"
    COMPLEX = "complex"
    COMBINATIONS = "combinations"
    PERMUTATIONS = "permutations"
    STATISTICS = "statistics"
    NUMERIC_INTEGRAL = "numeric_integral"
    NUMERIC_ROOT = "numeric_root"
    VECTOR_ANGLE = "vector_angle"
    VECTOR_PROJECT = "vector_project"
    VECTOR_UNIT = "vector_unit"
    COMPLEX_CONJUGATE = "complex_conjugate"
    COMPLEX_POLAR = "complex_polar"
    SAMPLE_STATISTICS = "sample_statistics"
    LINEAR_REGRESSION = "linear_regression"
    BINOMIAL_PMF = "binomial_pmf"
    BINOMIAL_CDF = "binomial_cdf"
    POLYNOMIAL_INTERPOLATION = "polynomial_interpolation"


@dataclass(frozen=True, slots=True)
class CalculationRequest:
    expression: str
    operation: CalculationOperation = CalculationOperation.ARITHMETIC
    variable: str = "x"
    order: int = 1
    lower: str = ""
    upper: str = ""
    point: str = ""
    direction: str = "both"
    variables: str = "x"
    domain: str = "real"
    matrix_a: tuple[tuple[str, ...], ...] = ()
    matrix_b: tuple[tuple[str, ...], ...] = ()
    graph_functions: tuple[str, ...] = ()
    graph_lower: float = -10.0
    graph_upper: float = 10.0
    graph_y_lower: float = -10.0
    graph_y_upper: float = 10.0
    surface_size: int = SURFACE_SIZE
    surface_scene: SurfaceScene | None = None
    surface_parameters: tuple[int, int, int] = DEFAULT_SURFACE_PARAMETERS
    surface_point: tuple[float, float] | None = None
    volume_z: tuple[float, float] = DEFAULT_VOLUME_Z
    explain: bool = False
    angle_mode: str = DEFAULT_ANGLE_MODE
    word_size: int = DEFAULT_WORD_SIZE
    signed: bool = DEFAULT_SIGNED


@dataclass(frozen=True, slots=True)
class CalculationResult:
    status: CalculationStatus
    text: str
    formatted: str = ""
    latex: str = ""
    note: str = ""
    graph_series: tuple[GraphSeries, ...] = ()
    graph_landmarks: tuple[GraphLandmark, ...] = ()
    surface: Geometry3D | None = None
    matrix_values: tuple[tuple[str, ...], ...] = ()
    surface_differential: SurfaceDifferential | None = None
    derivation: Derivation | None = None
    decimal: str = ""
    reuse_expression: str = ""
    complex_parts: tuple[str, ...] = ()


def calculate(request: CalculationRequest) -> CalculationResult:
    """Translate domain errors to UI-independent results."""
    try:
        validate_angle_mode(request.angle_mode)
        validate_word_settings(request.word_size, request.signed)
        if request.operation is not CalculationOperation.PROGRAMMER and (
            request.word_size != DEFAULT_WORD_SIZE or request.signed != DEFAULT_SIGNED
        ):
            raise InvalidExpression("Word settings require programmer mode.")
        if (
            request.angle_mode != DEFAULT_ANGLE_MODE
            and request.operation is not CalculationOperation.SCIENTIFIC
        ):
            raise InvalidExpression("Angle modes apply only to scientific calculations.")
        if request.explain and request.operation not in SUPPORTED_OPERATIONS:
            raise InvalidExpression("Steps are not available for this operation.")
        trace = (
            []
            if request.explain and request.operation == CalculationOperation.NUMERIC_ROOT
            else None
        )
        status = CalculationStatus.EXACT
        note = ""
        decimal = ""
        complex_parts = ()
        if request.operation.value in {op.value for op in GraphCalculusOperation}:
            if (
                request.operation is CalculationOperation.GRAPH_AREA
                and len(request.graph_functions) != 1
            ):
                raise InvalidExpression("Choose exactly two explicit functions for area.")
            outcome = visual_calculus(
                request.expression,
                GraphCalculusOperation(request.operation),
                request.graph_lower,
                request.graph_upper,
                order=request.order,
                point=request.point,
                lower=request.lower,
                upper=request.upper,
                second=request.graph_functions[0]
                if request.operation is CalculationOperation.GRAPH_AREA
                else "",
            )
            if len(outcome.text) > MAX_RESULT_TEXT:
                raise CalculationLimit("Visual calculus result exceeds its display budget.")
            return CalculationResult(
                CalculationStatus.APPROXIMATE,
                outcome.text,
                note=outcome.note[:MAX_NOTE],
                graph_series=outcome.series,
            )
        if request.operation is CalculationOperation.GRAPH_ANALYSIS:
            points, partial = analyze_graph(
                request.graph_functions, request.graph_lower, request.graph_upper
            )
            note = "Isolated roots, intersections and strict interior extrema in the x range."
            if any(point.approximate for point in points):
                note += " Points marked ≈ are numerical estimates."
            if partial:
                note += (
                    " Partial analysis: numerical crossings may miss tangencies; "
                    "unsupported, non-isolated or over-budget cases omitted."
                )
            return CalculationResult(
                CalculationStatus.APPROXIMATE,
                f"{len(points)} graph landmarks",
                note=note,
                graph_landmarks=points,
            )
        if request.operation is CalculationOperation.SURFACE_CALCULUS:
            outcome = evaluate_surface_calculus(
                request.expression, request.surface_point, request.surface_parameters
            )
            if len(outcome.text) > MAX_RESULT_TEXT:
                raise CalculationLimit("Surface calculus result exceeds the display budget.")
            return CalculationResult(
                CalculationStatus.EXACT,
                outcome.text,
                note=outcome.note,
                surface_differential=outcome.differential,
            )
        if request.operation is CalculationOperation.SURFACE:
            if request.surface_scene is not None:
                raise InvalidExpression("Load the scene into 3D graphing before sampling.")
            if parametric_kind(request.expression):
                mesh = sample_parametric_geometry(
                    request.expression,
                    (
                        request.graph_lower,
                        request.graph_upper,
                        request.graph_y_lower,
                        request.graph_y_upper,
                    ),
                    size=request.surface_size,
                    parameters=request.surface_parameters,
                )
                label = "segments" if mesh.kind == "curve" else "triangles"
                grid = str(mesh.resolution) if mesh.kind == "curve" else f"{mesh.resolution}²"
                return CalculationResult(
                    CalculationStatus.APPROXIMATE,
                    "Sampled 3D parametric geometry",
                    note=f"{len(mesh.elements)} {label} · {grid} parameter samples. "
                    "Unresolved or out-of-bounds pieces omitted.",
                    surface=mesh,
                )
            if is_implicit_surface(request.expression):
                mesh = sample_volume_surface(
                    request.expression,
                    (
                        request.graph_lower,
                        request.graph_upper,
                        request.graph_y_lower,
                        request.graph_y_upper,
                    ),
                    request.volume_z,
                    size=request.surface_size,
                    parameters=request.surface_parameters,
                )
                return CalculationResult(
                    CalculationStatus.APPROXIMATE,
                    "Sampled implicit 3D surface",
                    note=f"{len(mesh.faces)} triangles · {mesh.resolution}³ volume grid. "
                    "Approximate crossing surface; unresolved regions omitted.",
                    surface=mesh,
                )
            mesh = sample_surface(
                request.expression,
                request.graph_lower,
                request.graph_upper,
                request.graph_y_lower,
                request.graph_y_upper,
                size=request.surface_size,
                parameters=request.surface_parameters,
            )
            count = sum(sum(row) for row in mesh.cells)
            return CalculationResult(
                CalculationStatus.APPROXIMATE,
                "Sampled 3D surface",
                note=f"{count} resolved cells. Numerical mesh; unresolved cells omitted.",
                surface=mesh,
            )
        if request.operation is CalculationOperation.GRAPH:
            series = sample_graph(
                request.graph_functions,
                request.graph_lower,
                request.graph_upper,
                request.graph_y_lower,
                request.graph_y_upper,
            )
            note = "Numerical samples, not an exact or complete description of the function."
            if any(
                curve.relation not in ("function", "parametric", "polar", "piecewise")
                for curve in series
            ):
                note = "Approximate relation grid; small features or isolated points may be missed."
            if any(curve.relation == "parametric" for curve in series):
                note += " Parametric paths use their own t intervals."
            if any(curve.relation == "polar" for curve in series):
                note += " Polar paths use their own angular intervals (radians)."
            if any(curve.relation == "piecewise" for curve in series):
                note += " Open circles are excluded endpoints; filled circles are included."
            if any(curve.error for curve in series):
                note += " Some functions could not be plotted."
            if any(curve.underresolved for curve in series):
                note += " Some intervals could not be resolved within the sampling budget."
            return CalculationResult(
                CalculationStatus.APPROXIMATE,
                "Sampled graph",
                note=note,
                graph_series=series,
            )
        if request.operation is CalculationOperation.ARITHMETIC:
            exact = evaluate_arithmetic(request.expression)
        elif request.operation is CalculationOperation.SCIENTIFIC:
            exact = scientific_value(request.expression, request.angle_mode)
            decimal = cached_decimal(exact)
            note = scientific_note(exact, decimal)
        elif request.operation is CalculationOperation.CALCULATOR_COMPLEX:
            exact = complex_calculator_value(request.expression)
            real, imag = exact.as_real_imag()
            complex_parts = (str(real), str(imag), cached_decimal(real), cached_decimal(imag))
            if any(len(part) > MAX_RESULT_TEXT for part in complex_parts[:2]):
                raise CalculationLimit("Complex components exceed the display budget.")
            note = complex_polar_note(exact)
            if len(note) > MAX_NOTE:
                note = "Polar representation exceeds the display budget."
        elif request.operation is CalculationOperation.PROGRAMMER:
            value, note = evaluate_programmer(request.expression, request.word_size, request.signed)
            exact = Integer(value)
        elif request.operation.value in {operation.value for operation in AdvancedOperation}:
            exact, note, approximate = evaluate_advanced(
                request.expression,
                AdvancedOperation(request.operation),
                variable=request.variable,
                order=request.order,
                lower=request.lower,
                upper=request.upper,
                point=request.point,
                trace=trace,
            )
            if approximate:
                status = CalculationStatus.APPROXIMATE
        elif request.operation is CalculationOperation.CANCEL_RATIONAL:
            exact, note = simplify_rational(request.expression)
            if note:
                status = CalculationStatus.CONDITIONAL
        elif request.operation is CalculationOperation.SUBSTITUTE:
            exact = substitute_polynomial(request.expression, request.variable, request.point)
            note = f"Substituted {request.variable} = {request.point} exactly."
        elif request.operation.value in {operation.value for operation in AlgebraOperation}:
            exact = evaluate_algebra(request.expression, AlgebraOperation(request.operation))
            note = {
                CalculationOperation.SIMPLIFY: "Combined like terms and extracted common factors.",
                CalculationOperation.EXPAND: "Expanded products and collected like terms.",
                CalculationOperation.FACTOR: "Factored over the rational numbers.",
            }[request.operation]
        elif request.operation.value in {operation.value for operation in EquationOperation}:
            exact, note = solve_equations(
                request.expression,
                EquationOperation(request.operation),
                request.variables,
                request.domain,
            )
        elif request.operation.value in {operation.value for operation in MatrixOperation}:
            exact, note = calculate_matrix(
                MatrixOperation(request.operation),
                request.matrix_a,
                request.matrix_b,
                order=request.order,
            )
        else:
            outcome = evaluate_calculus(
                request.expression,
                CalculusOperation(request.operation),
                variable=request.variable,
                order=request.order,
                lower=request.lower,
                upper=request.upper,
                point=request.point,
                direction=request.direction,
            )
            exact = outcome.expression
            status = CalculationStatus(outcome.state)
            note = outcome.note
        text = str(exact)
        if len(text) > MAX_RESULT_TEXT:
            raise CalculationLimit("Result exceeds the display size limit.")
        # Formatting is optional; a printer failure must not erase correct mathematics.
        formatted = (
            _format_optional(
                lambda: pretty(exact, use_unicode=True, wrap_line=False), MAX_FORMATTED
            )
            if len(text) <= 512
            else ""
        )
        if request.operation.value in {op.value for op in NAMED_RESULTS}:
            names = NAMED_RESULTS[AdvancedOperation(request.operation)]
            formatted = _format_optional(
                lambda: "\n".join(
                    f"{name}: {'undefined' if str(value) == 'nan' else value}"
                    for name, value in zip(names, exact, strict=True)
                ),
                MAX_FORMATTED,
            )
        tex = _format_optional(lambda: latex(exact), MAX_LATEX)
        derivation = None
        if request.explain:
            try:
                if request.operation in (
                    CalculationOperation.NUMERIC_ROOT,
                    CalculationOperation.NUMERIC_INTEGRAL,
                    CalculationOperation.NUMERIC_DEFINITE_INTEGRAL,
                ):
                    from mathforge.engine.steps.numerical_steps import explain_numerical

                    derivation = explain_numerical(request, exact, status, note, trace)
                elif request.operation in (
                    CalculationOperation.SOLVE,
                    CalculationOperation.SOLVE_RATIONAL,
                ):
                    from mathforge.engine.steps.equations import explain_equation

                    derivation = explain_equation(request, exact, note)
                elif request.operation in (
                    CalculationOperation.LINEAR_SYSTEM,
                    CalculationOperation.RREF,
                    CalculationOperation.RANK,
                    CalculationOperation.INVERSE,
                ):
                    from mathforge.engine.steps.row_reduction import explain_rows

                    derivation = explain_rows(request, exact, note)
                elif request.operation.value in {op.value for op in MatrixOperation}:
                    from mathforge.engine.steps.matrix_steps import explain_matrix

                    derivation = explain_matrix(request, exact, note)
                elif request.operation.value in {op.value for op in AlgebraOperation}:
                    from mathforge.engine.steps.algebra_steps import explain_algebra

                    derivation = explain_algebra(request, exact, note)
                elif request.operation.value in {op.value for op in AdvancedOperation}:
                    from mathforge.engine.steps.advanced_steps import explain_advanced

                    derivation = explain_advanced(request, exact, note)
                else:
                    from mathforge.engine.steps.calculus_steps import explain_calculus

                    derivation = explain_calculus(request, exact, status, note)
            except Exception:
                logger.exception("Optional derivation generation failed")
                derivation = Derivation(
                    "unsupported", note="A verified explanation could not be generated."
                )
        return CalculationResult(
            status,
            text,
            formatted,
            tex,
            note,
            derivation=derivation,
            decimal=decimal,
            reuse_expression=checked_reusable_value(exact)
            if request.operation
            in (
                CalculationOperation.ARITHMETIC,
                CalculationOperation.SCIENTIFIC,
                CalculationOperation.PROGRAMMER,
            )
            else checked_complex_reuse(exact)
            if request.operation is CalculationOperation.CALCULATOR_COMPLEX
            else "",
            complex_parts=complex_parts,
            matrix_values=rational_matrix_values(exact)
            if request.operation.value in {op.value for op in MatrixOperation}
            else (),
        )
    except InvalidExpression as error:
        return CalculationResult(CalculationStatus.INVALID, str(error))
    except UndefinedExpression as error:
        return CalculationResult(CalculationStatus.UNDEFINED, str(error))
    except CalculationLimit as error:
        return CalculationResult(CalculationStatus.LIMIT, str(error))
    except MemoryError:
        return CalculationResult(CalculationStatus.LIMIT, "Calculation exhausted memory.")
    except Exception:
        logger.exception("Unexpected calculation failure")
        return CalculationResult(CalculationStatus.FAILED, "Unexpected calculation error.")


def _format_optional(printer, budget: int) -> str:
    try:
        output = printer()
        return output if len(output) <= budget else ""
    except MemoryError:
        raise
    except Exception:
        logger.warning("Optional result formatting failed.")
        return ""
