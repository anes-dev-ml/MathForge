"""Persistence, retention, migration guards and transactional recovery tests."""

import sqlite3
from dataclasses import replace

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationResult
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.storage import local_store
from mathforge.storage.local_store import LocalStore, Preferences, StorageError, request_summary


@pytest.fixture
def store(tmp_path):
    database = LocalStore(tmp_path / "mathforge.sqlite3")
    yield database
    database.close()


def test_reopen_preserves_requests_results_and_preferences(tmp_path):
    path = tmp_path / "mathforge.sqlite3"
    request = CalculationRequest("x^2", Op.DEFINITE_INTEGRAL, variable="x", lower="0", upper="1")
    graph = CalculationRequest(
        "", Op.GRAPH, graph_functions=("sin(x)", "1/x"), graph_lower=-2, graph_upper=3
    )
    colors = ("#A5A6FF", "#6ED6A0")
    prefs = Preferences(False, True, "graphing", 1000, 700)
    first = LocalStore(path)
    entry_id = first.record(request, CalculationResult(Status.EXACT, "1/3", note="Exact."))
    first.set_favorite(entry_id, True)
    first.save_preset("Graph – example", graph, colors)
    first.save_preferences(prefs)
    first.close()
    reopened = LocalStore(path)
    try:
        (entry,) = reopened.entries("history")
        assert entry.request == request
        assert entry.result == "1/3" and entry.note == "Exact."
        assert entry.favorite
        (preset,) = reopened.entries("preset")
        assert preset.title == "Graph – example"
        assert preset.request == graph
        assert preset.colors == colors
        assert reopened.load_preferences() == prefs
    finally:
        reopened.close()


def test_graph_history_does_not_cache_coordinates(store):
    from mathforge.application.calculator import calculate

    request = CalculationRequest("", Op.GRAPH, graph_functions=("1/x",))
    result = calculate(request)
    store.record(request, result, ("#A5A6FF",))
    (entry,) = store.entries("history")
    assert entry.status == "approximate"
    assert entry.result == "Sampled graph"
    assert entry.request == request
    assert not hasattr(entry, "graph_series")


@pytest.mark.parametrize(
    "status",
    [
        Status.INVALID,
        Status.UNDEFINED,
        Status.LIMIT,
        Status.FAILED,
        Status.CANCELLED,
        Status.TIMEOUT,
    ],
)
def test_failures_not_recorded(store, status):
    assert store.record(CalculationRequest("x"), CalculationResult(status, "Error")) is None
    assert not store.entries("history")


@pytest.mark.parametrize(
    "status", [Status.EXACT, Status.CONDITIONAL, Status.UNEVALUATED, Status.DIVERGENT]
)
def test_recordable_math_statuses(store, status):
    store.record(CalculationRequest("2"), CalculationResult(status, "2"))
    assert store.entries("history")[0].status == status.value


def test_history_pruning_and_clear_preserve_favorites_and_presets(store, monkeypatch):
    monkeypatch.setattr(local_store, "MAX_HISTORY", 2)
    request = CalculationRequest("1")
    result = CalculationResult(Status.EXACT, "1")
    favorite = store.record(request, result)
    store.set_favorite(favorite, True)
    store.save_preset("Keep", request)
    for i in range(4):
        store.record(CalculationRequest(str(i)), result)
    history = store.entries("history")
    assert len(history) == 3
    assert [entry.request.expression for entry in history[:2]] == ["3", "2"]
    assert store.entries("history", favorites_only=True)[0].id == favorite
    store.clear_history()
    assert [entry.id for entry in store.entries("history")] == [favorite]
    assert store.entries("preset")[0].title == "Keep"
    store.delete(favorite)
    assert not store.entries("history")
    new_id = store.record(request, result)
    assert new_id > favorite


def test_favorite_limit_and_preset_limit(store, monkeypatch):
    monkeypatch.setattr(local_store, "MAX_FAVORITES", 1)
    monkeypatch.setattr(local_store, "MAX_PRESETS", 1)
    request = CalculationRequest("2")
    result = CalculationResult(Status.EXACT, "2")
    first = store.record(request, result)
    second = store.record(request, result)
    store.set_favorite(first, True)
    with pytest.raises(StorageError):
        store.set_favorite(second, True)
    store.save_preset("One", request)
    with pytest.raises(StorageError):
        store.save_preset("Two", request)
    assert len(store.entries("preset")) == 1
    assert len(store.entries("history", favorites_only=True)) == 1


