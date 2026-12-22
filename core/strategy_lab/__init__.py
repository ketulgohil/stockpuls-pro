"""Private, atomic Strategy Lab imports."""

import hashlib
import os
import re
import sqlite3
import stat
import subprocess
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from . import media
from .media import LabError

APPLICATION_ID = 0x53504C42  # SPLB

SCHEMA = (
    """CREATE TABLE sources (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT NOT NULL,
        created_at TEXT NOT NULL, sha256 TEXT, size_bytes INTEGER NOT NULL,
        identity TEXT UNIQUE)""",
    """CREATE TABLE jobs (
        source_id TEXT PRIMARY KEY REFERENCES sources(id),
        status TEXT NOT NULL, error TEXT, updated_at TEXT NOT NULL)""",
    """CREATE TABLE evidence (
        source_id TEXT PRIMARY KEY REFERENCES sources(id), original BLOB NOT NULL)""",
)

BASE_TABLES = {"sources", "jobs", "evidence"}
V3_TABLES = BASE_TABLES | {
    "analysis_jobs",
    "transcripts",
    "frames",
    "candidates",
    "creator_profiles",
    "check_history",
    "_meta",
}
V4_TABLES = V3_TABLES | {
    "custom_indicators",
    "indicator_versions",
    "indicator_signals",
}
V5_TABLES = V4_TABLES | {
    "trading_strategies",
    "strategy_versions",
    "strategy_backtests",
}
V6_TABLES = V5_TABLES | {
    "paper_accounts",
    "paper_positions",
    "paper_orders",
    "stock_calls",
    "stock_call_updates",
}
MIGRATION_TABLES = {
    "analysis_jobs",
    "transcripts",
    "frames",
    "candidates",
    "creator_profiles",
    "check_history",
    "custom_indicators",
    "indicator_versions",
    "indicator_signals",
    "trading_strategies",
    "strategy_versions",
    "strategy_backtests",
    "paper_accounts",
    "paper_positions",
    "paper_orders",
    "stock_calls",
    "stock_call_updates",
    "strategy_reports",
    "strategy_activity_log",
    "_meta",
}
EXPECTED_TABLES = BASE_TABLES | MIGRATION_TABLES

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _migration_statements(sql_text: str):
    """Yield executable SQL statements from a migration file.

    Line comments are removed and statements are split on semicolons.
    """
    lines = []
    for line in sql_text.splitlines():
        if line.strip().startswith("--"):
            continue
        lines.append(line)
    text = "\n".join(lines)
    return [statement.strip() for statement in text.split(";") if statement.strip()]


def _apply_migrations(db) -> None:
    """Apply the v2 analysis through v7 reporting migrations idempotently."""
    for filename in (
        "002_analysis.sql",
        "003_creator.sql",
        "004_indicators.sql",
        "005_strategies.sql",
        "006_paper_portfolios.sql",
        "007_reports.sql",
    ):
        file_path = MIGRATIONS_DIR / filename
        if not file_path.is_file():
            raise LabError("unsupported_schema")
        for statement in _migration_statements(file_path.read_text(encoding="utf-8")):
            db.execute(statement)


def _table_names(db):
    return {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _base_table_sqls(db):
    return {
        row[0]
        for row in db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name IN ('sources','jobs','evidence') AND sql IS NOT NULL"
        )
    }


RECORDS = """
    SELECT s.id, s.kind, s.label, j.status, s.created_at, s.sha256, s.size_bytes,
           j.error, e.source_id AS retained
    FROM sources s JOIN jobs j ON s.id=j.source_id
    LEFT JOIN evidence e ON e.source_id=s.id
"""


def _record(row):
    if row is None:
        raise LabError("not_found")
    record = dict(row)
    retained = record.pop("retained") is not None
    record["retryable"] = retained and record["error"] in ("validation_timeout", "validator_unavailable")
    record["evidence"] = [
        {key: record[key] for key in ("kind", "label", "size_bytes", "sha256")}
    ] if retained else []
    return record


def _now():
    return datetime.now(timezone.utc)


def _private(path: Path):
    root = path.parent
    for directory in (*reversed(root.parents), root):
        if directory.is_symlink() or (directory / ".git").exists():
            raise LabError("unsafe_storage")
        if not directory.exists():
            directory.mkdir(mode=0o700, exist_ok=True)
    if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise LabError("unsafe_storage")
    for suffix in ("", "-journal", "-wal", "-shm"):
        item = path.with_name(path.name + suffix)
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise LabError("unsafe_storage")
    try:
        path.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass


