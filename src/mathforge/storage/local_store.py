"""Versioned SQLite repository for history, presets and preferences."""

import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from mathforge.application.calculator import (
    MAX_NOTE,
    MAX_RESULT_TEXT,
    CalculationOperation,
    CalculationRequest,
    CalculationResult,
    CalculationStatus,
)
from mathforge.engine.advanced import PARAMETER_OPERATIONS, AdvancedOperation
from mathforge.engine.algebra import ALLOWED_SYMBOLS, AlgebraOperation
from mathforge.engine.calculus import CalculusOperation
from mathforge.engine.equations import EquationOperation
from mathforge.engine.functions import VARIABLES
from mathforge.engine.matrices import BINARY_OPERATIONS, MatrixOperation
from mathforge.engine.scientific import ANGLE_MODES, DEFAULT_ANGLE_MODE
from mathforge.engine.surfaces import (
    CURVE_SIZES,
    PARAMETRIC_SIZES,
    VOLUME_SIZES,
    is_implicit_surface,
    parametric_kind,
)
from mathforge.storage.codec import SavedRequestError, decode_saved_request, encode_saved_request

SCHEMA_VERSION = 1
PREVIEW_SCHEMA_VERSION = 2
MAX_HISTORY = 500
MAX_FAVORITES = 200
MAX_PRESETS = 200
MAX_TITLE = 100
WORKSPACES = (
    "calculator",
    "algebra",
    "calculus",
    "equations",
    "linear algebra",
    "graphing",
    "surface",
    "advanced",
)
RECORDABLE = frozenset(
    {
        CalculationStatus.EXACT,
        CalculationStatus.APPROXIMATE,
        CalculationStatus.UNEVALUATED,
        CalculationStatus.CONDITIONAL,
        CalculationStatus.DIVERGENT,
    }
)


class StorageError(RuntimeError):
    """Storage could not complete an operation without risking data integrity."""


@dataclass(frozen=True, slots=True)
class Preferences:
    record_history: bool = True
    remember_size: bool = True
    startup_workspace: str = "calculator"
    width: int = 1280
    height: int = 800


@dataclass(frozen=True, slots=True)
class Entry:
    id: int
    kind: str
    title: str
    request: CalculationRequest
    colors: tuple[str, ...]
    created_at: str
    status: str
    result: str
    note: str
    favorite: bool


def workspace_for(operation: CalculationOperation) -> str:
    if operation in (
        CalculationOperation.ARITHMETIC,
        CalculationOperation.SCIENTIFIC,
        CalculationOperation.CALCULATOR_COMPLEX,
        CalculationOperation.PROGRAMMER,
    ):
        return "calculator"
    if operation is CalculationOperation.GRAPH:
        return "graphing"
    if operation is CalculationOperation.SURFACE:
        return "surface"
    for workspace, enum in (
        ("algebra", AlgebraOperation),
        ("calculus", CalculusOperation),
        ("equations", EquationOperation),
        ("linear algebra", MatrixOperation),
        ("advanced", AdvancedOperation),
    ):
        if operation.value in {item.value for item in enum}:
            return workspace
    raise StorageError("Unknown saved operation.")


