"""Versioned, bounded JSON protocol between the desktop and local worker."""

import json
from dataclasses import asdict, fields

from mathforge.application.calculator import (
    MAX_FORMATTED,
    MAX_LATEX,
    MAX_NOTE,
    MAX_RESULT_TEXT,
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)
from mathforge.engine.advanced import complex_reusable_expression
from mathforge.engine.graph_analysis import KINDS, MAX_EXACT_LABEL, MAX_LANDMARKS, GraphLandmark
from mathforge.engine.graph_relations import MAX_RELATION_POINTS, RELATIONS
from mathforge.engine.graphing import (
    MAX_GRAPH_FUNCTIONS,
    MAX_GRAPH_POINTS,
    MAX_X,
    MAX_Y,
    GraphSeries,
    validate_viewport,
    validate_y_viewport,
)
from mathforge.engine.matrices import MAX_CELL_LENGTH, MAX_MATRIX_SIZE, RATIONAL_CELL
from mathforge.engine.piecewise import MAX_PIECEWISE_BRANCHES
from mathforge.engine.programmer import DEFAULT_SIGNED, DEFAULT_WORD_SIZE, validate_word_settings
from mathforge.engine.scientific import (
    ANGLE_MODES,
    DEFAULT_ANGLE_MODE,
    MAX_DECIMAL_TEXT,
    reusable_value,
    valid_decimal_cache,
)
from mathforge.engine.steps.models import (
    MAX_DEPTH,
    MAX_STEP_FORMULA,
    MAX_STEP_TEXT,
    MAX_STEPS,
    SUPPORTED_OPERATIONS,
    Derivation,
    Step,
)
from mathforge.engine.surface_calculus import SurfaceDifferential, validate_surface_point
from mathforge.engine.surfaces import (
    CURVE_SIZES,
    DEFAULT_SURFACE_PARAMETERS,
    DEFAULT_VOLUME_Z,
    MAX_VOLUME_FACES,
    MAX_VOLUME_VERTICES,
    PARAMETRIC_SIZES,
    SURFACE_SIZE,
    SURFACE_SIZES,
    VOLUME_SIZES,
    ParametricMesh,
    SurfaceMesh,
    VolumeMesh,
    parametric_kind,
    validate_surface_parameters,
)

PROTOCOL_VERSION = 29
MAX_REQUEST_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 3 * 1024 * 1024
MAX_STDERR_BYTES = 32 * 1024
MAX_REQUEST_FIELD = 512
GRAPH_WORKER_MAX_JOBS = 64
GRAPH_FRAME_OVERHEAD = 4  # two decimal digits, a colon, and LF
GRAPH_WORKER_OPERATIONS = frozenset(
    {
        CalculationOperation.GRAPH,
        CalculationOperation.SURFACE,
        CalculationOperation.SURFACE_CALCULUS,
        CalculationOperation.GRAPH_ANALYSIS,
        CalculationOperation.GRAPH_DERIVATIVE,
        CalculationOperation.GRAPH_TANGENT,
        CalculationOperation.GRAPH_INTEGRAL,
        CalculationOperation.GRAPH_AREA,
    }
)


class ProtocolError(ValueError):
    """Invalid message structure, encoding or data type."""


class ProtocolLimit(ProtocolError):
    """Message exceeds a configured transport or field budget."""


def encode_graph_frame(sequence: int, payload: bytes, budget: int) -> bytes:
    """Frame one bounded JSON message with a process-local request sequence."""
    if not 1 <= sequence <= GRAPH_WORKER_MAX_JOBS:
        raise ProtocolError("Invalid graph worker sequence.")
    if len(payload) > budget:
        raise ProtocolLimit("Worker message exceeds its byte budget.")
    if not payload or b"\n" in payload or b"\r" in payload:
        raise ProtocolError("Invalid graph worker frame.")
    return str(sequence).encode("ascii") + b":" + payload + b"\n"


