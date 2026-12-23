"""Stable saved-request format, independent of the worker transport.

Legacy worker-v3 and saved documents have frozen field limits.
Document v2 adds the scientific operation without changing the legacy reader.
Changing the worker protocol must not change these readers.
"""

import json
import math
from dataclasses import asdict

from mathforge.application.calculator import CalculationOperation, CalculationRequest
from mathforge.engine.graph_relations import is_relation
from mathforge.engine.graphing import (
    is_parametric,
    is_polar,
    validate_viewport,
    validate_y_viewport,
)
from mathforge.engine.piecewise import is_piecewise
from mathforge.engine.programmer import DEFAULT_SIGNED, DEFAULT_WORD_SIZE, validate_word_settings
from mathforge.engine.scientific import ANGLE_MODES, DEFAULT_ANGLE_MODE
from mathforge.engine.surfaces import (
    DEFAULT_SURFACE_PARAMETERS,
    DEFAULT_VOLUME_Z,
    MAX_SURFACES,
    SURFACE_COLORS,
    SURFACE_OPACITIES,
    SURFACE_SIZE,
    SURFACE_SIZES,
    SurfaceScene,
    SurfaceSpec,
    is_implicit_surface,
    parametric_kind,
    validate_surface_parameters,
)

MAX_LEGACY_BYTES = 16 * 1024
MAX_SAVED_BYTES = MAX_LEGACY_BYTES + 64
DOCUMENT_VERSION = 1
SCIENTIFIC_DOCUMENT_VERSION = 2
EXTENDED_GRAPH_DOCUMENT_VERSION = 3
RELATION_DOCUMENT_VERSION = 4
PARAMETRIC_DOCUMENT_VERSION = 5
POLAR_DOCUMENT_VERSION = 6
PIECEWISE_DOCUMENT_VERSION = 7
ALGEBRA_DOCUMENT_VERSION = 8
CALCULUS_DOCUMENT_VERSION = 9
EQUATIONS_DOCUMENT_VERSION = 10
MATRIX_DOCUMENT_VERSION = 11
ADVANCED_DOCUMENT_VERSION = 12
SURFACE_DOCUMENT_VERSION = 13
PARAMETER_SURFACE_DOCUMENT_VERSION = 14
VOLUME_SURFACE_DOCUMENT_VERSION = 15
PARAMETRIC_SURFACE_DOCUMENT_VERSION = 16
ANGLE_DOCUMENT_VERSION = 17
CALCULATOR_MODES_DOCUMENT_VERSION = 18
_WORD_FIELDS = frozenset(("word_size", "signed"))
_ADVANCED_V12_OPERATIONS = frozenset(
    (
        "vector_angle",
        "vector_project",
        "vector_unit",
        "complex_conjugate",
        "complex_polar",
        "sample_statistics",
        "linear_regression",
        "binomial_pmf",
        "binomial_cdf",
        "polynomial_interpolation",
    )
)
_Y_FIELDS = frozenset(("graph_y_lower", "graph_y_upper"))
LEGACY_VERSION = 3
_TEXT_FIELDS = (
    "expression",
    "variable",
    "lower",
    "upper",
    "point",
    "direction",
    "variables",
    "domain",
)
_FIELDS = frozenset(
    (
        *_TEXT_FIELDS,
        "operation",
        "order",
        "matrix_a",
        "matrix_b",
        "graph_functions",
        "graph_lower",
        "graph_upper",
    )
)
_OPERATIONS = frozenset(
    """
arithmetic simplify expand factor derivative antiderivative definite_integral limit
limit_lhopital solve linear_system matrix_add matrix_subtract matrix_multiply transpose
determinant inverse rank rref eigenvalues eigenvectors graph taylor sequence summation
vector_dot vector_cross vector_norm complex combinations permutations statistics
numeric_integral numeric_root
""".split()
)


class SavedRequestError(ValueError):
    """A saved request cannot be safely decoded or encoded."""


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SavedRequestError("Duplicate saved JSON key.")
        result[key] = value
    return result


def _constant(value):
    raise SavedRequestError("Nonstandard saved JSON constant.")


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise SavedRequestError("Invalid saved text field.")