def request_summary(request: CalculationRequest) -> str:
    operation = request.operation
    if operation is CalculationOperation.GRAPH:
        expressions = "; ".join(request.graph_functions)
        return (
            f"{expressions}  |  x: {request.graph_lower:g} to {request.graph_upper:g}"
            f"; y: {request.graph_y_lower:g} to {request.graph_y_upper:g}"
        )
    if operation is CalculationOperation.SURFACE and request.surface_scene:
        scene = request.surface_scene
        x0, x1, y0, y1 = scene.bounds
        volume = False
        parametric = set()
        for row in scene.rows:
            kind = parametric_kind(row.expression)
            if kind:
                parametric.add(kind)
            try:
                volume |= is_implicit_surface(row.expression)
            except ValueError:
                pass
        description = (
            f"; implicit {VOLUME_SIZES[scene.size]}³; sampling z: "
            f"{scene.volume_z[0]:g} to {scene.volume_z[1]:g}"
            if volume
            else ""
        )
        if "param" in parametric:
            description += f"; parametric {PARAMETRIC_SIZES[scene.size]}²"
        if "curve" in parametric:
            description += f"; curve {CURVE_SIZES[scene.size]} samples"
        return (
            "; ".join(row.expression for row in scene.rows if row.expression.strip())
            + f" | {scene.size} × {scene.size}; x: {x0:g} to {x1:g}; y: {y0:g} to {y1:g}"
            + description
        )
    if workspace_for(operation) == "linear algebra":
        summary = f"A = {request.matrix_a}"
        if operation is CalculationOperation.MATRIX_POWER:
            summary += f"; power: {request.order}"
        return f"{summary}\nB = {request.matrix_b}" if request.matrix_b else summary
    summary = request.expression
    if operation is CalculationOperation.SCIENTIFIC:
        summary += f"  |  {request.angle_mode.upper()}"
    if operation is CalculationOperation.CALCULATOR_COMPLEX:
        summary += "  |  Complex (RAD)"
    if operation is CalculationOperation.PROGRAMMER:
        summary += f"  |  {request.word_size}-bit {'signed' if request.signed else 'unsigned'}"
    if operation is CalculationOperation.SUBSTITUTE:
        summary += f"  |  {request.variable} = {request.point}"
    if workspace_for(operation) == "equations":
        return f"{summary}\nVariables: {request.variables}; domain: {request.domain}"
    if workspace_for(operation) == "calculus":
        summary += f"  |  variable: {request.variable}"
        if operation is CalculationOperation.DERIVATIVE:
            summary += f"; order: {request.order}"
        elif operation is CalculationOperation.DERIVATIVE_AT:
            summary += f"; point: {request.point}"
        elif operation in (
            CalculationOperation.DEFINITE_INTEGRAL,
            CalculationOperation.NUMERIC_DEFINITE_INTEGRAL,
        ):
            summary += f"; bounds: {request.lower} to {request.upper}"
        elif operation in (CalculationOperation.LIMIT, CalculationOperation.LIMIT_LHOPITAL):
            summary += f"; point: {request.point}; direction: {request.direction}"
    if (
        workspace_for(operation) == "advanced"
        and AdvancedOperation(operation) in PARAMETER_OPERATIONS
    ):
        summary += f"  |  variable: {request.variable}"
        if operation is CalculationOperation.TAYLOR:
            summary += f"; degree: {request.order}; center: {request.point}"
        else:
            summary += f"; range: {request.lower} to {request.upper}"
    return summary


def _validate_request(
    request: CalculationRequest, colors: tuple[str, ...], *, legacy: bool
) -> bytes:
    try:
        payload = encode_saved_request(request, legacy=legacy)
    except SavedRequestError as error:
        raise StorageError(f"Cannot save these inputs: {error}") from error
    workspace = workspace_for(request.operation)
    if workspace == "graphing":
        if not request.graph_functions or any(not item.strip() for item in request.graph_functions):
            raise StorageError("Enter at least one graph function.")
        if len(colors) != len(request.graph_functions):
            raise StorageError("Graph color count does not match its functions.")
    elif colors:
        raise StorageError("Only graphs can have curve colors.")
    if any(
        not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color)
        for color in colors
    ):
        raise StorageError("Invalid saved graph color.")
    if workspace == "linear algebra":
        matrices = [request.matrix_a]
        if MatrixOperation(request.operation) in BINARY_OPERATIONS:
            matrices.append(request.matrix_b)
        for matrix in matrices:
            if not matrix or not matrix[0] or any(len(row) != len(matrix[0]) for row in matrix):
                raise StorageError("Save a nonempty rectangular matrix.")
    elif workspace not in ("graphing", "surface") and not request.expression.strip():
        raise StorageError("Enter mathematical input before saving.")
    if request.operation is CalculationOperation.SUBSTITUTE and (
        request.variable not in ALLOWED_SYMBOLS or not request.point.strip()
    ):
        raise StorageError("Choose a valid substitution variable and enter a value.")
    if workspace == "advanced" and request.variable not in VARIABLES:
        raise StorageError("Invalid saved advanced variable.")
    if workspace == "calculus" and (
        request.variable not in VARIABLES or request.direction not in ("both", "left", "right")
    ):
        raise StorageError("Invalid saved calculus controls.")
    if request.operation is CalculationOperation.DERIVATIVE_AT and (
        request.order != 1 or not request.point.strip()
    ):
        raise StorageError("Enter a point for the first derivative.")
    if request.operation is CalculationOperation.NUMERIC_DEFINITE_INTEGRAL and (
        not request.lower.strip() or not request.upper.strip()
    ):
        raise StorageError("Enter both integration bounds.")
    if workspace == "equations" and request.domain not in ("real", "complex"):
        raise StorageError("Invalid saved equation domain.")
    return payload