def decode_graph_frame(frame: bytes, sequence: int, budget: int) -> bytes:
    if not 1 <= sequence <= GRAPH_WORKER_MAX_JOBS:
        raise ProtocolError("Invalid graph worker sequence.")
    prefix = str(sequence).encode("ascii") + b":"
    if len(frame) > budget + GRAPH_FRAME_OVERHEAD:
        raise ProtocolLimit("Worker frame exceeds its byte budget.")
    if not frame.startswith(prefix) or not frame.endswith(b"\n"):
        raise ProtocolError("Invalid graph worker sequence or frame.")
    payload = frame[len(prefix) : -1]
    if len(payload) > budget:
        raise ProtocolLimit("Worker message exceeds its byte budget.")
    if not payload or b"\n" in payload or b"\r" in payload:
        raise ProtocolError("Invalid graph worker frame.")
    return payload


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError("Duplicate JSON key.")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ProtocolError("Nonstandard JSON constant.")


def _decode(raw: bytes, kind: str, budget: int) -> dict:
    if len(raw) > budget:
        raise ProtocolLimit("Worker message exceeds its byte budget.")
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ProtocolError("Invalid worker JSON message.") from error
    if (
        not isinstance(data, dict)
        or set(data) != {"version", kind}
        or type(data["version"]) is not int
        or data["version"] != PROTOCOL_VERSION
        or not isinstance(data[kind], dict)
    ):
        raise ProtocolError("Unsupported worker protocol envelope.")
    return data[kind]


