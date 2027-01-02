"""Shared PostgreSQL-backed JSON state store using ``app_state_records``.

Provides sync and async helpers so application modules can persist state in
PostgreSQL (matching the ``data_json`` namespace convention created by
``scripts/migrate_json_to_db.py``) while keeping a best-effort local JSON cache
for offline inspection and graceful fallback.

Set ``STOCKPULSE_STATE_STORE=file`` to bypass PostgreSQL (useful in isolated
tests or offline scripts).
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

logger = logging.getLogger("state_store")

DEFAULT_NAMESPACE = "data_json"
EXECUTION_CONTROL_NAMESPACE = "paper_execution_control"

# Process-local (host-wide within one process) deny latches for suspensions that
# could not yet be persisted to PostgreSQL. They are cleared only by a successful
# explicit reconcile/resume or once the durable shared record has been written.
_PENDING_SUSPENSIONS: set[str] = set()
_PENDING_SUSPENSIONS_LOCK = threading.Lock()


def _mark_pending_suspension(account_id: str) -> None:
    with _PENDING_SUSPENSIONS_LOCK:
        _PENDING_SUSPENSIONS.add(account_id)


def _clear_pending_suspension(account_id: str) -> None:
    with _PENDING_SUSPENSIONS_LOCK:
        _PENDING_SUSPENSIONS.discard(account_id)


def _has_pending_suspension(account_id: str) -> bool:
    with _PENDING_SUSPENSIONS_LOCK:
        return account_id in _PENDING_SUSPENSIONS


class PersistenceError(RuntimeError):
    """The authoritative state could not be read or written."""


class ExecutionSuspendedError(PersistenceError):
    """Paper execution requires explicit reconciliation before continuing."""


class IdempotencyConflictError(ValueError):
    """An idempotency key was reused with different request parameters."""


def execution_lock_statement(account_id: str):
    from sqlalchemy import text

    # Serializes even first writes, when there is no account row to lock yet.
    return text("SELECT pg_advisory_xact_lock(hashtext(:account))").bindparams(
        account=f"paper_execution:{account_id}"
    )


def execution_control_statement(account_id: str):
    from sqlalchemy import select
    from db.models import AppStateRecord

    return select(AppStateRecord).where(
        AppStateRecord.namespace == EXECUTION_CONTROL_NAMESPACE,
        AppStateRecord.key == account_id,
    ).execution_options(populate_existing=True)


class PaperExecutionControl:
    """PostgreSQL execution block, with a local deny-only latch for total outages."""

    def __init__(self, account_id: str, cache_path: str | Path):
        self.account_id = account_id
        self.marker = Path(f"{cache_path}.execution-block")
        self.blocked = False
        self._retry_lock = threading.Lock()
        self._retry_stop = threading.Event()
        self._retry_thread: Optional[threading.Thread] = None

    @property
    def locally_blocked(self):
        return self.blocked or self.marker.exists() or _has_pending_suspension(self.account_id)

    def check(self, record=None):
        if self.locally_blocked or (
            record is not None and (
                record.payload_json.get("suspended") is not False or record.payload_json.get("pending")
            )
        ):
            raise self.suspension_error()

    def suspension_error(self):
        return ExecutionSuspendedError(f"Paper execution suspended for {self.account_id}; reconcile and resume")

    def publish_local_block(self):
        # Convert an outage latch to the shared database record on the first
        # attempt after recovery. This attempt still requires explicit resume.
        if not self.locally_blocked:
            return
        if self.blocked or self.marker.exists():
            self.suspend()
        else:
            self._attempt_durable_suspension()
        raise self.suspension_error()

    def _attempt_durable_suspension(self) -> bool:
        """Best-effort write of the shared suspension record while keeping local deny."""
        try:
            self._persist(True)
        except Exception:
            logger.warning("Could not persist paper suspension for %s", self.account_id)
            _mark_pending_suspension(self.account_id)
            self._start_retry()
            return False
        _clear_pending_suspension(self.account_id)
        self._stop_retry()
        return True

    def _start_retry(self) -> None:
        with self._retry_lock:
            thread = self._retry_thread
            if thread is not None and thread.is_alive():
                return
            stop = threading.Event()
            self._retry_stop = stop

            def retry_loop():
                delay = 0.05
                deadline = time.monotonic() + 30.0
                while not stop.is_set() and time.monotonic() < deadline:
                    try:
                        self._persist(True)
                    except Exception:
                        stop.wait(delay)
                        delay = min(1.0, delay * 2)
                    else:
                        _clear_pending_suspension(self.account_id)
                        return

            thread = threading.Thread(
                target=retry_loop, daemon=True, name=f"paper-suspend-{self.account_id}",
            )
            self._retry_thread = thread
            thread.start()

    def _stop_retry(self) -> None:
        with self._retry_lock:
            self._retry_stop.set()
            thread = self._retry_thread
            self._retry_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def record(self, session):
        session.execute(execution_lock_statement(self.account_id))
        return session.execute(execution_control_statement(self.account_id)).scalar_one_or_none()

    def update_record(self, session, record, **changes):
        from db.models import AppStateRecord

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        payload = {"suspended": False, **(record.payload_json if record is not None else {}),
                   **changes, "updated_at": now.isoformat()}
        if record is None:
            session.add(AppStateRecord(
                namespace=EXECUTION_CONTROL_NAMESPACE, key=self.account_id,
                payload_json=payload, updated_at=now,
            ))
        else:
            record.payload_json = payload
            record.updated_at = now

    def reserve(self, session, record):
        """Stage a durable intent before attempting account or ledger writes."""
        token = uuid4().hex
        self.update_record(session, record, pending=token)
        return token

    def check_reservation(self, record, token):
        if (self.locally_blocked or record is None or record.payload_json.get("suspended")
                or record.payload_json.get("pending") != token):
            raise self.suspension_error()

    def _persist(self, suspended: bool, reconcile=None):
        from db.database import sync_session_factory
        if not _db_enabled(self.account_id):
            raise PersistenceError("Paper execution requires PostgreSQL")
        with sync_session_factory() as session:
            record = self.record(session)
            if reconcile is not None:
                reconcile(session, record)
            self.update_record(session, record, suspended=suspended, **({} if suspended else {"pending": None}))
            session.commit()

    def suspend(self):
        self.blocked = True
        try:
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            with self.marker.open("wb") as marker:
                os.fsync(marker.fileno())
            directory = os.open(self.marker.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            logger.exception("Could not write paper execution block for %s", self.account_id)
        # Keep the local deny marker even when the shared record write succeeds;
        # only explicit reconcile/resume clears it.
        self._attempt_durable_suspension()

    def clear_local_block(self):
        self._stop_retry()
        self.marker.unlink(missing_ok=True)
        self.blocked = False
        _clear_pending_suspension(self.account_id)

    def resume(self, reconcile=None):
        self._stop_retry()
        try:
            self._persist(False, reconcile)
            self.clear_local_block()
        except Exception as exc:
            self.suspend()
            if isinstance(exc, PersistenceError):
                raise
            raise PersistenceError("Could not resume paper execution") from exc


def _db_enabled(db_key: Optional[str]) -> bool:
    if not db_key:
        return False
    return os.getenv("STOCKPULSE_STATE_STORE", "db").strip().lower() != "file"


def _wrap_payload(payload: Any) -> dict:
    """Wrap non-dict payloads (e.g. lists) to match ``app_state_records`` schema."""
    if isinstance(payload, dict):
        return payload
    return {"items": payload}


def _unwrap_payload(stored: Any, *, expect_list: bool = False) -> Any:
    if expect_list and isinstance(stored, dict) and list(stored.keys()) == ["items"] and isinstance(stored["items"], list):
        return stored["items"]
    return stored


def _write_json_cache(cache_path: Optional[str | Path], payload: Any) -> None:
    if not cache_path:
        return
    path = Path(cache_path)
    temp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(payload, stream, indent=2)
        temp.replace(path)
    except (OSError, TypeError, ValueError) as exc:
        logger.warning("Failed to write JSON state cache %s: %s", cache_path, exc)
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                logger.warning("Failed to remove temporary state cache %s", temp)


def _read_json_file(fallback_path: Optional[str | Path]) -> tuple[bool, Any]:
    if not fallback_path:
        return False, None
    path = Path(fallback_path)
    if not path.exists():
        return False, None
    try:
        return True, json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Failed to read JSON fallback %s: %s", fallback_path, exc)
        return False, None


def get_state_updated_at(
    db_key: Optional[str],
    *,
    namespace: str = DEFAULT_NAMESPACE,
) -> Optional[datetime]:
    """Fetch only ``updated_at`` for ``namespace:db_key`` to avoid downloading large JSON blobs."""
    if not _db_enabled(db_key):
        return None
    from db.database import sync_session_factory
    from db.models import AppStateRecord

    with sync_session_factory() as session:
        return session.query(AppStateRecord.updated_at).filter(
            AppStateRecord.namespace == namespace,
            AppStateRecord.key == db_key,
        ).scalar()


def load_state(
    db_key: Optional[str],
    *,
    namespace: str = DEFAULT_NAMESPACE,
    fallback_path: Optional[str | Path] = None,
    default: Any = None,
    expect_list: bool = False,
    authoritative: bool = False,
) -> Any:
    """Load state from PostgreSQL, falling back to ``fallback_path`` or ``default``."""
    if _db_enabled(db_key):
        try:
            from db.database import sync_session_factory
            from db.models import AppStateRecord

            with sync_session_factory() as session:
                record = session.query(AppStateRecord).filter(
                    AppStateRecord.namespace == namespace,
                    AppStateRecord.key == db_key,
                ).one_or_none()
                if record is not None and record.payload_json is not None:
                    data = _unwrap_payload(record.payload_json, expect_list=expect_list)
                    if not authoritative:
                        _write_json_cache(fallback_path, data)
                    return data
        except Exception as exc:
            if authoritative:
                raise PersistenceError(f"Could not load authoritative state {namespace}:{db_key}") from exc
            logger.warning("Failed to load state '%s:%s' from PostgreSQL: %s", namespace, db_key, exc)

    if authoritative:
        if not _db_enabled(db_key):
            raise PersistenceError(f"Authoritative state {namespace}:{db_key} requires PostgreSQL")
        return default() if callable(default) else default
    found, data = _read_json_file(fallback_path)
    if found:
        return data
    return default() if callable(default) else default


def _publish_wakeup_after_commit(wakeup_channel: Optional[str], wakeup_obj=None) -> None:
    """Publish an advisory wake-up strictly after commit; never raise on failure."""
    if not wakeup_channel:
        return
    try:
        if wakeup_obj is None:
            from core.cache import get_default_wakeup

            wakeup_obj = get_default_wakeup()
        wakeup_obj.publish(wakeup_channel, "1")
    except Exception as exc:
        logger.warning("Post-commit outbox wake-up failed; fallback polling remains active (%s)", type(exc).__name__)


async def _apublish_wakeup_after_commit(wakeup_channel: Optional[str], wakeup_obj=None) -> None:
    if not wakeup_channel:
        return
    try:
        import asyncio

        if wakeup_obj is None:
            from core.cache import get_default_wakeup

            wakeup_obj = get_default_wakeup()
        if hasattr(wakeup_obj, "apublish"):
            await wakeup_obj.apublish(wakeup_channel, "1")
        else:
            await asyncio.to_thread(wakeup_obj.publish, wakeup_channel, "1")
    except Exception as exc:
        logger.warning("Post-commit outbox wake-up failed; fallback polling remains active (%s)", type(exc).__name__)


def _effective_outbox_wakeup_channel(wakeup_channel: Optional[str], outbox_events: Optional[list[dict]]) -> Optional[str]:
    if wakeup_channel:
        return wakeup_channel
    if not outbox_events:
        return None
    try:
        if any(not str(entry.get("event_name") or "").startswith("paper.telegram.") for entry in outbox_events):
            from core.workflows.outbox import workflow_outbox_wakeup_channel

            return workflow_outbox_wakeup_channel()
    except Exception:
        return None
    return None


def save_state(
    db_key: Optional[str],
    payload: Any,
    *,
    namespace: str = DEFAULT_NAMESPACE,
    cache_path: Optional[str | Path] = None,
    authoritative: bool = False,
    session=None,
    outbox_events: Optional[list[dict]] = None,
    wakeup_channel: Optional[str] = None,
    wakeup=None,
) -> bool:
    """In authoritative mode, mirror only after commit and raise on DB failure.

    When ``outbox_events`` are supplied they are inserted into ``outbox_events``
    in the *same* transaction as this state row and committed together, so a
    rollback never leaves orphan outbox rows. Any Redis wake-up on ``wakeup_channel``
    is published only after PostgreSQL commit succeeds (never on rollback, and
    only when a new outbox row was actually inserted unless ``outbox_events`` is None).
    """
    if not authoritative:
        _write_json_cache(cache_path, payload)
    if not _db_enabled(db_key):
        if authoritative:
            raise PersistenceError(f"Authoritative state {namespace}:{db_key} requires PostgreSQL")
        return False

    wrapped = _wrap_payload(payload)
    inserted_outbox = 0
    try:
        from sqlalchemy import update
        from sqlalchemy.exc import IntegrityError
        from db.database import sync_session_factory
        from db.models import AppStateRecord

        outbox_repo = None
        if outbox_events:
            from core.postgres_outbox import get_postgres_outbox

            outbox_repo = get_postgres_outbox()

        def stage_outbox(db_session) -> int:
            if outbox_repo is None:
                return 0
            # Flush inside the transaction; commit belongs solely to this boundary.
            inserted_ids = outbox_repo.enqueue_many(outbox_events, session=db_session)
            db_session.flush()
            return len(inserted_ids)

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        where = (AppStateRecord.namespace == namespace, AppStateRecord.key == db_key)
        # An execution caller can supply its already locked transaction.
        with (nullcontext(session) if session is not None else sync_session_factory()) as db_session:
            result = db_session.execute(
                update(AppStateRecord).where(*where).values(payload_json=wrapped, updated_at=now)
            )
            if result.rowcount == 0:
                db_session.add(
                    AppStateRecord(
                        namespace=namespace,
                        key=db_key,
                        payload_json=wrapped,
                        updated_at=now,
                    )
                )
            inserted_outbox = stage_outbox(db_session)
            try:
                db_session.commit()
            except IntegrityError:
                if session is not None:
                    raise
                # Another writer inserted the row first; update it without reloading JSON.
                db_session.rollback()
                db_session.execute(
                    update(AppStateRecord).where(*where).values(payload_json=wrapped, updated_at=now)
                )
                inserted_outbox = stage_outbox(db_session)
                db_session.commit()
    except PersistenceError:
        raise
    except Exception as exc:
        if session is not None:
            try:
                session.rollback()
            except Exception:
                pass
        if authoritative:
            raise PersistenceError(f"Could not persist authoritative state {namespace}:{db_key}") from exc
        logger.warning("Failed to persist state '%s:%s' to PostgreSQL: %s", namespace, db_key, exc)
        return False
    if authoritative:
        _write_json_cache(cache_path, payload)
    if outbox_events is None or inserted_outbox > 0:
        _publish_wakeup_after_commit(_effective_outbox_wakeup_channel(wakeup_channel, outbox_events), wakeup)
    return True


async def async_load_state(
    db_key: Optional[str],
    *,
    namespace: str = DEFAULT_NAMESPACE,
    fallback_path: Optional[str | Path] = None,
    default: Any = None,
    expect_list: bool = False,
    authoritative: bool = False,
) -> Any:
    """Async version of :func:`load_state` using ``async_session_factory``."""
    if _db_enabled(db_key):
        try:
            from sqlalchemy import select
            from db.database import async_session_factory
            from db.models import AppStateRecord

            async with async_session_factory() as session:
                result = await session.execute(
                    select(AppStateRecord).where(
                        AppStateRecord.namespace == namespace,
                        AppStateRecord.key == db_key,
                    )
                )
                record = result.scalar_one_or_none()
                if record is not None and record.payload_json is not None:
                    data = _unwrap_payload(record.payload_json, expect_list=expect_list)
                    if not authoritative:
                        _write_json_cache(fallback_path, data)
                    return data
        except Exception as exc:
            if authoritative:
                raise PersistenceError(f"Could not load authoritative state {namespace}:{db_key}") from exc
            logger.warning("Failed to async-load state '%s:%s' from PostgreSQL: %s", namespace, db_key, exc)

    if authoritative:
        if not _db_enabled(db_key):
            raise PersistenceError(f"Authoritative state {namespace}:{db_key} requires PostgreSQL")
        return default() if callable(default) else default
    found, data = _read_json_file(fallback_path)
    if found:
        return data
    return default() if callable(default) else default


async def async_save_state(
    db_key: Optional[str],
    payload: Any,
    *,
    namespace: str = DEFAULT_NAMESPACE,
    cache_path: Optional[str | Path] = None,
    authoritative: bool = False,
    outbox_events: Optional[list[dict]] = None,
    wakeup_channel: Optional[str] = None,
    wakeup=None,
) -> bool:
    """Async version of :func:`save_state` using ``async_session_factory``."""
    if not authoritative:
        _write_json_cache(cache_path, payload)
    if not _db_enabled(db_key):
        if authoritative:
            raise PersistenceError(f"Authoritative state {namespace}:{db_key} requires PostgreSQL")
        return False

    wrapped = _wrap_payload(payload)
    inserted_outbox = 0
    try:
        from sqlalchemy import update
        from sqlalchemy.exc import IntegrityError
        from db.database import async_session_factory
        from db.models import AppStateRecord

        outbox_repo = None
        if outbox_events:
            from core.postgres_outbox import get_postgres_outbox

            outbox_repo = get_postgres_outbox()

        async def stage_outbox(db_session) -> int:
            if outbox_repo is None:
                return 0
            inserted_ids = await outbox_repo.aenqueue_many(outbox_events, session=db_session)
            await db_session.flush()
            return len(inserted_ids)

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        where = (AppStateRecord.namespace == namespace, AppStateRecord.key == db_key)
        async with async_session_factory() as session:
            result = await session.execute(
                update(AppStateRecord).where(*where).values(payload_json=wrapped, updated_at=now)
            )
            if result.rowcount == 0:
                session.add(
                    AppStateRecord(
                        namespace=namespace,
                        key=db_key,
                        payload_json=wrapped,
                        updated_at=now,
                    )
                )
            inserted_outbox = await stage_outbox(session)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                await session.execute(
                    update(AppStateRecord).where(*where).values(payload_json=wrapped, updated_at=now)
                )
                inserted_outbox = await stage_outbox(session)
                await session.commit()
    except Exception as exc:
        if authoritative:
            raise PersistenceError(f"Could not persist authoritative state {namespace}:{db_key}") from exc
        logger.warning("Failed to async-persist state '%s:%s' to PostgreSQL: %s", namespace, db_key, exc)
        return False
    if authoritative:
        _write_json_cache(cache_path, payload)
    if outbox_events is None or inserted_outbox > 0:
        await _apublish_wakeup_after_commit(_effective_outbox_wakeup_channel(wakeup_channel, outbox_events), wakeup)
    return True