class Store:
    def __init__(self, root: Optional[Path] = None):
        if root is None:
            root = Path(os.getenv("STRATEGY_LAB_DIR") or "~/.stockpulse/strategy-lab")
        if ".." in root.parts:
            raise LabError("unsafe_storage")
        self.path = root.expanduser().absolute() / "imports.sqlite3"
        with self._transaction(initialize=True):
            pass

    @staticmethod
    def _check_schema(db, initialize):
        app_id = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        tables = _table_names(db)
        if initialize and app_id == 0 and version == 0 and not tables:
            for statement in SCHEMA:
                db.execute(statement)
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute("PRAGMA user_version=1")
            _apply_migrations(db)
            return
        if app_id != APPLICATION_ID:
            raise LabError("unsafe_storage")
        if version != 1:
            raise LabError("unsupported_schema")
        if _base_table_sqls(db) != set(SCHEMA):
            raise LabError("unsafe_storage")
        if tables in (BASE_TABLES, V3_TABLES, V4_TABLES, V5_TABLES, V6_TABLES):
            if not initialize:
                raise LabError("unsupported_schema")
            _apply_migrations(db)
            tables = _table_names(db)
        if tables != EXPECTED_TABLES:
            raise LabError("unsafe_storage")

    @contextmanager
    def _transaction(self, *, initialize=False):
        try:
            _private(self.path)
            with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA secure_delete=ON")
                # Serialize deduplication, validation and cleanup across processes.
                db.execute("BEGIN IMMEDIATE")
                self._check_schema(db, initialize)
                yield db
        except (OSError, sqlite3.Error) as exc:
            raise LabError("storage_error") from exc

    def rollback(self):
        """Reverse schema for an empty database."""
        with self._transaction() as db:
            for table in (
                "sources", "jobs", "evidence", "analysis_jobs", "transcripts",
                "frames", "candidates", "creator_profiles", "check_history",
                "custom_indicators", "indicator_versions", "indicator_signals",
                "trading_strategies", "strategy_versions", "strategy_backtests",
                "paper_accounts", "paper_positions", "paper_orders",
                "stock_calls", "stock_call_updates",
                "strategy_reports", "strategy_activity_log",
            ):
                if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                    raise LabError("not_empty")
            for table in (
                "strategy_activity_log", "strategy_reports",
                "stock_call_updates", "stock_calls",
                "paper_orders", "paper_positions", "paper_accounts",
                "strategy_backtests", "strategy_versions", "trading_strategies",
                "indicator_signals", "indicator_versions", "custom_indicators",
                "check_history", "creator_profiles", "candidates", "frames",
                "transcripts", "analysis_jobs", "_meta", "evidence", "jobs", "sources",
            ):
                db.execute(f"DROP TABLE {table}")
            db.execute("PRAGMA user_version=0")
            db.execute("PRAGMA application_id=0")

    def list(self):
        with self._transaction() as db:
            return [_record(row) for row in db.execute(RECORDS + " ORDER BY s.created_at DESC")]

    def get(self, id):
        with self._transaction() as db:
            return self._get(db, id)

    def _get(self, db, id):
        return _record(db.execute(RECORDS + " WHERE s.id=?", (id,)).fetchone())

    def add_reference(self, url: str):
        label = media.canonical(url)
        return self._add("reference", label, label.encode(), None, None)

    def add_upload(self, filename: str, data: bytes):
        fmt = media.container(filename, data)
        return self._add("upload", filename, data, hashlib.sha256(data).hexdigest(), fmt)

    def _add(self, kind, label, data, digest, fmt):
        identity = digest or label
        with self._transaction() as db:
            row = db.execute(RECORDS + " WHERE s.identity=?", (identity,)).fetchone()
            if row:
                existing = _record(row)
                if existing["status"] == "failed" and not existing["retryable"]:
                    raise LabError(existing["error"])
                return {**existing, "duplicate": True}
            id = uuid4().hex
            db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",
                       (id, kind, label, _now().isoformat(), digest, len(data), identity))
            db.execute("INSERT INTO evidence VALUES (?,?)", (id, data))
            return self._validate(db, id, fmt, data)

    def _validate(self, db, id, fmt, data):
        status, error = "ready", None
        if fmt:
            try:
                media.decode(fmt, data, self.path.parent)
            except subprocess.TimeoutExpired:
                status, error = "failed", "validation_timeout"
            except (ImportError, OSError, RuntimeError):
                status, error = "failed", "validator_unavailable"
        db.execute("""INSERT INTO jobs VALUES (?,?,?,?)
                      ON CONFLICT(source_id) DO UPDATE SET status=excluded.status,
                      error=excluded.error, updated_at=excluded.updated_at""",
                   (id, status, error, _now().isoformat()))
        return {**self._get(db, id), "duplicate": False}

    def retry(self, id):
        with self._transaction() as db:
            record = self._get(db, id)
            if not record["retryable"]:
                raise LabError("not_retryable")
            data = db.execute("SELECT original FROM evidence WHERE source_id=?", (id,)).fetchone()[0]
            try:
                return self._validate(db, id, media.container(record["label"], data), data)
            except LabError as exc:
                # Commit the permanent verdict before surfacing it to the caller.
                db.execute("UPDATE jobs SET error=?, updated_at=? WHERE source_id=?",
                           (exc.code, _now().isoformat(), id))
                failure = exc
        raise failure

    def cleanup(self) -> int:
        cutoff = (_now() - timedelta(days=30)).isoformat()
        with self._transaction() as db:
            count = db.execute("""UPDATE jobs SET status='cleaned', error=NULL
                                  WHERE status='failed' AND updated_at<=?""", (cutoff,)).rowcount
            if count:
                db.execute("""DELETE FROM evidence WHERE source_id IN
                              (SELECT source_id FROM jobs WHERE status='cleaned')""")
                db.execute("""UPDATE sources SET identity=NULL WHERE id IN
                              (SELECT source_id FROM jobs WHERE status='cleaned')""")
            return count


# Expose Phase 3 creator types for callers and `python -S` compatibility.
from .creator import CheckResult, CreatorProfile  # noqa: E402