def _encode(kind: str, payload: dict, budget: int) -> bytes:
    try:
        raw = json.dumps(
            {"version": PROTOCOL_VERSION, kind: payload},
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as error:
        raise ProtocolError("Worker message is not serializable.") from error
    if len(raw) > budget:
        raise ProtocolLimit("Worker message exceeds its byte budget.")
    return raw


def _check_text(value: object, limit: int, field: str) -> None:
    if not isinstance(value, str):
        raise ProtocolError(f"{field} must be text.")
    if len(value) > limit:
        raise ProtocolLimit(f"{field} exceeds its {limit}-character limit.")


def _request(data: dict) -> CalculationRequest:
    if set(data) != {field.name for field in fields(CalculationRequest)}:
        raise ProtocolError("Unexpected or missing request fields.")
    for name in (
        "expression",
        "variable",
        "lower",
        "upper",
        "point",
        "direction",
        "variables",
        "domain",
    ):
        _check_text(data[name], MAX_REQUEST_FIELD, name)
    if type(data["order"]) is not int or not 1 <= data["order"] <= 10:
        raise ProtocolError("Order must be an integer from 1 to 10.")
    try:
        op = CalculationOperation(data["operation"])
    except (ValueError, TypeError) as error:
        raise ProtocolError("Unknown operation.") from error
    if data["angle_mode"] not in ANGLE_MODES or (
        op is not CalculationOperation.SCIENTIFIC and data["angle_mode"] != DEFAULT_ANGLE_MODE
    ):
        raise ProtocolError("Invalid calculator angle mode.")
    try:
        validate_word_settings(data["word_size"], data["signed"])
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    if op is not CalculationOperation.PROGRAMMER and (
        data["word_size"] != DEFAULT_WORD_SIZE or data["signed"] != DEFAULT_SIGNED
    ):
        raise ProtocolError("Word settings require programmer mode.")
    if type(data["explain"]) is not bool or (data["explain"] and op not in SUPPORTED_OPERATIONS):
        raise ProtocolError("Invalid explanation request.")
    size = data["surface_size"]
    if (
        type(size) is not int
        or size not in SURFACE_SIZES
        or (op is not CalculationOperation.SURFACE and size != SURFACE_SIZE)
        or data["surface_scene"] is not None
    ):
        raise ProtocolError("Invalid surface sampling fields.")
    try:
        parameters = validate_surface_parameters(data["surface_parameters"])
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    if (
        op not in (CalculationOperation.SURFACE, CalculationOperation.SURFACE_CALCULUS)
        and parameters != DEFAULT_SURFACE_PARAMETERS
    ):
        raise ProtocolError("Surface parameters require a surface request.")
    volume_z = data["volume_z"]
    if not isinstance(volume_z, tuple | list) or len(volume_z) != 2:
        raise ProtocolError("Invalid volume Z bounds.")
    try:
        validate_viewport(*volume_z)
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    if op is not CalculationOperation.SURFACE and tuple(volume_z) != DEFAULT_VOLUME_Z:
        raise ProtocolError("Volume bounds require a surface request.")
    point = data["surface_point"]
    if op is CalculationOperation.SURFACE_CALCULUS:
        try:
            point = validate_surface_point(point)
        except ValueError as error:
            raise ProtocolError(str(error)) from error
    elif point is not None:
        raise ProtocolError("Surface calculus point requires a calculus request.")
    matrices = {}
    for name in ("matrix_a", "matrix_b"):
        matrix = data[name]
        if not isinstance(matrix, tuple | list):
            raise ProtocolError("Matrix must be an array of rows.")
        if len(matrix) > MAX_MATRIX_SIZE:
            raise ProtocolLimit("Too many matrix rows.")
        for row in matrix:
            if not isinstance(row, tuple | list):
                raise ProtocolError("Matrix row must be an array.")
            if len(row) > MAX_MATRIX_SIZE:
                raise ProtocolLimit("Too many matrix columns.")
            for cell in row:
                _check_text(cell, MAX_CELL_LENGTH, name)
        matrices[name] = tuple(tuple(row) for row in matrix)
    functions = data["graph_functions"]
    if not isinstance(functions, tuple | list):
        raise ProtocolError("Graph functions must be an array.")
    if len(functions) > MAX_GRAPH_FUNCTIONS:
        raise ProtocolLimit("Too many graph functions.")
    for function in functions:
        _check_text(function, MAX_REQUEST_FIELD, "Graph function")
    try:
        validate_viewport(data["graph_lower"], data["graph_upper"])
        validate_y_viewport(data["graph_y_lower"], data["graph_y_upper"])
        if op is CalculationOperation.SURFACE:
            validate_viewport(data["graph_y_lower"], data["graph_y_upper"])
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    return CalculationRequest(
        **{
            **data,
            **matrices,
            "operation": op,
            "graph_functions": tuple(functions),
            "surface_parameters": parameters,
            "surface_point": point,
            "volume_z": tuple(volume_z),
        }
    )


def _result(data: dict) -> CalculationResult:
    if set(data) != {field.name for field in fields(CalculationResult)}:
        raise ProtocolError("Unexpected or missing result fields.")
    for name, budget in (
        ("text", MAX_RESULT_TEXT),
        ("formatted", MAX_FORMATTED),
        ("latex", MAX_LATEX),
        ("note", MAX_NOTE),
        ("decimal", MAX_DECIMAL_TEXT),
        ("reuse_expression", MAX_REQUEST_FIELD),
    ):
        _check_text(data[name], budget, name)
    if not data["text"].strip():
        raise ProtocolError("Result text must not be empty.")
    try:
        status = CalculationStatus(data["status"])
    except (ValueError, TypeError) as error:
        raise ProtocolError("Unknown calculation status.") from error
    series = _graph_series(data["graph_series"])
    if series and status is not CalculationStatus.APPROXIMATE:
        raise ProtocolError("Graph payload does not match its result status.")
    landmarks = _landmarks(data["graph_landmarks"])
    if landmarks and (series or status is not CalculationStatus.APPROXIMATE):
        raise ProtocolError("Landmarks do not match the result status or payload.")
    surface = _surface(data["surface"])
    if surface is not None and (series or landmarks or status is not CalculationStatus.APPROXIMATE):
        raise ProtocolError("Surface payload does not match its result status.")
    differential = data["surface_differential"]
    if differential is not None:
        if (
            status is not CalculationStatus.EXACT
            or series
            or landmarks
            or surface
            or data["matrix_values"]
            or not isinstance(differential, dict)
            or set(differential) != {"x", "y", "z", "dx", "dy"}
        ):
            raise ProtocolError("Invalid surface differential payload.")
        try:
            validate_surface_point((differential["x"], differential["y"]))
        except ValueError as error:
            raise ProtocolError(str(error)) from error
        if any(
            type(v) not in (int, float) or not -MAX_Y <= v <= MAX_Y for v in differential.values()
        ):
            raise ProtocolError("Invalid surface differential values.")
        differential = SurfaceDifferential(**differential)
    matrix_values = _matrix_result(data["matrix_values"])
    if matrix_values and (status is not CalculationStatus.EXACT or series or landmarks or surface):
        raise ProtocolError("Matrix payload does not match its result status.")
    if matrix_values:
        expected = (
            "Matrix([" + ", ".join("[" + ", ".join(row) + "]" for row in matrix_values) + "])"
        )
        if data["text"] != expected:
            raise ProtocolError("Matrix result cells do not match result text.")
    if data["decimal"] and (
        status is not CalculationStatus.EXACT
        or series
        or landmarks
        or surface
        or differential
        or matrix_values
        or not valid_decimal_cache(data["decimal"])
    ):
        raise ProtocolError("Invalid cached decimal result.")
    parts = data["complex_parts"]
    if not isinstance(parts, tuple | list) or len(parts) not in (0, 4):
        raise ProtocolError("Invalid complex components.")
    if parts:
        if (
            status is not CalculationStatus.EXACT
            or series
            or landmarks
            or surface
            or differential
            or matrix_values
            or data["decimal"]
        ):
            raise ProtocolError("Unexpected complex components.")
        for part in parts[:2]:
            _check_text(part, MAX_RESULT_TEXT, "Complex component")
            if not part.strip():
                raise ProtocolError("Missing complex component.")
        for part in parts[2:]:
            _check_text(part, MAX_DECIMAL_TEXT, "Complex decimal")
            if part and not valid_decimal_cache(part):
                raise ProtocolError("Invalid complex decimal.")
    if data["reuse_expression"] and (
        status is not CalculationStatus.EXACT
        or series
        or landmarks
        or surface
        or differential
        or matrix_values
        or data["reuse_expression"]
        != (complex_reusable_expression(data["text"]) if parts else reusable_value(data["text"]))
    ):
        raise ProtocolError("Invalid exact reuse expression.")
    derivation = _derivation(data["derivation"])
    if derivation is not None and (series or landmarks or surface or differential):
        raise ProtocolError("Unexpected derivation alongside another payload.")
    if (
        derivation is not None
        and derivation.status == "approximate"
        and status != CalculationStatus.APPROXIMATE
    ):
        raise ProtocolError("Approximate derivation requires an approximate result.")
    if (
        derivation is not None
        and derivation.status == "complete"
        and status
        not in (
            CalculationStatus.EXACT,
            CalculationStatus.CONDITIONAL,
        )
        and not (status is CalculationStatus.DIVERGENT and data["text"] in ("oo", "-oo"))
    ):
        raise ProtocolError("Complete derivation requires a symbolic result.")
    return CalculationResult(
        **{
            **data,
            "status": status,
            "graph_series": series,
            "graph_landmarks": landmarks,
            "surface": surface,
            "matrix_values": matrix_values,
            "surface_differential": differential,
            "derivation": derivation,
            "complex_parts": tuple(parts),
        }
    )


def _derivation(raw):
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"status", "steps", "note"}:
        raise ProtocolError("Invalid derivation payload.")
    if raw["status"] not in ("complete", "approximate", "unsupported"):
        raise ProtocolError("Invalid derivation status.")
    _check_text(raw["note"], MAX_STEP_TEXT, "Derivation note")
    steps = raw["steps"]
    if not isinstance(steps, tuple | list) or len(steps) > MAX_STEPS:
        raise ProtocolLimit("Invalid step count.")
    if bool(steps) != (raw["status"] in ("complete", "approximate")):
        raise ProtocolError("Derivation status does not match its steps.")
    result = []
    for item in steps:
        if not isinstance(item, dict) or set(item) != {f.name for f in fields(Step)}:
            raise ProtocolError("Invalid step fields.")
        for field, budget in (
            ("rule", 64),
            ("title", 128),
            ("explanation", MAX_STEP_TEXT),
            ("formula", MAX_STEP_FORMULA),
            ("text", MAX_STEP_TEXT),
        ):
            _check_text(item[field], budget, field)
            if not item[field]:
                raise ProtocolError("Empty step field.")
        if type(item["depth"]) is not int or not 0 <= item["depth"] <= MAX_DEPTH:
            raise ProtocolError("Invalid step depth.")
        if item["depth"] > (result[-1].depth + 1 if result else 0):
            raise ProtocolError("Invalid step nesting.")
        result.append(Step(**item))
    return Derivation(raw["status"], tuple(result), raw["note"])