def _request(
    data,
    *,
    scientific: bool = False,
    angle: bool = False,
    calculator_modes: bool = False,
    extended_graph: bool = False,
    relations: bool = False,
    parametric: bool = False,
    polar: bool = False,
    piecewise: bool = False,
    algebra: bool = False,
    calculus: bool = False,
    equations: bool = False,
    matrix: bool = False,
    advanced: bool = False,
):
    polar = polar or piecewise
    parametric = parametric or polar
    relations = relations or parametric
    expected = (_FIELDS | _Y_FIELDS if relations else _FIELDS) | (
        {"angle_mode"} if angle else set()
    )
    if calculator_modes:
        expected |= _WORD_FIELDS
    if not isinstance(data, dict) or set(data) != expected:
        raise SavedRequestError("Unexpected or missing saved request fields.")
    if angle and data["angle_mode"] not in ANGLE_MODES:
        raise SavedRequestError("Invalid saved calculator angle mode.")
    scientific = scientific or angle
    for name in _TEXT_FIELDS:
        _text(data[name], 512)
    operations = (
        frozenset(("calculator_complex", "programmer"))
        if calculator_modes
        else frozenset(("scientific",))
        if scientific
        else frozenset(("cancel_rational", "substitute"))
        if algebra
        else frozenset(("derivative_at", "numeric_definite_integral"))
        if calculus
        else frozenset(("solve_rational",))
        if equations
        else frozenset(
            (
                "matrix_trace",
                "matrix_power",
                "matrix_characteristic",
                "matrix_nullspace",
                "matrix_columnspace",
                "matrix_rowspace",
                "matrix_solve",
                "matrix_lu",
            )
        )
        if matrix
        else _ADVANCED_V12_OPERATIONS
        if advanced
        else frozenset(("graph",))
        if extended_graph or relations
        else _OPERATIONS
    )
    if not isinstance(data["operation"], str) or data["operation"] not in operations:
        raise SavedRequestError("Unsupported saved operation.")
    if calculator_modes:
        validate_word_settings(data["word_size"], data["signed"])
        if data["operation"] != "programmer" and (
            data["word_size"] != DEFAULT_WORD_SIZE or data["signed"] != DEFAULT_SIGNED
        ):
            raise SavedRequestError("Word settings require programmer mode.")
    if type(data["order"]) is not int or not 1 <= data["order"] <= 10:
        raise SavedRequestError("Invalid saved order.")
    matrices = {}
    for name in ("matrix_a", "matrix_b"):
        matrix = data[name]
        if not isinstance(matrix, list | tuple) or len(matrix) > 6:
            raise SavedRequestError("Invalid saved matrix.")
        for row in matrix:
            if not isinstance(row, list | tuple) or len(row) > 6:
                raise SavedRequestError("Invalid saved matrix row.")
            for cell in row:
                _text(cell, 96)
        matrices[name] = tuple(tuple(row) for row in matrix)
    functions = data["graph_functions"]
    if not isinstance(functions, list | tuple) or len(functions) > (
        10 if extended_graph or relations else 4
    ):
        raise SavedRequestError("Invalid saved graph functions.")
    for function in functions:
        _text(function, 512)
    if any(is_piecewise(function) for function in functions) and not piecewise:
        raise SavedRequestError("Piecewise functions require graph document v7.")
    if any(is_polar(function) for function in functions) and not polar:
        raise SavedRequestError("Polar curves require graph document v6.")
    if any(is_parametric(function) for function in functions) and not parametric:
        raise SavedRequestError("Parametric curves require graph document v5.")
    if relations:
        validate_y_viewport(data["graph_y_lower"], data["graph_y_upper"])
    lower, upper = data["graph_lower"], data["graph_upper"]
    for value in (lower, upper):
        if type(value) not in (int, float) or not -10000 <= value <= 10000:
            raise SavedRequestError("Invalid saved graph bounds.")
    if upper - lower < 0.001 and not math.isclose(upper - lower, 0.001, abs_tol=1e-11):
        raise SavedRequestError("Invalid saved graph width.")
    return CalculationRequest(
        **{
            **data,
            **matrices,
            "operation": CalculationOperation(data["operation"]),
            "graph_functions": tuple(functions),
        }
    )