def _validate_preferences(preferences: Preferences) -> None:
    if (
        type(preferences.record_history) is not bool
        or type(preferences.remember_size) is not bool
        or preferences.startup_workspace not in WORKSPACES
        or type(preferences.width) is not int
        or type(preferences.height) is not int
        or not 760 <= preferences.width <= 10000
        or not 480 <= preferences.height <= 10000
    ):
        raise StorageError("Invalid application preferences.")


class LocalStore:
    """One desktop-thread connection. Every modification is atomic."""

    schema_version = SCHEMA_VERSION

    @property
    def _legacy(self) -> bool:
        return self.schema_version == SCHEMA_VERSION

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._db: sqlite3.Connection | None = None
        try:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.path, timeout=0.2)
            self._db.row_factory = sqlite3.Row
            with self._transaction() as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' "
                        "AND name NOT LIKE 'sqlite_%' LIMIT 1"
                    ).fetchone():
                        raise StorageError("Unrecognized database. Existing data was left intact.")
                    db.execute("""
                        CREATE TABLE entries (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            kind TEXT NOT NULL CHECK(kind IN ('history','preset')),
                            title TEXT NOT NULL,
                            request BLOB NOT NULL,
                            colors TEXT NOT NULL,
                            created_at TEXT NOT NULL,
                            status TEXT NOT NULL,
                            result TEXT NOT NULL,
                            note TEXT NOT NULL,
                            favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1))
                        )
                    """)
                    db.execute("CREATE INDEX entries_kind ON entries(kind, id DESC)")
                    db.execute("""
                        CREATE TABLE preferences (
                            id INTEGER PRIMARY KEY CHECK(id=1),
                            record_history INTEGER NOT NULL CHECK(record_history IN (0,1)),
                            remember_size INTEGER NOT NULL CHECK(remember_size IN (0,1)),
                            startup_workspace TEXT NOT NULL,
                            width INTEGER NOT NULL,
                            height INTEGER NOT NULL
                        )
                    """)
                    db.execute("INSERT INTO preferences VALUES (1, 1, 1, 'calculator', 1280, 800)")
                    db.execute(f"PRAGMA user_version = {self.schema_version}")
                elif version != self.schema_version:
                    raise StorageError("Unsupported local database version; data was left intact.")
                # Verify the expected schema rather than silently recreating damaged tables.
                db.execute(
                    "SELECT id, kind, title, request, colors, created_at, status, result, "
                    "note, favorite FROM entries LIMIT 0"
                )
                db.execute(
                    "SELECT record_history, remember_size, startup_workspace, width, "
                    "height FROM preferences LIMIT 0"
                )
            self.load_preferences()
        except (OSError, sqlite3.Error, StorageError) as error:
            self.close()
            raise StorageError("Could not open the local MathForge database.") from error

    @contextmanager
    def _transaction(self):
        if self._db is None:
            raise StorageError("Local database is closed.")
        try:
            with self._db as db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        except sqlite3.Error as error:
            raise StorageError("Local storage operation failed; changes were not saved.") from error

    def close(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None

    def _read(self, sql: str, params=()):
        if self._db is None:
            raise StorageError("Local database is closed.")
        try:
            return self._db.execute(sql, params).fetchall()
        except sqlite3.Error as error:
            raise StorageError("Could not read local data.") from error

    def _insert(self, db, kind, title, request, colors, status="", result="", note="") -> int:
        payload = _validate_request(request, colors, legacy=self._legacy)
        cursor = db.execute(
            "INSERT INTO entries(kind,title,request,colors,created_at,status,result,note) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                kind,
                title,
                payload,
                json.dumps(colors),
                datetime.now(UTC).isoformat(timespec="seconds"),
                status,
                result,
                note,
            ),
        )
        return cursor.lastrowid

    def record(
        self, request: CalculationRequest, result: CalculationResult, colors=()
    ) -> int | None:
        if request.operation is CalculationOperation.SURFACE or result.status not in RECORDABLE:
            return None
        if len(result.text) > MAX_RESULT_TEXT or len(result.note) > MAX_NOTE:
            raise StorageError("Result exceeds storage limits.")
        with self._transaction() as db:
            entry_id = self._insert(
                db, "history", "", request, colors, result.status.value, result.text, result.note
            )
            db.execute(
                "DELETE FROM entries WHERE kind='history' AND favorite=0 AND id NOT IN "
                "(SELECT id FROM entries WHERE kind='history' AND favorite=0 "
                "ORDER BY id DESC LIMIT ?)",
                (MAX_HISTORY,),
            )
            return entry_id

    def save_preset(self, title: str, request: CalculationRequest, colors=()) -> int:
        title = title.strip()
        if not title or len(title) > MAX_TITLE:
            raise StorageError("Name the preset using 1 to 100 characters.")
        with self._transaction() as db:
            if (
                db.execute("SELECT count(*) FROM entries WHERE kind='preset'").fetchone()[0]
                >= MAX_PRESETS
            ):
                raise StorageError("Preset limit reached. Delete a preset first.")
            return self._insert(db, "preset", title, request, colors)

    def entries(
        self,
        kind: str,
        *,
        favorites_only: bool = False,
        operations: frozenset[CalculationOperation] | None = None,
        max_entries: int | None = None,
    ) -> list[Entry]:
        """Read newest first, optionally stopping after a bounded matching subset."""
        if kind not in ("history", "preset"):
            raise StorageError("Unknown entry category.")
        query = "SELECT * FROM entries WHERE kind=?"
        if favorites_only:
            query += " AND favorite=1"
        limit = MAX_PRESETS if kind == "preset" else MAX_HISTORY + MAX_FAVORITES
        if max_entries is not None and not 1 <= max_entries <= limit:
            raise StorageError("Invalid entry limit.")
        rows = self._read(query + " ORDER BY id DESC LIMIT ?", (kind, limit + 1))
        if len(rows) > limit:
            raise StorageError("Local data exceeds its entry limit.")
        try:
            entries = []
            for row in rows:
                request = decode_saved_request(row["request"], legacy=self._legacy)
                if operations is not None and request.operation not in operations:
                    continue
                if not isinstance(row["colors"], str) or len(row["colors"]) > 128:
                    raise ValueError("Invalid saved colors.")
                colors_raw = json.loads(row["colors"])
                if not isinstance(colors_raw, list):
                    raise ValueError("Invalid saved colors.")
                colors = tuple(colors_raw)
                _validate_request(request, colors, legacy=self._legacy)
                if (
                    row["favorite"] not in (0, 1)
                    or not isinstance(row["title"], str)
                    or len(row["title"]) > MAX_TITLE
                    or not isinstance(row["result"], str)
                    or len(row["result"]) > MAX_RESULT_TEXT
                    or not isinstance(row["note"], str)
                    or len(row["note"]) > MAX_NOTE
                    or (kind == "history" and row["status"] not in RECORDABLE)
                ):
                    raise ValueError("Invalid saved metadata.")
                entries.append(
                    Entry(
                        row["id"],
                        kind,
                        row["title"],
                        request,
                        colors,
                        row["created_at"],
                        row["status"],
                        row["result"],
                        row["note"],
                        bool(row["favorite"]),
                    )
                )
                if max_entries is not None and len(entries) >= max_entries:
                    break
            return entries
        except (ValueError, TypeError, StorageError) as error:
            raise StorageError("A saved item is invalid or uses an unsupported version.") from error

    def set_favorite(self, entry_id: int, favorite: bool) -> None:
        with self._transaction() as db:
            if (
                favorite
                and db.execute(
                    "SELECT count(*) FROM entries WHERE kind='history' AND favorite=1"
                ).fetchone()[0]
                >= MAX_FAVORITES
            ):
                raise StorageError("Favorite limit reached. Unfavorite an entry first.")
            cursor = db.execute(
                "UPDATE entries SET favorite=? WHERE id=? AND kind='history'",
                (int(favorite), entry_id),
            )
            if cursor.rowcount != 1:
                raise StorageError("History item no longer exists.")
            if not favorite:
                db.execute(
                    "DELETE FROM entries WHERE kind='history' AND favorite=0 AND id NOT IN "
                    "(SELECT id FROM entries WHERE kind='history' AND favorite=0 "
                    "ORDER BY id DESC LIMIT ?)",
                    (MAX_HISTORY,),
                )

    def delete(self, entry_id: int) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM entries WHERE id=?", (entry_id,))

    def clear_history(self) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM entries WHERE kind='history' AND favorite=0")

    def load_preferences(self) -> Preferences:
        rows = self._read("SELECT * FROM preferences WHERE id=1")
        if len(rows) != 1 or any(
            rows[0][key] not in (0, 1) for key in ("record_history", "remember_size")
        ):
            raise StorageError("Saved preferences are invalid.")
        row = rows[0]
        preferences = Preferences(
            bool(row["record_history"]),
            bool(row["remember_size"]),
            row["startup_workspace"],
            row["width"],
            row["height"],
        )
        _validate_preferences(preferences)
        return preferences

    def save_preferences(self, preferences: Preferences) -> None:
        _validate_preferences(preferences)
        with self._transaction() as db:
            cursor = db.execute(
                "UPDATE preferences SET record_history=?, remember_size=?, startup_workspace=?, "
                "width=?, height=? WHERE id=1",
                (
                    preferences.record_history,
                    preferences.remember_size,
                    preferences.startup_workspace,
                    preferences.width,
                    preferences.height,
                ),
            )
            if cursor.rowcount != 1:
                raise StorageError("Saved preferences are missing.")

    def load_angle_mode(self) -> str:
        """Old V2 databases have no calculator settings until the first change."""
        if self._legacy or not self._read(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='calculator_settings'"
        ):
            return DEFAULT_ANGLE_MODE
        rows = self._read("SELECT angle_mode FROM calculator_settings WHERE id=1")
        if len(rows) != 1 or rows[0]["angle_mode"] not in ANGLE_MODES:
            raise StorageError("Saved calculator angle mode is invalid.")
        return rows[0]["angle_mode"]

    def save_angle_mode(self, mode: str) -> None:
        if mode not in ANGLE_MODES:
            raise StorageError("Invalid calculator angle mode.")
        if self._legacy:
            if mode != DEFAULT_ANGLE_MODE:
                raise StorageError("Angle settings require V2 storage.")
            return
        with self._transaction() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS calculator_settings (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    angle_mode TEXT NOT NULL CHECK(angle_mode IN ('rad','deg','grad'))
                )
            """)
            db.execute(
                "INSERT INTO calculator_settings VALUES (1, ?) "
                "ON CONFLICT(id) DO UPDATE SET angle_mode=excluded.angle_mode",
                (mode,),
            )

    def save_window_size(self, width: int, height: int) -> None:
        # Update only geometry; another open window may have changed preferences.
        if not 760 <= width <= 10000 or not 480 <= height <= 10000:
            raise StorageError("Window size exceeds storage limits.")
        with self._transaction() as db:
            db.execute(
                "UPDATE preferences SET width=?, height=? WHERE id=1 AND remember_size=1",
                (width, height),
            )


class V2Store(LocalStore):
    """V2 storage; refuses to open an existing V1 database."""

    schema_version = PREVIEW_SCHEMA_VERSION


# Compatibility for callers of the former V2 preview API.
PreviewStore = V2Store