def _matrix_result(raw):
    if not isinstance(raw, tuple | list) or len(raw) > MAX_MATRIX_SIZE:
        raise ProtocolError("Invalid result matrix.")
    if not raw:
        return ()
    width = len(raw[0]) if isinstance(raw[0], tuple | list) else 0
    if not 1 <= width <= MAX_MATRIX_SIZE:
        raise ProtocolError("Invalid result matrix width.")
    total = 0
    for row in raw:
        if not isinstance(row, tuple | list) or len(row) != width:
            raise ProtocolError("Invalid result matrix row.")
        for cell in row:
            _check_text(cell, MAX_RESULT_TEXT, "Result matrix cell")
            if RATIONAL_CELL.fullmatch(cell) is None:
                raise ProtocolError("Result matrix cells must be canonical rational strings.")
            total += len(cell)
    if total > MAX_RESULT_TEXT:
        raise ProtocolLimit("Result matrix exceeds its text budget.")
    return tuple(tuple(row) for row in raw)


def _surface(raw):
    if raw is None:
        return None
    if isinstance(raw, dict) and set(raw) == {
        "expression",
        "bounds",
        "kind",
        "resolution",
        "vertices",
        "elements",
    }:
        return _parametric_mesh(raw)
    if isinstance(raw, dict) and set(raw) == {
        "expression",
        "bounds",
        "z_bounds",
        "resolution",
        "vertices",
        "faces",
    }:
        return _volume_mesh(raw)
    if not isinstance(raw, dict) or set(raw) != {"expression", "bounds", "values", "cells"}:
        raise ProtocolError("Invalid surface mesh.")
    _check_text(raw["expression"], MAX_REQUEST_FIELD, "Surface expression")
    bounds = raw["bounds"]
    if not isinstance(bounds, tuple | list) or len(bounds) != 4:
        raise ProtocolError("Invalid surface bounds.")
    try:
        validate_viewport(*bounds[:2])
        validate_viewport(*bounds[2:])
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    values, cells = raw["values"], raw["cells"]
    if not isinstance(values, tuple | list) or len(values) not in SURFACE_SIZES:
        raise ProtocolError("Invalid surface vertex grid.")
    size = len(values)
    for row in values:
        if not isinstance(row, tuple | list) or len(row) != size:
            raise ProtocolError("Invalid surface vertex row.")
        for value in row:
            if value is not None and (
                type(value) not in (int, float) or not -MAX_Y <= value <= MAX_Y
            ):
                raise ProtocolError("Invalid surface vertex.")
    if not isinstance(cells, tuple | list) or len(cells) != size - 1:
        raise ProtocolError("Invalid surface cell grid.")
    for i, row in enumerate(cells):
        if not isinstance(row, tuple | list) or len(row) != size - 1:
            raise ProtocolError("Invalid surface cell row.")
        for j, cell in enumerate(row):
            if type(cell) is not bool or (
                cell
                and any(
                    values[r][c] is None
                    for r, c in ((i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1))
                )
            ):
                raise ProtocolError("Invalid surface cell.")
    if not any(any(row) for row in cells):
        raise ProtocolError("Surface mesh contains no resolved cells.")
    return SurfaceMesh(
        raw["expression"], tuple(bounds), tuple(map(tuple, values)), tuple(map(tuple, cells))
    )