def _surface_scene(data, *, parameters=False, volume=False) -> SurfaceScene:
    expected = {"rows", "bounds", "size", "z_limits"}
    if parameters:
        expected.add("shared_parameters")
    if volume:
        expected.add("volume_z")
    if not isinstance(data, dict) or set(data) != expected:
        raise SavedRequestError("Invalid saved surface scene.")
    rows = data["rows"]
    if not isinstance(rows, list | tuple) or not 1 <= len(rows) <= MAX_SURFACES:
        raise SavedRequestError("Invalid surface count.")
    specs = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != (
            {
                "expression",
                "color",
                "wireframe",
                "visible",
                "opacity",
            }
            | ({"parameters"} if parameters else set())
        ):
            raise SavedRequestError("Invalid surface settings.")
        _text(row["expression"], 512)
        if (
            row["color"] not in SURFACE_COLORS
            or type(row["wireframe"]) is not bool
            or type(row["visible"]) is not bool
            or type(row["opacity"]) not in (int, float)
            or row["opacity"] not in SURFACE_OPACITIES
        ):
            raise SavedRequestError("Invalid surface display settings.")
        bound = row.get("parameters")
        specs.append(
            SurfaceSpec(
                **{
                    **row,
                    "parameters": validate_surface_parameters(bound) if bound is not None else None,
                }
            )
        )
    if not any(row.expression.strip() for row in specs):
        raise SavedRequestError("Enter at least one surface.")
    bounds = data["bounds"]
    if not isinstance(bounds, list | tuple) or len(bounds) != 4:
        raise SavedRequestError("Invalid surface bounds.")
    validate_viewport(*bounds[:2])
    validate_viewport(*bounds[2:])
    size = data["size"]
    if type(size) is not int or size not in SURFACE_SIZES:
        raise SavedRequestError("Invalid surface resolution.")
    z = data["z_limits"]
    if z is not None:
        if not isinstance(z, list | tuple) or len(z) != 2:
            raise SavedRequestError("Invalid surface Z limits.")
        validate_y_viewport(*z)
    volume_z = data.get("volume_z", DEFAULT_VOLUME_Z)
    if not isinstance(volume_z, list | tuple) or len(volume_z) != 2:
        raise SavedRequestError("Invalid volume Z bounds.")
    validate_viewport(*volume_z)
    return SurfaceScene(
        tuple(specs),
        tuple(bounds),
        size,
        tuple(z) if z is not None else None,
        validate_surface_parameters(data.get("shared_parameters", DEFAULT_SURFACE_PARAMETERS)),
        tuple(volume_z),
    )


def _contains_volume_row(scene):
    for row in scene.rows:
        try:
            if is_implicit_surface(row.expression):
                return True
        except ValueError:
            # Draft rows may contain invalid syntax; keep their existing storage behavior.
            pass
    return False