def test_invalid_preset_is_not_inserted(store):
    for title, request, colors in (
        ("", CalculationRequest("1"), ()),
        ("a" * 101, CalculationRequest("1"), ()),
        ("Empty", CalculationRequest(""), ()),
        ("Matrix", CalculationRequest("", Op.INVERSE, matrix_a=(("1", "2"), ("3",))), ()),
        ("Graph", CalculationRequest("", Op.GRAPH, graph_functions=("x",)), ()),
        ("Graph", CalculationRequest("", Op.GRAPH, graph_functions=("x",)), ("bad",)),
        ("Equation", CalculationRequest("x=1", Op.SOLVE, domain="possibly"), ()),
    ):
        with pytest.raises(StorageError):
            store.save_preset(title, request, colors)
    assert not store.entries("preset")


def test_unsupported_schema_keeps_data(tmp_path):
    path = tmp_path / "future.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE future_data(value TEXT)")
        db.execute("INSERT INTO future_data VALUES ('keep')")
        db.execute("PRAGMA user_version=42")
    with pytest.raises(StorageError):
        LocalStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 42
        assert db.execute("SELECT value FROM future_data").fetchone()[0] == "keep"


def test_unversioned_foreign_database_not_overwritten(tmp_path):
    path = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE unrelated(value TEXT)")
    with pytest.raises(StorageError):
        LocalStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0


def test_corrupt_file_left_untouched(tmp_path):
    path = tmp_path / "corrupt.sqlite3"
    original = b"not a sqlite database"
    path.write_bytes(original)
    with pytest.raises(StorageError):
        LocalStore(path)
    assert path.read_bytes() == original


def test_locked_database_recovers(store):
    other = sqlite3.connect(store.path, timeout=0)
    try:
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(StorageError):
            store.record(CalculationRequest("2"), CalculationResult(Status.EXACT, "2"))
        other.rollback()
        assert not store.entries("history")
        store.record(CalculationRequest("2"), CalculationResult(Status.EXACT, "2"))
        assert len(store.entries("history")) == 1
    finally:
        other.close()


def test_failed_insert_rolls_back(store):
    with sqlite3.connect(store.path) as db:
        db.execute("""
            CREATE TRIGGER reject_insert BEFORE INSERT ON entries
            BEGIN SELECT RAISE(ABORT, 'test failure'); END
        """)
    with pytest.raises(StorageError):
        store.save_preset("Test", CalculationRequest("1"))
    assert not store.entries("preset")


def test_invalid_saved_request_reports_error_without_deleting(store):
    entry_id = store.save_preset("Test", CalculationRequest("2"))
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE entries SET request=? WHERE id=?", (b"malformed", entry_id))
    with pytest.raises(StorageError):
        store.entries("preset")
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT count(*) FROM entries").fetchone()[0] == 1


def test_preferences_validation_and_geometry_update(store):
    defaults = store.load_preferences()
    with pytest.raises(StorageError):
        store.save_preferences(replace(defaults, startup_workspace="unknown"))
    assert store.load_preferences() == defaults
    updated = replace(defaults, record_history=False, startup_workspace="calculus")
    store.save_preferences(updated)
    store.save_window_size(900, 600)
    assert store.load_preferences() == replace(updated, width=900, height=600)
    store.save_preferences(replace(updated, remember_size=False))
    store.save_window_size(1000, 700)
    assert not store.load_preferences().remember_size
    assert store.load_preferences().width == updated.width


def test_summaries_include_critical_inputs():
    request = CalculationRequest("x^2", Op.DEFINITE_INTEGRAL, lower="0", upper="2")
    assert "0 to 2" in request_summary(request)
    request = CalculationRequest("", Op.MATRIX_MULTIPLY, matrix_a=(("1",),), matrix_b=(("2",),))
    assert "B =" in request_summary(request)


def test_filtered_recent_entries_do_not_change_full_library(store):
    for expression, operation in (
        ("1+1", Op.ARITHMETIC),
        ("x+1", Op.SIMPLIFY),
        ("2+2", Op.ARITHMETIC),
        ("x+2", Op.SIMPLIFY),
        ("3+3", Op.ARITHMETIC),
    ):
        store.record(
            CalculationRequest(expression, operation), CalculationResult(Status.EXACT, "2")
        )
    recent = store.entries("history", operations=frozenset((Op.ARITHMETIC,)), max_entries=2)
    assert [entry.request.expression for entry in recent] == ["3+3", "2+2"]
    assert len(store.entries("history")) == 5
    with pytest.raises(StorageError):
        store.entries("history", max_entries=0)
