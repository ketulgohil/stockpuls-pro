"""PostgreSQL transactional outbox repository backed by ``outbox_events``.

PostgreSQL is the source of truth for pending/delivered events. ``idempotency_key``
is unique on ``OutboxEvent``; enqueue uses conflict-do-nothing so replays and
re-persisted state never create duplicate deliveries or reset completed rows.

This repository never talks to Redis. Callers that own a commit boundary publish
any advisory Redis wake-ups strictly after their PostgreSQL commit succeeds.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
import threading
import time
from typing import Any, Dict, Iterable, List, Optional
from uuid import uuid4

from sqlalchemy import and_, case, cast, func, or_, select, update

from db.models import OutboxEvent

logger = logging.getLogger(__name__)

STATUS_PENDING = "PENDING"
STATUS_CLAIMED = "CLAIMED"
STATUS_DISPATCHED = "DISPATCHED"
STATUS_FAILED = "FAILED"

# Reserved lease metadata key inside ``payload_json`` (no schema change required).
_CLAIM_KEY = "__outbox_claim"
_DEFAULT_LEASE_SECONDS = 60.0


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _event_id(value: Optional[str]) -> str:
    if value is None or str(value) == "":
        return uuid4().hex
    text = str(value)
    if len(text) <= 64:
        return text
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _idempotency_key(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("Outbox idempotency_key is required")
    if len(text) > 128:
        return f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"[:128]
    return text


def _clean_payload(raw: Any) -> dict:
    if isinstance(raw, dict):
        return {key: value for key, value in raw.items() if key != _CLAIM_KEY}
    return {} if raw is None else {"value": raw}


def _sanitize_payload(payload: Any) -> dict:
    from core.trader_core.storage.repository import sanitize_storage_data

    clean = sanitize_storage_data(payload if isinstance(payload, dict) else {"value": payload})
    return clean if isinstance(clean, dict) else {"value": clean}


def _row_to_dict(row: OutboxEvent) -> Dict[str, Any]:
    payload = _clean_payload(row.payload_json)
    return {
        "id": row.id,
        "event_id": row.id,
        "event_name": row.event_name,
        "idempotency_key": row.idempotency_key,
        "payload": payload,
        "data": payload,
        "payload_json": json.dumps(payload, default=str),
        "status": row.status,
        "retry_count": int(row.retry_count or 0),
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if hasattr(row.created_at, "isoformat") else row.created_at,
        "dispatched_at": (
            row.dispatched_at.isoformat() if hasattr(row.dispatched_at, "isoformat") else row.dispatched_at
        ),
    }


def _dialect_name(session) -> str:
    try:
        bind = session.get_bind()
        return bind.dialect.name if bind is not None else "postgresql"
    except Exception:
        return "postgresql"


def _name_filter(event_name=None, event_names=None, event_prefix=None):
    clauses = []
    if event_name:
        clauses.append(OutboxEvent.event_name == str(event_name))
    if event_names:
        names = [str(name) for name in event_names if name]
        if names:
            clauses.append(OutboxEvent.event_name.in_(names))
    if event_prefix:
        clauses.append(OutboxEvent.event_name.startswith(str(event_prefix), autoescape=True))
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else or_(*clauses)


def _parse_dispatched_at(value: Any) -> datetime:
    if value is None:
        return _utc_now_naive()
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed


def _is_workflow_event(event_name: Any) -> bool:
    return not str(event_name or "").startswith("paper.telegram.")


def _publish_workflow_wakeup_after_commit(rows: Iterable[Dict[str, Any]]) -> None:
    if not any(_is_workflow_event(row.get("event_name")) for row in rows):
        return
    try:
        from core.workflows.outbox import publish_workflow_outbox_wakeup

        publish_workflow_outbox_wakeup()
    except Exception as exc:
        logger.warning("Workflow outbox wake-up producer failed; fallback polling remains active (%s)", type(exc).__name__)


def _require_claim_token(claim_token: Optional[str]) -> str:
    if not isinstance(claim_token, str) or not claim_token.strip():
        raise ValueError("A non-empty outbox claim_token is required")
    return claim_token


def _claim_payload_token():
    return OutboxEvent.payload_json[_CLAIM_KEY]["token"].as_string()


def _clean_payload_expression(session):
    if _dialect_name(session) == "postgresql":
        from sqlalchemy.dialects.postgresql import JSONB

        return cast(OutboxEvent.payload_json, JSONB).op("-")(_CLAIM_KEY)
    return func.json_remove(OutboxEvent.payload_json, f'$."{_CLAIM_KEY}"')


def _claimed_update(session, event_id, claim_token, **values) -> bool:
    token = _require_claim_token(claim_token)
    stmt = (
        update(OutboxEvent)
        .where(
            OutboxEvent.id == event_id,
            OutboxEvent.status == STATUS_CLAIMED,
            _claim_payload_token() == token,
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    return session.execute(stmt).rowcount == 1


class PostgresOutboxRepository:
    """Sync PostgreSQL outbox repository over ``db.models.OutboxEvent``."""

    def __init__(self, session_factory=None):
        self._session_factory = session_factory

    def _factory(self):
        if self._session_factory is not None:
            return self._session_factory
        from db import database

        # Resolve dynamically so test overrides of database.sync_session_factory apply.
        return database.sync_session_factory

    @contextmanager
    def _transaction(self, session=None):
        if session is not None:
            yield session
            session.flush()
            return
        with self._factory()() as owned:
            try:
                yield owned
                owned.commit()
            except Exception:
                owned.rollback()
                raise

    @staticmethod
    def _normalize_entries(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows = []
        now = _utc_now_naive()
        for entry in events:
            event_name = str(entry.get("event_name") or "").strip()
            if not event_name:
                raise ValueError("Outbox event_name is required")
            body = entry.get("payload") if entry.get("payload") is not None else entry.get("data")
            row = {
                "id": _event_id(entry.get("event_id") or entry.get("id")),
                "event_name": event_name[:128],
                "idempotency_key": _idempotency_key(entry.get("idempotency_key")),
                "payload_json": _sanitize_payload(body if body is not None else {}),
                "status": STATUS_PENDING,
                "retry_count": 0,
                "last_error": None,
                "created_at": now,
                "dispatched_at": None,
            }
            rows.append(row)
        return rows

    @staticmethod
    def _insert_new(session, rows: List[Dict[str, Any]]) -> List[str]:
        """Insert rows with ON CONFLICT DO NOTHING; return newly inserted ids."""
        if not rows:
            return []
        if _dialect_name(session) == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            stmt = (
                pg_insert(OutboxEvent)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
                .returning(OutboxEvent.id)
            )
            return list(session.execute(stmt).scalars().all())

        inserted = []
        for row in rows:
            try:
                with session.begin_nested():
                    session.add(OutboxEvent(**row))
            except Exception as exc:
                from sqlalchemy.exc import IntegrityError

                if isinstance(exc, IntegrityError):
                    continue
                raise
            inserted.append(row["id"])
        session.flush()
        return inserted

    def enqueue(
        self,
        event_name: str,
        payload: Optional[dict] = None,
        idempotency_key: Optional[str] = None,
        *,
        data: Optional[dict] = None,
        event_id: Optional[str] = None,
        session=None,
    ) -> str:
        """Enqueue one event idempotently; return the canonical outbox row id."""
        body = payload if payload is not None else (data if data is not None else {})
        rows = self._normalize_entries([{
            "event_name": event_name,
            "payload": body,
            "idempotency_key": idempotency_key,
            "event_id": event_id,
        }])
        row = rows[0]
        with self._transaction(session) as s:
            inserted = self._insert_new(s, [row])
            if inserted:
                result_id = inserted[0]
            else:
                existing_id = s.scalar(
                    select(OutboxEvent.id).where(OutboxEvent.idempotency_key == row["idempotency_key"])
                )
                result_id = existing_id or row["id"]
        if session is None:
            _publish_workflow_wakeup_after_commit([row])
        return result_id

    def enqueue_event(
        self,
        event_name: str,
        data: Optional[dict] = None,
        idempotency_key: Optional[str] = None,
        event_id: Optional[str] = None,
        *,
        payload: Optional[dict] = None,
        session=None,
    ) -> str:
        """Alias matching SQLite ``OutboxRepository.enqueue_event`` call signature."""
        body = payload if payload is not None else data
        return self.enqueue(
            event_name, body, idempotency_key, event_id=event_id, session=session,
        )

    def enqueue_many(self, events: Iterable[Dict[str, Any]], *, session=None) -> List[str]:
        """Insert events in one transaction and return ids of *newly inserted* rows."""
        rows = self._normalize_entries(events)
        with self._transaction(session) as s:
            inserted = self._insert_new(s, rows)
        if session is None and inserted:
            _publish_workflow_wakeup_after_commit(rows)
        return inserted

    async def aenqueue_many(self, events: Iterable[Dict[str, Any]], *, session) -> List[str]:
        """Async counterpart of :meth:`enqueue_many` on a caller-owned session."""
        rows = self._normalize_entries(events)
        if not rows:
            return []
        if _dialect_name(session) == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            stmt = (
                pg_insert(OutboxEvent)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
                .returning(OutboxEvent.id)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())
        inserted = []
        for row in rows:
            try:
                async with session.begin_nested():
                    session.add(OutboxEvent(**row))
                    await session.flush()
            except Exception as exc:
                from sqlalchemy.exc import IntegrityError

                if isinstance(exc, IntegrityError):
                    continue
                raise
            inserted.append(row["id"])
        await session.flush()
        return inserted

    def _filtered_query(
        self,
        event_name=None,
        event_names=None,
        event_prefix=None,
    ):
        stmt = select(OutboxEvent)
        names_clause = _name_filter(event_name, event_names, event_prefix)
        if names_clause is not None:
            stmt = stmt.where(names_clause)
        return stmt

    def fetch_pending(
        self,
        limit: int = 20,
        *,
        event_name: Optional[str] = None,
        event_names: Optional[Iterable[str]] = None,
        event_prefix: Optional[str] = None,
        session=None,
    ) -> List[Dict[str, Any]]:
        """Fetch ``PENDING`` events ordered by ``created_at`` (oldest first)."""
        count = max(0, int(limit))
        if count == 0:
            return []
        with self._transaction(session) as s:
            stmt = self._filtered_query(event_name, event_names, event_prefix).where(
                OutboxEvent.status == STATUS_PENDING
            ).order_by(OutboxEvent.created_at.asc(), OutboxEvent.id.asc()).limit(count)
            return [_row_to_dict(row) for row in s.scalars(stmt).all()]

    def claim(
        self,
        limit: int = 20,
        *,
        event_name: Optional[str] = None,
        event_names: Optional[Iterable[str]] = None,
        event_prefix: Optional[str] = None,
        lease_seconds: float = _DEFAULT_LEASE_SECONDS,
        session=None,
    ) -> List[Dict[str, Any]]:
        """Atomically claim pending (or expired-lease) rows for one worker.

        Uses ``FOR UPDATE SKIP LOCKED`` on PostgreSQL. Leases carry an expiry in
        ``payload_json`` metadata so rows from crashed workers are reclaimed once
        their lease expires (at-least-once delivery across restarts).
        """
        count = max(0, int(limit))
        if count == 0:
            return []
        now_iso = _utc_now_iso()
        lease_expiry_iso = datetime.fromtimestamp(
            time.time() + float(lease_seconds), tz=timezone.utc,
        ).isoformat(timespec="microseconds")
        lease_column = OutboxEvent.payload_json[_CLAIM_KEY]["expires_at"].as_string()
        claimable = or_(
            OutboxEvent.status == STATUS_PENDING,
            and_(
                OutboxEvent.status == STATUS_CLAIMED,
                lease_column.is_not(None),
                lease_column < now_iso,
            ),
        )
        with self._transaction(session) as s:
            stmt = self._filtered_query(event_name, event_names, event_prefix).where(claimable)
            stmt = stmt.order_by(OutboxEvent.created_at.asc(), OutboxEvent.id.asc()).limit(count)
            if _dialect_name(s) == "postgresql":
                stmt = stmt.with_for_update(skip_locked=True)
            rows = list(s.scalars(stmt).all())
            results = []
            for row in rows:
                clean = _clean_payload(row.payload_json)
                token = uuid4().hex
                row.status = STATUS_CLAIMED
                row.payload_json = {
                    **clean,
                    _CLAIM_KEY: {"token": token, "expires_at": lease_expiry_iso},
                }
                item = _row_to_dict(row)
                item["status"] = STATUS_CLAIMED
                item["claim_token"] = token
                results.append(item)
            s.flush()
            return results

    def mark_dispatched(
        self,
        event_id: str,
        dispatched_at: Optional[Any] = None,
        *,
        session=None,
        claim_token: Optional[str] = None,
    ) -> bool:
        """Mark the matching claimed event ``DISPATCHED`` and clear its lease."""
        stamp = _parse_dispatched_at(dispatched_at)
        with self._transaction(session) as s:
            return _claimed_update(
                s, event_id, claim_token,
                status=STATUS_DISPATCHED, dispatched_at=stamp,
                payload_json=_clean_payload_expression(s),
            )

    # Semantic aliases used by notification consumers.
    def mark_delivered(self, event_id: str, *, session=None, claim_token: Optional[str] = None) -> bool:
        return self.mark_dispatched(event_id, session=session, claim_token=claim_token)

    def mark_sent(self, event_id: str, *, session=None, claim_token: Optional[str] = None) -> bool:
        return self.mark_dispatched(event_id, session=session, claim_token=claim_token)

    def mark_failed(
        self,
        event_id: str,
        error: str,
        max_retries: Optional[int] = 5,
        *,
        session=None,
        claim_token: Optional[str] = None,
    ) -> bool:
        """Record a failed attempt, release the claim, and optionally dead-letter.

        Matches SQLite ``OutboxRepository.mark_failed``: transitions to ``FAILED``
        when ``retry_count`` reaches ``max_retries``. Pass ``max_retries=None`` to
        release back to ``PENDING`` without dead-lettering (e.g. Telegram 429s).
        """
        with self._transaction(session) as s:
            retries = OutboxEvent.retry_count + 1
            dead_letter = max_retries is not None
            status = case(
                (retries >= int(max_retries), STATUS_FAILED),
                else_=STATUS_PENDING,
            ) if dead_letter else STATUS_PENDING
            return _claimed_update(
                s, event_id, claim_token,
                status=status,
                retry_count=retries,
                last_error=str(error or "")[:2000],
                payload_json=_clean_payload_expression(s),
            )

    def mark_pending(self, event_id: str, *, session=None, claim_token: Optional[str] = None) -> bool:
        """Release a claim back to ``PENDING`` without incrementing ``retry_count``."""
        with self._transaction(session) as s:
            return _claimed_update(
                s, event_id, claim_token,
                status=STATUS_PENDING, payload_json=_clean_payload_expression(s),
            )

    release = mark_pending

    def fetch(self, limit: int = 20, **filters) -> List[Dict[str, Any]]:
        """Alias for :meth:`fetch_pending`."""
        return self.fetch_pending(limit=limit, **filters)

    def mark(
        self,
        event_id: str,
        status: str,
        *,
        error: Optional[str] = None,
        session=None,
        claim_token: Optional[str] = None,
    ) -> bool:
        """Set an explicit outbox ``status`` and clear any lease claim."""
        normalized = str(status).upper()
        if normalized == STATUS_DISPATCHED:
            return self.mark_dispatched(event_id, session=session, claim_token=claim_token)
        if normalized == STATUS_PENDING:
            return self.mark_pending(event_id, session=session, claim_token=claim_token)
        if normalized == STATUS_FAILED:
            return self.mark_failed(
                event_id, str(error or ""), max_retries=1,
                session=session, claim_token=claim_token,
            )
        raise ValueError(f"Unsupported outbox status: {status}")

    def count_pending(
        self,
        *,
        event_name: Optional[str] = None,
        event_names: Optional[Iterable[str]] = None,
        event_prefix: Optional[str] = None,
        session=None,
    ) -> int:
        with self._transaction(session) as s:
            stmt = self._filtered_query(event_name, event_names, event_prefix).with_only_columns(
                func.count(OutboxEvent.id)
            ).where(OutboxEvent.status == STATUS_PENDING)
            return int(s.scalar(stmt) or 0)

    def get_event(self, event_id: str, *, session=None) -> Optional[Dict[str, Any]]:
        with self._transaction(session) as s:
            row = s.get(OutboxEvent, event_id)
            return _row_to_dict(row) if row is not None else None

    def get_event_by_idempotency_key(
        self, idempotency_key: str, *, session=None,
    ) -> Optional[Dict[str, Any]]:
        with self._transaction(session) as s:
            row = s.scalar(
                select(OutboxEvent).where(OutboxEvent.idempotency_key == idempotency_key)
            )
            return _row_to_dict(row) if row is not None else None


PostgresOutbox = PostgresOutboxRepository

_DEFAULT_OUTBOX = None
_DEFAULT_OUTBOX_LOCK = threading.Lock()


def get_postgres_outbox() -> PostgresOutboxRepository:
    """Return a shared :class:`PostgresOutboxRepository` instance."""
    global _DEFAULT_OUTBOX
    with _DEFAULT_OUTBOX_LOCK:
        if _DEFAULT_OUTBOX is None:
            _DEFAULT_OUTBOX = PostgresOutboxRepository()
        return _DEFAULT_OUTBOX
