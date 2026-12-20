"""Explicit, copy-backed V1 import. Never migrate the live V1 database in place."""

import os
import sqlite3
import tempfile
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from mathforge.storage.codec import encode_saved_request
from mathforge.storage.local_store import (
    MAX_FAVORITES,
    MAX_HISTORY,
    PREVIEW_SCHEMA_VERSION,
    SCHEMA_VERSION,
    LocalStore,
    PreviewStore,
    StorageError,
)

MAX_DATABASE_BYTES = 64 * 1024 * 1024
BACKUP_SECONDS = 5


@dataclass(frozen=True, slots=True)
class ImportReport:
    history: int
    favorites: int
    presets: int


def import_v1_database(source: Path, destination: Path) -> ImportReport:
    """Import to a new preview database; the original and existing target are preserved.

    The caller must choose a separate path and should close V1 first. The snapshot
    is private until validated and committed. Publishing uses an exclusive hard
    link (supported by NTFS); unsupported filesystems fail without replacement.
    """
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if source == destination.resolve() or not source.is_file() or destination.exists():
        raise StorageError("Choose an existing V1 source and a new preview database.")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".mathforge-import-", dir=destination.parent
        ) as temp:
            snapshot = Path(temp) / "snapshot.sqlite3"
            _snapshot(source, snapshot)
            report = _migrate(snapshot)
            # Verify using the actual preview reader before publishing.
            preview = PreviewStore(snapshot)
            try:
                if len(preview.entries("history")) != report.history:
                    raise StorageError("History count changed during migration.")
                if len(preview.entries("preset")) != report.presets:
                    raise StorageError("Preset count changed during migration.")
                if len(preview.entries("history", favorites_only=True)) != report.favorites:
                    raise StorageError("Favorite count changed during migration.")
            finally:
                preview.close()
            os.link(snapshot, destination)
            return report
    except (OSError, sqlite3.Error, ValueError) as error:
        raise StorageError("V1 import failed; no existing database was replaced.") from error


def _snapshot(source: Path, snapshot: Path) -> None:
    deadline = time.monotonic() + BACKUP_SECONDS

    def progress(status, remaining, total):
        if total * page_size > MAX_DATABASE_BYTES:
            raise StorageError("V1 database exceeds the import budget.")
        if time.monotonic() > deadline:
            raise StorageError("V1 database backup timed out. Close V1 and retry.")

    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=0.2)) as old:
        if old.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise StorageError("Source is not a supported V1 database.")
        pages = old.execute("PRAGMA page_count").fetchone()[0]
        page_size = old.execute("PRAGMA page_size").fetchone()[0]
        if pages * page_size > MAX_DATABASE_BYTES:
            raise StorageError("V1 database exceeds the import budget.")
        with closing(sqlite3.connect(snapshot)) as new:
            old.backup(new, pages=64, progress=progress, sleep=0.05)
            if new.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise StorageError("Could not finalize the V1 snapshot.")


def _migrate(snapshot: Path) -> ImportReport:
    with closing(sqlite3.connect(snapshot)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise StorageError("Unsupported snapshot version.")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise StorageError("V1 database failed integrity validation.")
        objects = set(db.execute("SELECT type,name FROM sqlite_master").fetchall())
        if objects != {
            ("table", "entries"),
            ("table", "preferences"),
            ("table", "sqlite_sequence"),
            ("index", "entries_kind"),
        }:
            raise StorageError("Unexpected V1 database schema.")
        # Ensure all rows are recognized by the repository, not silently omitted.
        if db.execute("SELECT count(*) FROM preferences").fetchone()[0] != 1:
            raise StorageError("Invalid V1 preferences count.")
    legacy = LocalStore(snapshot)
    try:
        history = legacy.entries("history")
        presets = legacy.entries("preset")
        favorites = sum(entry.favorite for entry in history)
        if favorites > MAX_FAVORITES or len(history) - favorites > MAX_HISTORY:
            raise StorageError("V1 history exceeds retention limits.")
        if any(
            type(entry.id) is not int
            or entry.id <= 0
            or not isinstance(entry.created_at, str)
            or not entry.created_at.strip()
            or len(entry.created_at) > 64
            for entry in (*history, *presets)
        ):
            raise StorageError("Invalid V1 entry identity or timestamp.")
        if any(
            entry.favorite or not entry.title.strip() or entry.status or entry.result or entry.note
            for entry in presets
        ):
            raise StorageError("Invalid V1 preset metadata.")
    finally:
        legacy.close()
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT count(*) FROM entries").fetchone()[0] != len(history) + len(presets):
            raise StorageError("Unexpected V1 entry category.")
        for entry in (*history, *presets):
            db.execute(
                "UPDATE entries SET request=? WHERE id=?",
                (encode_saved_request(entry.request), entry.id),
            )
        db.execute(f"PRAGMA user_version={PREVIEW_SCHEMA_VERSION}")
    return ImportReport(len(history), favorites, len(presets))
