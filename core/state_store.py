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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("state_store")

DEFAULT_NAMESPACE = "data_json"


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
    try:
        path = Path(cache_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temp.replace(path)
    except OSError as exc:
        logger.warning("Failed to write JSON state cache %s: %s", cache_path, exc)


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


def load_state(
    db_key: Optional[str],
    *,
    namespace: str = DEFAULT_NAMESPACE,
    fallback_path: Optional[str | Path] = None,
    default: Any = None,
    expect_list: bool = False,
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
                    _write_json_cache(fallback_path, data)
                    return data
        except Exception as exc:
            logger.warning("Failed to load state '%s:%s' from PostgreSQL: %s", namespace, db_key, exc)

    found, data = _read_json_file(fallback_path)
    if found:
        return data
    return default() if callable(default) else default


def save_state(
    db_key: Optional[str],
    payload: Any,
    *,
    namespace: str = DEFAULT_NAMESPACE,
    cache_path: Optional[str | Path] = None,
) -> bool:
    """Persist state to PostgreSQL (if enabled) and mirror to ``cache_path``."""
    _write_json_cache(cache_path, payload)
    if not _db_enabled(db_key):
        return False

    wrapped = _wrap_payload(payload)
    try:
        from sqlalchemy import update
        from sqlalchemy.exc import IntegrityError
        from db.database import sync_session_factory
        from db.models import AppStateRecord

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        where = (AppStateRecord.namespace == namespace, AppStateRecord.key == db_key)
        with sync_session_factory() as session:
            result = session.execute(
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
            try:
                session.commit()
            except IntegrityError:
                # Another writer inserted the row first; update it without reloading JSON.
                session.rollback()
                session.execute(
                    update(AppStateRecord).where(*where).values(payload_json=wrapped, updated_at=now)
                )
                session.commit()
        return True
    except Exception as exc:
        logger.warning("Failed to persist state '%s:%s' to PostgreSQL: %s", namespace, db_key, exc)
        return False


async def async_load_state(
    db_key: Optional[str],
    *,
    namespace: str = DEFAULT_NAMESPACE,
    fallback_path: Optional[str | Path] = None,
    default: Any = None,
    expect_list: bool = False,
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
                    _write_json_cache(fallback_path, data)
                    return data
        except Exception as exc:
            logger.warning("Failed to async-load state '%s:%s' from PostgreSQL: %s", namespace, db_key, exc)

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
) -> bool:
    """Async version of :func:`save_state` using ``async_session_factory``."""
    _write_json_cache(cache_path, payload)
    if not _db_enabled(db_key):
        return False

    wrapped = _wrap_payload(payload)
    try:
        from sqlalchemy import update
        from sqlalchemy.exc import IntegrityError
        from db.database import async_session_factory
        from db.models import AppStateRecord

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
            try:
                await session.commit()
            except IntegrityError:
                # Another writer inserted the row first; update it without reloading JSON.
                await session.rollback()
                await session.execute(
                    update(AppStateRecord).where(*where).values(payload_json=wrapped, updated_at=now)
                )
                await session.commit()
        return True
    except Exception as exc:
        logger.warning("Failed to async-persist state '%s:%s' to PostgreSQL: %s", namespace, db_key, exc)
        return False