def _parametric_mesh(raw):
    _check_text(raw["expression"], MAX_REQUEST_FIELD, "Parametric expression")
    bounds = raw["bounds"]
    if not isinstance(bounds, tuple | list) or len(bounds) != 4:
        raise ProtocolError("Invalid parametric world bounds.")
    try:
        validate_viewport(*bounds[:2])
        validate_viewport(*bounds[2:])
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    kind, n = raw["kind"], raw["resolution"]
    if kind not in ("param", "curve") or kind != parametric_kind(raw["expression"]):
        raise ProtocolError("Invalid parametric geometry kind.")
    curve = kind == "curve"
    sizes = CURVE_SIZES if curve else PARAMETRIC_SIZES
    if type(n) is not int or n not in sizes.values():
        raise ProtocolError("Invalid parametric resolution.")
    vertices, elements = raw["vertices"], raw["elements"]
    width = 2 if curve else 3
    if not isinstance(vertices, tuple | list) or not width <= len(vertices) <= (
        n if curve else n * n
    ):
        raise ProtocolError("Invalid parametric vertex count.")
    if not isinstance(elements, tuple | list) or not 1 <= len(elements) <= (
        n - 1 if curve else 2 * (n - 1) ** 2
    ):
        raise ProtocolError("Invalid parametric element count.")
    limits = (bounds[:2], bounds[2:], (-MAX_Y, MAX_Y))
    for vertex in vertices:
        if (
            not isinstance(vertex, list | tuple)
            or len(vertex) != 3
            or any(
                type(v) not in (float, int) or not lo <= v <= hi
                for v, (lo, hi) in zip(vertex, limits, strict=True)
            )
        ):
            raise ProtocolError("Invalid parametric vertex.")
    for element in elements:
        if (
            not isinstance(element, tuple | list)
            or len(element) != width
            or any(type(i) is not int or not 0 <= i < len(vertices) for i in element)
            or len(set(element)) != width
        ):
            raise ProtocolError("Invalid parametric element.")
    return ParametricMesh(
        raw["expression"],
        tuple(bounds),
        kind,
        n,
        tuple(map(tuple, vertices)),
        tuple(map(tuple, elements)),
    )


