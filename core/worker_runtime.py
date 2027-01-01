"""Singleton worker lease coordination, restart reconciliation, and readiness checks.

Uses the same SQLite fencing-token lease pattern as ``core/experiment/state.py``
so multiple local app instances cannot simultaneously own background jobs.
No external broker, CI/CD, or cloud dependency is required.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_LEASE_TTL_SECONDS = 90.0
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 10.0


def _default_lease_db_path() -> Path:
    env_path = os.getenv("STOCKPULSE_WORKER_LEASE_DB", "").strip()
    if env_path:
        return Path(env_path)
    return Path("data") / "runtime" / "worker_lease.sqlite"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _now_epoch(now: Optional[datetime] = None) -> float:
    dt = now if now is not None else _utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


@dataclass(frozen=True)
class AppLeaseInfo:
    owner_id: str
    fencing_token: int
    acquired_at: float
    heartbeat_at: float
    expires_at: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "owner_id": self.owner_id,
            "fencing_token": self.fencing_token,
            "acquired_at": datetime.fromtimestamp(self.acquired_at, tz=timezone.utc).isoformat(),
            "heartbeat_at": datetime.fromtimestamp(self.heartbeat_at, tz=timezone.utc).isoformat(),
            "expires_at": datetime.fromtimestamp(self.expires_at, tz=timezone.utc).isoformat(),
        }


class SingletonWorkerLease:
    """Process-safe SQLite fencing-token lease for singleton app background jobs."""

    def __init__(self, db_path: Optional[Path | str] = None, lease_name: str = "app_workers") -> None:
        self.db_path = Path(db_path) if db_path is not None else _default_lease_db_path()
        self.lease_name = lease_name
        self._lock = threading.RLock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_worker_lease (
                        lease_name TEXT PRIMARY KEY,
                        owner_id TEXT NOT NULL,
                        fencing_token INTEGER NOT NULL,
                        acquired_at REAL NOT NULL,
                        heartbeat_at REAL NOT NULL,
                        expires_at REAL NOT NULL
                    )
                    """
                )
            finally:
                conn.close()

    def _row_to_info(self, row: sqlite3.Row) -> AppLeaseInfo:
        return AppLeaseInfo(
            owner_id=str(row["owner_id"]),
            fencing_token=int(row["fencing_token"]),
            acquired_at=float(row["acquired_at"]),
            heartbeat_at=float(row["heartbeat_at"]),
            expires_at=float(row["expires_at"]),
        )

    def acquire(
        self,
        owner_id: str,
        ttl_seconds: float = DEFAULT_LEASE_TTL_SECONDS,
        now: Optional[datetime] = None,
    ) -> Optional[AppLeaseInfo]:
        """Acquire or renew the singleton lease.

        Returns ``None`` when another live owner currently holds the lease.
        Taking over an expired lease increments ``fencing_token``.
        """
        current_ts = _now_epoch(now)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM app_worker_lease WHERE lease_name = ?",
                    (self.lease_name,),
                ).fetchone()
                if row is not None and float(row["expires_at"]) > current_ts and str(row["owner_id"]) != owner_id:
                    conn.execute("ROLLBACK")
                    return None
                if row is None:
                    token = 1
                    acquired = current_ts
                elif str(row["owner_id"]) == owner_id and float(row["expires_at"]) > current_ts:
                    token = int(row["fencing_token"])
                    acquired = float(row["acquired_at"])
                else:
                    token = int(row["fencing_token"]) + 1
                    acquired = current_ts
                expires = current_ts + float(ttl_seconds)
                conn.execute(
                    """
                    INSERT INTO app_worker_lease(lease_name, owner_id, fencing_token, acquired_at, heartbeat_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(lease_name) DO UPDATE SET
                        owner_id = excluded.owner_id,
                        fencing_token = excluded.fencing_token,
                        acquired_at = excluded.acquired_at,
                        heartbeat_at = excluded.heartbeat_at,
                        expires_at = excluded.expires_at
                    """,
                    (self.lease_name, owner_id, token, acquired, current_ts, expires),
                )
                conn.execute("COMMIT")
                return AppLeaseInfo(owner_id, token, acquired, current_ts, expires)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def renew(
        self,
        owner_id: str,
        fencing_token: int,
        ttl_seconds: float = DEFAULT_LEASE_TTL_SECONDS,
        now: Optional[datetime] = None,
    ) -> bool:
        """Renew the lease only if ``(owner_id, fencing_token)`` still holds an unexpired lease."""
        current_ts = _now_epoch(now)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM app_worker_lease WHERE lease_name = ?",
                    (self.lease_name,),
                ).fetchone()
                if (
                    row is None
                    or str(row["owner_id"]) != owner_id
                    or int(row["fencing_token"]) != int(fencing_token)
                    or float(row["expires_at"]) <= current_ts
                ):
                    conn.execute("ROLLBACK")
                    return False
                conn.execute(
                    "UPDATE app_worker_lease SET heartbeat_at = ?, expires_at = ? WHERE lease_name = ?",
                    (current_ts, current_ts + float(ttl_seconds), self.lease_name),
                )
                conn.execute("COMMIT")
                return True
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def release(self, owner_id: str, fencing_token: int) -> bool:
        """Release the lease only if held by ``(owner_id, fencing_token)``."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM app_worker_lease WHERE lease_name = ?",
                    (self.lease_name,),
                ).fetchone()
                if (
                    row is None
                    or str(row["owner_id"]) != owner_id
                    or int(row["fencing_token"]) != int(fencing_token)
                ):
                    conn.execute("ROLLBACK")
                    return False
                conn.execute(
                    "DELETE FROM app_worker_lease WHERE lease_name = ?",
                    (self.lease_name,),
                )
                conn.execute("COMMIT")
                return True
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def current(self) -> Optional[AppLeaseInfo]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM app_worker_lease WHERE lease_name = ?",
                    (self.lease_name,),
                ).fetchone()
                return self._row_to_info(row) if row is not None else None
            finally:
                conn.close()

    def verify(self, owner_id: str, fencing_token: int, now: Optional[datetime] = None) -> bool:
        current_ts = _now_epoch(now)
        info = self.current()
        return bool(
            info is not None
            and info.owner_id == owner_id
            and info.fencing_token == int(fencing_token)
            and info.expires_at > current_ts
        )


@dataclass
class ReconciliationReport:
    reconciled_at: str
    previous_owner: Optional[str] = None
    previous_token: Optional[int] = None
    took_over_expired_lease: bool = False
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reconciled_at": self.reconciled_at,
            "previous_owner": self.previous_owner,
            "previous_token": self.previous_token,
            "took_over_expired_lease": self.took_over_expired_lease,
            "notes": list(self.notes),
        }


StartFn = Callable[[], Awaitable[None]]
StopFn = Callable[[], Awaitable[None]]


class WorkerRuntimeManager:
    """Coordinates singleton ownership of app background workers across restarts."""

    def __init__(
        self,
        lease: Optional[SingletonWorkerLease] = None,
        *,
        owner_id: Optional[str] = None,
        ttl_seconds: float = DEFAULT_LEASE_TTL_SECONDS,
        heartbeat_interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    ) -> None:
        self.lease = lease or SingletonWorkerLease()
        self.owner_id = owner_id or f"app-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self.ttl_seconds = float(ttl_seconds)
        self.heartbeat_interval_seconds = float(heartbeat_interval_seconds)
        self.status: str = "idle"  # idle | active | standby | lease_lost | disabled | stopped
        self.lease_info: Optional[AppLeaseInfo] = None
        self.lease_lost_reason: Optional[str] = None
        self.last_heartbeat_at: Optional[str] = None
        self.reconciliation: Optional[ReconciliationReport] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._standby_task: Optional[asyncio.Task] = None
        self._start_fn: Optional[StartFn] = None
        self._stop_fn: Optional[StopFn] = None
        self._jobs_started = False

    @property
    def is_owner(self) -> bool:
        return self.status == "active" and self.lease_info is not None

    async def start(
        self,
        start_fn: StartFn,
        stop_fn: StopFn,
        *,
        disabled: bool = False,
        now: Optional[datetime] = None,
        _standby_retry: bool = False,
    ) -> bool:
        """Attempt to acquire the singleton lease and start background workers.

        Returns ``True`` if this instance owns the lease and started workers,
        or ``False`` if workers are disabled or another instance holds the lease.
        """
        self._start_fn = start_fn
        self._stop_fn = stop_fn
        if disabled:
            self.status = "disabled"
            self.lease_info = None
            return False

        prior = self.lease.current()
        now_dt = now or _utc_now()
        acquired = self.lease.acquire(self.owner_id, ttl_seconds=self.ttl_seconds, now=now_dt)
        if acquired is None:
            self.status = "standby"
            self.lease_info = None
            self.lease_lost_reason = None
            logger.info(
                "Worker runtime %s entering standby; lease held by %s (token=%s)",
                self.owner_id,
                prior.owner_id if prior else "unknown",
                prior.fencing_token if prior else "?",
            )
            if not _standby_retry and self._standby_task is None:
                self._standby_task = asyncio.create_task(
                    self._standby_loop(start_fn, stop_fn)
                )
            return False

        took_over = prior is not None and (prior.owner_id != self.owner_id or prior.expires_at <= _now_epoch(now_dt))
        notes = ["Singleton worker lease acquired"]
        if took_over and prior is not None:
            notes.append(f"Took over expired lease from {prior.owner_id} (token {prior.fencing_token} -> {acquired.fencing_token})")
        self.reconciliation = ReconciliationReport(
            reconciled_at=now_dt.isoformat(),
            previous_owner=prior.owner_id if prior else None,
            previous_token=prior.fencing_token if prior else None,
            took_over_expired_lease=took_over,
            notes=notes,
        )
        self.lease_info = acquired
        self.lease_lost_reason = None
        self.last_heartbeat_at = now_dt.isoformat()
        self.status = "active"
        start_monotonic = time.monotonic()
        try:
            await start_fn()
        except Exception:
            self.lease.release(self.owner_id, acquired.fencing_token)
            self.lease_info = None
            self.status = "stopped"
            self._jobs_started = False
            raise
        elapsed = time.monotonic() - start_monotonic
        verification_now = now_dt + timedelta(seconds=elapsed)
        if not self.lease.verify(self.owner_id, acquired.fencing_token, now=verification_now):
            self.status = "lease_lost"
            self.lease_lost_reason = "lease_expired_or_taken_over_during_startup"
            self.lease_info = None
            self._jobs_started = False
            try:
                await stop_fn()
            except Exception as exc:
                logger.exception("Error stopping workers after startup lease loss: %s", exc)
            return False
        self._jobs_started = True
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        return True

    async def _standby_loop(self, start_fn: StartFn, stop_fn: StopFn) -> None:
        """Retry lease acquisition while in standby or after lease loss, without enabling overlap."""
        try:
            while self.status in ("standby", "lease_lost"):
                await asyncio.sleep(self.heartbeat_interval_seconds)
                if self.status not in ("standby", "lease_lost"):
                    break
                await self.start(
                    start_fn,
                    stop_fn,
                    _standby_retry=True,
                )
        finally:
            if self._standby_task is asyncio.current_task():
                self._standby_task = None

    async def heartbeat_once(self, now: Optional[datetime] = None) -> bool:
        """Renew the held lease once. On lease loss, immediately stop owned jobs."""
        if not self.is_owner or self.lease_info is None:
            return False
        now_dt = now or _utc_now()
        ok = self.lease.renew(
            self.owner_id,
            self.lease_info.fencing_token,
            ttl_seconds=self.ttl_seconds,
            now=now_dt,
        )
        if ok:
            self.last_heartbeat_at = now_dt.isoformat()
            return True

        self.status = "lease_lost"
        self.lease_lost_reason = "lease_expired_or_taken_over"
        logger.error("Worker runtime %s lost singleton lease; stopping background jobs", self.owner_id)
        if self._jobs_started and self._stop_fn is not None:
            self._jobs_started = False
            try:
                await self._stop_fn()
            except Exception as exc:
                logger.exception("Error stopping background jobs after lease loss: %s", exc)
        if self._start_fn is not None and self._stop_fn is not None and self._standby_task is None:
            logger.info(
                "Worker runtime %s scheduling lease recovery loop (interval=%.1fs)",
                self.owner_id,
                self.heartbeat_interval_seconds,
            )
            self._standby_task = asyncio.create_task(
                self._standby_loop(self._start_fn, self._stop_fn)
            )
        return False

    async def _heartbeat_loop(self) -> None:
        while self.is_owner:
            await asyncio.sleep(self.heartbeat_interval_seconds)
            if not await self.heartbeat_once():
                break

    async def stop(self) -> None:
        """Cancel heartbeat loop, stop background jobs if started, and release lease."""
        if self._standby_task is not None:
            self._standby_task.cancel()
            await asyncio.gather(self._standby_task, return_exceptions=True)
            self._standby_task = None
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            await asyncio.gather(self._heartbeat_task, return_exceptions=True)
            self._heartbeat_task = None
        if self._jobs_started and self._stop_fn is not None:
            self._jobs_started = False
            try:
                await self._stop_fn()
            except Exception as exc:
                logger.exception("Error stopping background jobs during shutdown: %s", exc)
        if self.lease_info is not None and self.status == "active":
            self.lease.release(self.owner_id, self.lease_info.fencing_token)
        if self.status != "lease_lost":
            self.status = "stopped"
        self.lease_info = None

    def snapshot(self) -> Dict[str, Any]:
        return {
            "owner_id": self.owner_id,
            "status": self.status,
            "is_owner": self.is_owner,
            "fencing_token": self.lease_info.fencing_token if self.lease_info else None,
            "last_heartbeat_at": self.last_heartbeat_at,
            "lease_lost_reason": self.lease_lost_reason,
            "reconciliation": self.reconciliation.to_dict() if self.reconciliation else None,
            "lease_db": str(self.lease.db_path),
        }


def _ready_db_probe_ttl() -> float:
    try:
        value = float(os.getenv("READY_DB_PROBE_TTL_SECONDS", "15"))
        return max(0.0, min(300.0, value))
    except (TypeError, ValueError):
        return 15.0


_DB_PROBE_CACHE_LOCK = threading.Lock()
_DB_PROBE_FLIGHT_LOCK = threading.Lock()
_DB_PROBE_CACHE: Tuple[float, Tuple[bool, str]] | None = None


def default_db_probe() -> Tuple[bool, str]:
    """Run a single-flight, TTL-cached read-only SELECT 1 against the database."""
    global _DB_PROBE_CACHE
    ttl = _ready_db_probe_ttl()
    now = time.monotonic()
    if ttl > 0:
        with _DB_PROBE_CACHE_LOCK:
            if _DB_PROBE_CACHE is not None and (now - _DB_PROBE_CACHE[0]) < ttl:
                return _DB_PROBE_CACHE[1]
    # Single-flight: concurrent callers wait for the one in-progress probe.
    with _DB_PROBE_FLIGHT_LOCK:
        now = time.monotonic()
        if ttl > 0:
            with _DB_PROBE_CACHE_LOCK:
                if _DB_PROBE_CACHE is not None and (now - _DB_PROBE_CACHE[0]) < ttl:
                    return _DB_PROBE_CACHE[1]
        try:
            from sqlalchemy import text
            from db.database import sync_engine

            with sync_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            result = (True, "ok")
        except Exception as exc:
            # Never expose raw exception text (may contain DSNs/hostnames) on /ready.
            result = (False, type(exc).__name__)
        if ttl > 0:
            with _DB_PROBE_CACHE_LOCK:
                _DB_PROBE_CACHE = (time.monotonic(), result)
        return result


def evaluate_readiness(
    *,
    worker_runtime: Optional[WorkerRuntimeManager],
    upstox_engine: Any = None,
    paper_trial_desk: Any = None,
    db_probe: Optional[Callable[[], Tuple[bool, str]]] = None,
    calendar_ok: Optional[bool] = None,
    require_market_data: bool = False,
) -> Tuple[int, Dict[str, Any]]:
    """Compute HTTP status code and structured readiness payload.

    Returns 503 when the database is unreachable or the worker lease is lost.
    Distinguishes market closure from feed outages and stale quotes, and never
    exposes sensitive error text in public readiness payloads.
    """
    probe = db_probe or default_db_probe
    db_ok, db_detail = probe()
    reasons: List[str] = []

    if not db_ok:
        reasons.append(f"db_unavailable: {db_detail}")

    worker_snap = worker_runtime.snapshot() if worker_runtime is not None else {"status": "unconfigured", "is_owner": False}
    worker_status = str(worker_snap.get("status", "unknown"))
    if worker_status == "lease_lost":
        reasons.append("worker_lease_lost")

    cal_valid = True if calendar_ok is None else bool(calendar_ok)
    if not cal_valid:
        reasons.append("calendar_unavailable")

    kill_switch_active = bool(getattr(paper_trial_desk, "kill_switch", {}).get("active")) if paper_trial_desk is not None else False
    trial_status = str(getattr(paper_trial_desk, "status", "unknown")) if paper_trial_desk is not None else "unknown"
    market_closed = trial_status == "market_closed"
    feed_stale = (not market_closed) and trial_status == "no_fresh_quotes"

    upstox_auth = bool(getattr(getattr(upstox_engine, "client", None), "is_authenticated", False))
    upstox_running = bool(getattr(upstox_engine, "is_running", False))
    market_data_ok = upstox_auth and upstox_running and not feed_stale
    if not market_closed:
        if not (upstox_auth and upstox_running):
            reasons.append("market_data_unavailable")
        elif feed_stale:
            reasons.append("market_data_stale")

    not_ready = (not db_ok) or (worker_status == "lease_lost") or (require_market_data and not market_data_ok and not market_closed)
    if not_ready:
        overall = "not_ready"
        http_status = 503
    elif (not market_data_ok and not market_closed) or kill_switch_active or not cal_valid:
        overall = "degraded"
        http_status = 200
    else:
        overall = "ready"
        http_status = 200

    payload: Dict[str, Any] = {
        "status": overall,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": {
            "database": {"ok": db_ok, "detail": db_detail},
            "calendar": {"ok": cal_valid},
            "worker_runtime": worker_snap,
            "market_data": {
                "ok": market_data_ok,
                "authenticated": upstox_auth,
                "engine_running": upstox_running,
                "market_closed": market_closed,
                "feed_stale": feed_stale,
            },
            "paper_trial": {
                "status": trial_status,
                "kill_switch_active": kill_switch_active,
            },
        },
        "reasons": reasons,
    }
    return http_status, payload
