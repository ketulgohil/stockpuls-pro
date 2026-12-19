"""Durable worker state for the paper experiment (SQLite).

Stage 1 persists the pieces needed to keep a single continuously running
worker honest:

* a database lease with a monotonically increasing fencing token so two
  workers can never both own the experiment,
* a heartbeat record so an external watchdog can alert on disappearance,
* an append-only health incident log.

The store is deliberately separate from the manual paper desk's JSON files
and from the app database. The schema is small and portable to PostgreSQL.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterator, List, Optional

from core.trader_core.calendar import IST

SCHEMA_VERSION = 2


class LeaseLostError(RuntimeError):
    """Raised when a worker attempts to write without owning the lease."""


@dataclass(frozen=True)
class LeaseInfo:
    owner_id: str
    fencing_token: int
    acquired_at: datetime
    heartbeat_at: datetime
    expires_at: datetime


def _now_epoch(now: Optional[datetime] = None) -> float:
    if now is None:
        return time.time()
    if now.tzinfo is None:
        return now.replace(tzinfo=IST).timestamp()
    return now.timestamp()


def _to_dt(value: float) -> datetime:
    return datetime.fromtimestamp(value, IST)


class ExperimentStore:
    """SQLite-backed lease, heartbeat and incident store."""

    def __init__(self, db_path: str = "data/experiment/experiment.db") -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            directory = os.path.dirname(os.path.abspath(db_path))
            if directory:
                os.makedirs(directory, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, timeout=15.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # Concurrent first starts can race for the journal-mode change even
        # with busy_timeout. Retry only lock contention, never schema errors.
        for attempt in range(6):
            try:
                self._conn.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) or attempt == 5:
                    self._conn.close()
                    raise
                time.sleep(0.05 * 2**attempt)
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._initialize()
        self._conn.execute("CREATE INDEX IF NOT EXISTS heartbeat_time ON worker_heartbeat(at)")

    # ------------------------------------------------------------------
    # Schema / lifecycle
    # ------------------------------------------------------------------
    def _initialize(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS experiment_schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at REAL NOT NULL
                )
                """
            )
            row = self._conn.execute(
                "SELECT MAX(version) AS v FROM experiment_schema_version"
            ).fetchone()
            version = int(row["v"]) if row and row["v"] is not None else 0
            # Older stores may have a version marker but lack worker tables.
            if version < 1 or not self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_heartbeat'"
            ).fetchone():
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS worker_lease (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        owner_id TEXT NOT NULL,
                        fencing_token INTEGER NOT NULL,
                        acquired_at REAL NOT NULL,
                        heartbeat_at REAL NOT NULL,
                        expires_at REAL NOT NULL
                    )
                    """
                )
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS worker_heartbeat (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id TEXT NOT NULL,
                        fencing_token INTEGER NOT NULL,
                        at REAL NOT NULL,
                        status TEXT NOT NULL,
                        detail TEXT
                    )
                    """
                )
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS health_incidents (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        at REAL NOT NULL,
                        kind TEXT NOT NULL,
                        detail TEXT NOT NULL,
                        symbol TEXT
                    )
                    """
                )
                self._conn.execute(
                    "INSERT OR IGNORE INTO experiment_schema_version(version, applied_at) VALUES (1, ?)",
                    (time.time(),),
                )
                version = max(version, 1)
            if version < 2:
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS bar_reconciliations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        at REAL NOT NULL,
                        session_date TEXT,
                        ok INTEGER NOT NULL,
                        report_json TEXT NOT NULL
                    )
                    """
                )
                self._conn.execute(
                    "INSERT OR IGNORE INTO experiment_schema_version(version, applied_at) VALUES (2, ?)",
                    (time.time(),),
                )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # ------------------------------------------------------------------
    # Lease
    # ------------------------------------------------------------------
    def _row_to_lease(self, row: sqlite3.Row) -> LeaseInfo:
        return LeaseInfo(
            owner_id=row["owner_id"],
            fencing_token=int(row["fencing_token"]),
            acquired_at=_to_dt(float(row["acquired_at"])),
            heartbeat_at=_to_dt(float(row["heartbeat_at"])),
            expires_at=_to_dt(float(row["expires_at"])),
        )

    def acquire_lease(
        self,
        owner_id: str,
        ttl_seconds: float,
        now: Optional[datetime] = None,
    ) -> Optional[LeaseInfo]:
        """Acquire or renew the lease.

        Returns ``None`` while another live owner holds it. Taking over an
        expired lease increments the fencing token so stale writers are
        rejected.
        """
        current_ts = _now_epoch(now)
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
            if row is not None and float(row["expires_at"]) > current_ts and row["owner_id"] != owner_id:
                return None
            if row is None:
                token = 1
                acquired = current_ts
            elif row["owner_id"] == owner_id and float(row["expires_at"]) > current_ts:
                token = int(row["fencing_token"])
                acquired = float(row["acquired_at"])
            else:
                token = int(row["fencing_token"]) + 1
                acquired = current_ts
            expires = current_ts + ttl_seconds
            conn.execute(
                """
                INSERT INTO worker_lease(id, owner_id, fencing_token, acquired_at, heartbeat_at, expires_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    owner_id = excluded.owner_id,
                    fencing_token = excluded.fencing_token,
                    acquired_at = excluded.acquired_at,
                    heartbeat_at = excluded.heartbeat_at,
                    expires_at = excluded.expires_at
                """,
                (owner_id, token, acquired, current_ts, expires),
            )
        return LeaseInfo(owner_id, token, _to_dt(acquired), _to_dt(current_ts), _to_dt(expires))

    def renew_lease(
        self,
        owner_id: str,
        fencing_token: int,
        ttl_seconds: float,
        now: Optional[datetime] = None,
    ) -> bool:
        current_ts = _now_epoch(now)
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
            if (
                row is None
                or row["owner_id"] != owner_id
                or int(row["fencing_token"]) != int(fencing_token)
                or float(row["expires_at"]) <= current_ts
            ):
                return False
            conn.execute(
                "UPDATE worker_lease SET heartbeat_at = ?, expires_at = ? WHERE id = 1",
                (current_ts, current_ts + ttl_seconds),
            )
        return True

    def release_lease(self, owner_id: str, fencing_token: int) -> bool:
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
            if row is None or row["owner_id"] != owner_id or int(row["fencing_token"]) != int(fencing_token):
                return False
            conn.execute("DELETE FROM worker_lease WHERE id = 1")
        return True

    def current_lease(self) -> Optional[LeaseInfo]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
        return self._row_to_lease(row) if row is not None else None

    def verify_lease(self, owner_id: str, fencing_token: int, now: Optional[datetime] = None) -> bool:
        """True only if this owner/token currently owns an unexpired lease."""
        current_ts = _now_epoch(now)
        with self._lock:
            row = self._conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
        return bool(
            row is not None
            and row["owner_id"] == owner_id
            and int(row["fencing_token"]) == int(fencing_token)
            and float(row["expires_at"]) > current_ts
        )

    # ------------------------------------------------------------------
    # Heartbeat and incidents
    # ------------------------------------------------------------------
    def record_heartbeat(
        self,
        owner_id: str,
        fencing_token: int,
        status: str,
        detail: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> None:
        current_ts = _now_epoch(now)
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
            if (
                row is None
                or row["owner_id"] != owner_id
                or int(row["fencing_token"]) != int(fencing_token)
                or float(row["expires_at"]) <= current_ts
            ):
                raise LeaseLostError("worker no longer owns an active lease")
            conn.execute(
                "UPDATE worker_lease SET heartbeat_at = ? WHERE id = 1",
                (current_ts,),
            )
            conn.execute(
                "INSERT INTO worker_heartbeat(owner_id, fencing_token, at, status, detail) VALUES (?, ?, ?, ?, ?)",
                (owner_id, int(fencing_token), current_ts, str(status), detail),
            )

    def latest_heartbeat(self) -> Optional[Dict[str, object]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM worker_heartbeat ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {
            "owner_id": row["owner_id"],
            "fencing_token": int(row["fencing_token"]),
            "at": _to_dt(float(row["at"])).isoformat(),
            "status": row["status"],
            "detail": row["detail"],
        }

    def record_incident(
        self,
        kind: str,
        detail: str,
        symbol: Optional[str] = None,
        at: Optional[datetime] = None,
    ) -> int:
        when = _now_epoch(at)
        with self._transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO health_incidents(at, kind, detail, symbol) VALUES (?, ?, ?, ?)",
                (when, str(kind), str(detail), symbol),
            )
            return int(cursor.lastrowid)

    def list_incidents(self, limit: int = 100) -> List[Dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM health_incidents ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "at": _to_dt(float(row["at"])).isoformat(),
                "kind": row["kind"],
                "detail": row["detail"],
                "symbol": row["symbol"],
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Bar reconciliation reports
    # ------------------------------------------------------------------
    def record_reconciliation(self, report: object, at: Optional[datetime] = None) -> int:
        payload = report.to_dict() if hasattr(report, "to_dict") else dict(report)  # type: ignore[arg-type]
        when = _now_epoch(at)
        with self._transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO bar_reconciliations(at, session_date, ok, report_json) VALUES (?, ?, ?, ?)",
                (
                    when,
                    str(payload.get("session_date", "")),
                    1 if payload.get("ok") else 0,
                    json.dumps(payload, sort_keys=True),
                ),
            )
            return int(cursor.lastrowid)

    def list_reconciliations(self, limit: int = 20) -> List[Dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM bar_reconciliations ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        results: List[Dict[str, object]] = []
        for row in rows:
            results.append({
                "id": int(row["id"]),
                "at": _to_dt(float(row["at"])).isoformat(),
                "session_date": row["session_date"],
                "ok": bool(row["ok"]),
                "report": json.loads(row["report_json"]),
            })
        return results