def encode_saved_request(request: CalculationRequest, *, legacy: bool = False) -> bytes:
    """Write an explicit document version, or the original V1 disk representation."""
    try:
        if request.surface_scene is not None:
            if legacy or request != CalculationRequest(
                "", CalculationOperation.SURFACE, surface_scene=request.surface_scene
            ):
                raise SavedRequestError("Invalid surface preset request.")
            scene = _surface_scene(asdict(request.surface_scene), parameters=True, volume=True)
            payload = asdict(scene)
            version = VOLUME_SURFACE_DOCUMENT_VERSION
            if any(parametric_kind(row.expression) for row in scene.rows):
                version = PARAMETRIC_SURFACE_DOCUMENT_VERSION
            elif scene.volume_z == DEFAULT_VOLUME_Z and not _contains_volume_row(scene):
                version = PARAMETER_SURFACE_DOCUMENT_VERSION
                payload.pop("volume_z")
            if (
                version == PARAMETER_SURFACE_DOCUMENT_VERSION
                and scene.shared_parameters == DEFAULT_SURFACE_PARAMETERS
                and all(row.parameters is None for row in scene.rows)
            ):
                version = SURFACE_DOCUMENT_VERSION
                payload.pop("shared_parameters")
                for row in payload["rows"]:
                    row.pop("parameters")
            raw = json.dumps(
                {"document_version": version, "calculation": payload},
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
            if len(raw) > MAX_SAVED_BYTES:
                raise SavedRequestError("Saved scene exceeds its byte budget.")
            return raw
        if (
            request.operation is CalculationOperation.SURFACE_CALCULUS
            or request.surface_point is not None
            or request.volume_z != DEFAULT_VOLUME_Z
            or request.surface_size != SURFACE_SIZE
            or request.surface_parameters != DEFAULT_SURFACE_PARAMETERS
        ):
            raise SavedRequestError("Only complete surface scenes can be saved.")
        data = asdict(request)
        calculator_modes = not legacy and request.operation in (
            CalculationOperation.CALCULATOR_COMPLEX,
            CalculationOperation.PROGRAMMER,
        )
        validate_word_settings(request.word_size, request.signed)
        if not calculator_modes:
            if (request.word_size, request.signed) != (DEFAULT_WORD_SIZE, DEFAULT_SIGNED):
                raise SavedRequestError("Word settings require a calculator modes document.")
            for field in _WORD_FIELDS:
                data.pop(field)
        angle = not legacy and request.operation is CalculationOperation.SCIENTIFIC
        if request.angle_mode not in ANGLE_MODES or (
            not angle and request.angle_mode != DEFAULT_ANGLE_MODE
        ):
            raise SavedRequestError("Invalid saved calculator angle mode.")
        # Keep legacy RAD scientific records byte-compatible with document v2.
        angle = angle and request.angle_mode != DEFAULT_ANGLE_MODE
        if not angle:
            data.pop("angle_mode")
        data.pop("explain")  # Transient educational action, not a saved input.
        data.pop("surface_size")
        data.pop("surface_scene")
        data.pop("surface_parameters")
        data.pop("surface_point")
        data.pop("volume_z")
        piecewise = any(is_piecewise(f) for f in request.graph_functions)
        if piecewise and (legacy or request.operation is not CalculationOperation.GRAPH):
            raise SavedRequestError("Piecewise functions require graph document v7.")
        polar = piecewise or any(is_polar(f) for f in request.graph_functions)
        if polar and (legacy or request.operation is not CalculationOperation.GRAPH):
            raise SavedRequestError("Polar curves require graph document v6.")
        parametric = polar or any(is_parametric(f) for f in request.graph_functions)
        if parametric and (legacy or request.operation is not CalculationOperation.GRAPH):
            raise SavedRequestError("Parametric curves require graph document v5.")
        if legacy and any(is_relation(f) for f in request.graph_functions):
            raise SavedRequestError("Relations require graph document v4.")
        relations = (
            not legacy
            and request.operation is CalculationOperation.GRAPH
            and (
                parametric
                or any(is_relation(f) for f in request.graph_functions)
                or (request.graph_y_lower, request.graph_y_upper) != (-10.0, 10.0)
            )
        )
        if not relations:
            if (request.graph_y_lower, request.graph_y_upper) != (-10.0, 10.0):
                raise SavedRequestError("Nondefault y bounds require graph document v4.")
            for field in _Y_FIELDS:
                data.pop(field)
        # Reject new application fields until an explicit disk adapter is provided.
        scientific = not legacy and request.operation is CalculationOperation.SCIENTIFIC
        algebra = not legacy and request.operation in (
            CalculationOperation.CANCEL_RATIONAL,
            CalculationOperation.SUBSTITUTE,
        )
        calculus = not legacy and request.operation in (
            CalculationOperation.DERIVATIVE_AT,
            CalculationOperation.NUMERIC_DEFINITE_INTEGRAL,
        )
        equations = not legacy and request.operation is CalculationOperation.SOLVE_RATIONAL
        matrix = not legacy and request.operation.value in (
            "matrix_trace",
            "matrix_power",
            "matrix_characteristic",
            "matrix_nullspace",
            "matrix_columnspace",
            "matrix_rowspace",
            "matrix_solve",
            "matrix_lu",
        )
        advanced = not legacy and request.operation.value in _ADVANCED_V12_OPERATIONS
        extended_graph = (
            not legacy
            and request.operation is CalculationOperation.GRAPH
            and len(request.graph_functions) > 4
        )
        payload = asdict(
            _request(
                data,
                scientific=scientific,
                angle=angle,
                calculator_modes=calculator_modes,
                extended_graph=extended_graph,
                relations=relations,
                parametric=parametric,
                polar=polar,
                piecewise=piecewise,
                algebra=algebra,
                calculus=calculus,
                equations=equations,
                matrix=matrix,
                advanced=advanced,
            )
        )
        fields = (_FIELDS | _Y_FIELDS if relations else _FIELDS) | (
            {"angle_mode"} if angle else set()
        )
        if calculator_modes:
            fields |= _WORD_FIELDS
        payload = {key: payload[key] for key in fields}
        envelope = (
            {"version": LEGACY_VERSION, "request": payload}
            if legacy
            else {
                "document_version": CALCULATOR_MODES_DOCUMENT_VERSION
                if calculator_modes
                else PIECEWISE_DOCUMENT_VERSION
                if piecewise
                else ALGEBRA_DOCUMENT_VERSION
                if algebra
                else CALCULUS_DOCUMENT_VERSION
                if calculus
                else EQUATIONS_DOCUMENT_VERSION
                if equations
                else MATRIX_DOCUMENT_VERSION
                if matrix
                else ADVANCED_DOCUMENT_VERSION
                if advanced
                else POLAR_DOCUMENT_VERSION
                if polar
                else PARAMETRIC_DOCUMENT_VERSION
                if parametric
                else RELATION_DOCUMENT_VERSION
                if relations
                else ANGLE_DOCUMENT_VERSION
                if angle
                else SCIENTIFIC_DOCUMENT_VERSION
                if scientific
                else EXTENDED_GRAPH_DOCUMENT_VERSION
                if extended_graph
                else DOCUMENT_VERSION,
                "calculation": payload,
            }
        )
        raw = json.dumps(
            envelope, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
        ).encode("utf-8")
    except (TypeError, ValueError, KeyError, UnicodeError, RecursionError) as error:
        raise SavedRequestError("Cannot encode saved request.") from error
    if len(raw) > (MAX_LEGACY_BYTES if legacy else MAX_SAVED_BYTES):
        raise SavedRequestError("Saved request exceeds its byte budget.")
    return raw


def decode_saved_request(raw: bytes, *, legacy: bool = False) -> CalculationRequest:
    """Read only the expected disk format; never negotiate with the worker."""
    if not isinstance(raw, bytes) or len(raw) > (MAX_LEGACY_BYTES if legacy else MAX_SAVED_BYTES):
        raise SavedRequestError("Invalid saved request size or type.")
    version_key, payload_key, version = (
        ("version", "request", LEGACY_VERSION)
        if legacy
        else ("document_version", "calculation", DOCUMENT_VERSION)
    )
    try:
        envelope = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant
        )
        if (
            not isinstance(envelope, dict)
            or set(envelope) != {version_key, payload_key}
            or type(envelope[version_key]) is not int
            or envelope[version_key]
            not in (
                (version,)
                if legacy
                else (
                    version,
                    SCIENTIFIC_DOCUMENT_VERSION,
                    ANGLE_DOCUMENT_VERSION,
                    CALCULATOR_MODES_DOCUMENT_VERSION,
                    EXTENDED_GRAPH_DOCUMENT_VERSION,
                    RELATION_DOCUMENT_VERSION,
                    PARAMETRIC_DOCUMENT_VERSION,
                    POLAR_DOCUMENT_VERSION,
                    PIECEWISE_DOCUMENT_VERSION,
                    ALGEBRA_DOCUMENT_VERSION,
                    CALCULUS_DOCUMENT_VERSION,
                    EQUATIONS_DOCUMENT_VERSION,
                    MATRIX_DOCUMENT_VERSION,
                    ADVANCED_DOCUMENT_VERSION,
                    SURFACE_DOCUMENT_VERSION,
                    PARAMETER_SURFACE_DOCUMENT_VERSION,
                    VOLUME_SURFACE_DOCUMENT_VERSION,
                    PARAMETRIC_SURFACE_DOCUMENT_VERSION,
                )
            )
        ):
            raise SavedRequestError("Unsupported saved request version.")
        if not legacy and envelope[version_key] in (
            SURFACE_DOCUMENT_VERSION,
            PARAMETER_SURFACE_DOCUMENT_VERSION,
            VOLUME_SURFACE_DOCUMENT_VERSION,
            PARAMETRIC_SURFACE_DOCUMENT_VERSION,
        ):
            return CalculationRequest(
                "",
                CalculationOperation.SURFACE,
                surface_scene=_surface_scene(
                    envelope[payload_key],
                    parameters=envelope[version_key] >= PARAMETER_SURFACE_DOCUMENT_VERSION,
                    volume=envelope[version_key] >= VOLUME_SURFACE_DOCUMENT_VERSION,
                ),
            )
        return _request(
            envelope[payload_key],
            scientific=not legacy and envelope[version_key] == SCIENTIFIC_DOCUMENT_VERSION,
            angle=not legacy and envelope[version_key] == ANGLE_DOCUMENT_VERSION,
            calculator_modes=not legacy
            and envelope[version_key] == CALCULATOR_MODES_DOCUMENT_VERSION,
            extended_graph=not legacy and envelope[version_key] == EXTENDED_GRAPH_DOCUMENT_VERSION,
            relations=not legacy and envelope[version_key] == RELATION_DOCUMENT_VERSION,
            parametric=not legacy and envelope[version_key] == PARAMETRIC_DOCUMENT_VERSION,
            polar=not legacy and envelope[version_key] == POLAR_DOCUMENT_VERSION,
            piecewise=not legacy and envelope[version_key] == PIECEWISE_DOCUMENT_VERSION,
            algebra=not legacy and envelope[version_key] == ALGEBRA_DOCUMENT_VERSION,
            calculus=not legacy and envelope[version_key] == CALCULUS_DOCUMENT_VERSION,
            equations=not legacy and envelope[version_key] == EQUATIONS_DOCUMENT_VERSION,
            matrix=not legacy and envelope[version_key] == MATRIX_DOCUMENT_VERSION,
            advanced=not legacy and envelope[version_key] == ADVANCED_DOCUMENT_VERSION,
        )
    except (ValueError, TypeError, UnicodeError, RecursionError) as error:
        raise SavedRequestError("Invalid saved request.") from error