def _volume_mesh(raw):
    _check_text(raw["expression"], MAX_REQUEST_FIELD, "Volume expression")
    bounds, z = raw["bounds"], raw["z_bounds"]
    if (
        not isinstance(bounds, tuple | list)
        or len(bounds) != 4
        or not isinstance(z, tuple | list)
        or len(z) != 2
    ):
        raise ProtocolError("Invalid volume bounds.")
    try:
        for pair in (bounds[:2], bounds[2:], z):
            validate_viewport(*pair)
    except ValueError as error:
        raise ProtocolError(str(error)) from error
    n = raw["resolution"]
    if type(n) is not int or n not in VOLUME_SIZES.values():
        raise ProtocolError("Invalid volume resolution.")
    vertices, faces = raw["vertices"], raw["faces"]
    if not isinstance(vertices, tuple | list) or not 3 <= len(vertices) <= MAX_VOLUME_VERTICES:
        raise ProtocolError("Invalid volume vertex count.")
    if not isinstance(faces, tuple | list) or not 1 <= len(faces) <= MAX_VOLUME_FACES:
        raise ProtocolError("Invalid volume face count.")
    limits = (bounds[:2], bounds[2:], z)
    for vertex in vertices:
        if (
            not isinstance(vertex, list | tuple)
            or len(vertex) != 3
            or any(
                type(v) not in (float, int) or not lo <= v <= hi
                for v, (lo, hi) in zip(vertex, limits, strict=True)
            )
        ):
            raise ProtocolError("Invalid volume vertex.")
    for face in faces:
        if (
            not isinstance(face, list | tuple)
            or len(face) != 3
            or any(type(i) is not int or not 0 <= i < len(vertices) for i in face)
            or len(set(face)) != 3
        ):
            raise ProtocolError("Invalid volume face.")
    return VolumeMesh(
        raw["expression"],
        tuple(bounds),
        tuple(z),
        n,
        tuple(map(tuple, vertices)),
        tuple(map(tuple, faces)),
    )


def _landmarks(raw):
    if not isinstance(raw, tuple | list) or len(raw) > MAX_LANDMARKS:
        raise ProtocolError("Invalid graph landmark array.")
    result = []
    for item in raw:
        if (
            not isinstance(item, dict)
            or set(item) != {"kind", "rows", "x", "y", "exact_x", "exact_y", "approximate"}
            or item["kind"] not in KINDS
            or type(item["approximate"]) is not bool
        ):
            raise ProtocolError("Invalid graph landmark.")
        rows = item["rows"]
        expected = 2 if item["kind"] == "intersection" else 1
        if (
            not isinstance(rows, tuple | list)
            or len(rows) != expected
            or any(type(row) is not int or not 0 <= row < MAX_GRAPH_FUNCTIONS for row in rows)
            or (expected == 2 and rows[0] >= rows[1])
        ):
            raise ProtocolError("Invalid graph landmark row references.")
        for name, limit in (("x", MAX_X), ("y", MAX_Y)):
            value = item[name]
            if type(value) not in (float, int) or not -limit <= value <= limit:
                raise ProtocolError("Invalid landmark coordinates.")
        for name in ("exact_x", "exact_y"):
            _check_text(item[name], MAX_EXACT_LABEL, name)
            if not item[name].strip():
                raise ProtocolError("Missing exact landmark coordinate.")
        result.append(GraphLandmark(**{**item, "rows": tuple(rows)}))
    return tuple(result)


def _graph_series(raw: object) -> tuple[GraphSeries, ...]:
    if not isinstance(raw, tuple | list):
        raise ProtocolError("Graph series must be an array.")
    if len(raw) > MAX_GRAPH_FUNCTIONS:
        raise ProtocolLimit("Too many graph series.")
    result = []
    for series in raw:
        if not isinstance(series, dict) or set(series) != {
            "expression",
            "segments",
            "note",
            "underresolved",
            "error",
            "relation",
            "regions",
            "endpoints",
        }:
            raise ProtocolError("Invalid graph series.")
        _check_text(series["expression"], MAX_REQUEST_FIELD, "Graph expression")
        _check_text(series["note"], MAX_NOTE, "Graph note")
        _check_text(series["error"], MAX_NOTE, "Graph error")
        if type(series["underresolved"]) is not bool:
            raise ProtocolError("Graph resolution flag must be boolean.")
        relation = series["relation"]
        if relation not in ("function", "parametric", "polar", "piecewise", "integral", *RELATIONS):
            raise ProtocolError("Invalid graph relation kind.")
        regions = series["regions"]
        if not isinstance(regions, tuple | list) or (
            regions and relation in ("function", "parametric", "polar", "piecewise", "=")
        ):
            raise ProtocolError("Invalid graph regions.")
        if series["error"] and regions:
            raise ProtocolError("Failed graph rows cannot carry regions.")
        endpoints = series["endpoints"]
        if (
            not isinstance(endpoints, tuple | list)
            or len(endpoints) > 2 * MAX_PIECEWISE_BRANCHES
            or (endpoints and (relation != "piecewise" or series["error"]))
        ):
            raise ProtocolError("Invalid piecewise endpoints.")
        markers = []
        for marker in endpoints:
            if (
                not isinstance(marker, tuple | list)
                or len(marker) != 3
                or type(marker[2]) is not bool
            ):
                raise ProtocolError("Invalid piecewise endpoint.")
            for value, bound in zip(marker[:2], (MAX_X, MAX_Y), strict=True):
                if type(value) not in (float, int) or not -bound <= value <= bound:
                    raise ProtocolError("Invalid piecewise endpoint coordinate.")
            markers.append(tuple(marker))
        if len({marker[:2] for marker in markers}) != len(markers):
            raise ProtocolError("Duplicate piecewise endpoint.")
        segments = series["segments"]
        if relation == "integral" and segments:
            raise ProtocolError("Integral overlays must contain only shaded regions.")
        if not isinstance(segments, tuple | list):
            raise ProtocolError("Graph segments must be an array.")
        if series["error"] and (segments or series["underresolved"]):
            raise ProtocolError("Failed graph rows cannot carry points or resolution flags.")
        if len(segments) > MAX_GRAPH_POINTS:
            raise ProtocolLimit("Too many graph segments.")
        checked = []
        count = len(markers)
        for segment in segments:
            if not isinstance(segment, tuple | list) or not segment:
                raise ProtocolError("Graph segment must be a nonempty array.")
            count += len(segment)
            if count > (MAX_GRAPH_POINTS if relation == "function" else MAX_RELATION_POINTS):
                raise ProtocolLimit("Too many graph points.")
            points = []
            for point in segment:
                if not isinstance(point, tuple | list) or len(point) != 2:
                    raise ProtocolError("Graph point must be an x/y pair.")
                for value, limit in zip(point, (MAX_X, MAX_Y), strict=True):
                    if type(value) not in (float, int) or not -limit <= value <= limit:
                        raise ProtocolError("Graph coordinate is invalid or out of bounds.")
                if relation in ("function", "piecewise") and points and point[0] <= points[-1][0]:
                    raise ProtocolError("Graph segment x coordinates must increase.")
                points.append(tuple(point))
            if (
                relation in ("function", "piecewise")
                and checked
                and points[0][0] <= checked[-1][-1][0]
            ):
                raise ProtocolError("Graph segments must be ordered and nonoverlapping.")
            checked.append(tuple(points))
        polygons = []
        for polygon in regions:
            if not isinstance(polygon, tuple | list) or not polygon:
                raise ProtocolError("Invalid region polygon.")
            rings = []
            for ring in polygon:
                if not isinstance(ring, tuple | list) or len(ring) < 4:
                    raise ProtocolError("Invalid region ring.")
                count += len(ring)
                if count > MAX_RELATION_POINTS:
                    raise ProtocolLimit("Too many relation vertices.")
                points = []
                for point in ring:
                    if not isinstance(point, tuple | list) or len(point) != 2:
                        raise ProtocolError("Invalid region point.")
                    for value, limit in zip(point, (MAX_X, MAX_Y), strict=True):
                        if type(value) not in (float, int) or not -limit <= value <= limit:
                            raise ProtocolError("Invalid region coordinate.")
                    points.append(tuple(point))
                if points[0] != points[-1]:
                    raise ProtocolError("Region ring must be closed.")
                rings.append(tuple(points))
            polygons.append(tuple(rings))
        result.append(
            GraphSeries(
                series["expression"],
                tuple(checked),
                series["note"],
                series["underresolved"],
                series["error"],
                relation,
                tuple(polygons),
                tuple(markers),
            )
        )
    return tuple(result)


def encode_request(request: CalculationRequest) -> bytes:
    payload = asdict(_request(asdict(request)))
    return _encode("request", payload, MAX_REQUEST_BYTES)


def decode_request(raw: bytes) -> CalculationRequest:
    return _request(_decode(raw, "request", MAX_REQUEST_BYTES))


def encode_result(result: CalculationResult) -> bytes:
    return _encode("result", asdict(_result(asdict(result))), MAX_RESPONSE_BYTES)


def decode_result(raw: bytes) -> CalculationResult:
    return _result(_decode(raw, "result", MAX_RESPONSE_BYTES))
