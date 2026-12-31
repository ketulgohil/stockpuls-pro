"""Deliver recorded Paper Auto Trade fills and exits independently of scans."""

import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import logging
import os
from pathlib import Path
import threading
import time

from core import telegram
from core.cache import wakeup_channel
from core.trader_core.calendar import IST

logger = logging.getLogger(__name__)

_STATE_STEMS = {"paper_auto_trial", "paper_telegram_receipts", "paper_telegram_outbox"}
PAPER_TELEGRAM_EVENT_NAME = "paper.telegram.trade"
PAPER_TELEGRAM_WAKEUP_TOPIC = "paper-telegram"
_PAPER_CLAIM_LEASE_SECONDS = 60.0
_PAPER_TELEGRAM_MIGRATION_NAMESPACE = "paper_telegram_migrations"


def _idle_delay():
    try:
        return max(1, int(os.getenv("PAPER_TELEGRAM_IDLE_POLL_SECONDS", "60")))
    except (TypeError, ValueError):
        return 60


def paper_telegram_wakeup_channel() -> str:
    """Environment-scoped Redis wake-up channel for paper Telegram outbox events."""
    return wakeup_channel(PAPER_TELEGRAM_WAKEUP_TOPIC)


def _ledger_scope(ledger_path) -> str:
    return Path(ledger_path).stem


_POSITION_FIELDS = (
    "id", "symbol", "quantity", "entry_price", "exit_price", "strategy",
    "signal_source", "stop_loss", "target", "exit_reason", "realized_pnl",
    "created_at", "closed_at",
)


def _event_time(value):
    try:
        result = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return result if result.tzinfo else result.replace(tzinfo=IST)


def _events(positions, since):
    events = []
    for position in positions:
        for kind, field in (("fill", "created_at"), ("exit", "closed_at")):
            traded_at = _event_time(position.get(field))
            if traded_at is not None and traded_at >= since:
                event_id = f"{position['id']}:{kind}:{traded_at.astimezone(timezone.utc).isoformat()}"
                events.append((traded_at, event_id, kind, position))
    return sorted(events, key=lambda event: event[:2])


def _message(traded_at, kind, position):
    price = position.get("entry_price" if kind == "fill" else "exit_price")
    summary = "Paper buy filled" if kind == "fill" else "Paper position closed"
    strategy = position.get("strategy") or position.get("signal_source")
    lines = [
        f"StockPulse Paper Auto Trade · {summary}",
        f"{position['symbol']} · {position['quantity']:g} shares",
    ]
    if price is not None:
        lines.append(f"{'Entry' if kind == 'fill' else 'Exit'} ₹{price:,.2f}")
    if strategy:
        lines.append(f"Strategy: {strategy.replace('_', ' ')}")
    if kind == "fill" and position.get("stop_loss") is not None and position.get("target") is not None:
        lines.append(f"Stop ₹{position['stop_loss']:,.2f} · Target ₹{position['target']:,.2f}")
    if kind == "exit":
        if position.get("exit_reason"):
            lines.append(f"Reason: {position['exit_reason'].replace('_', ' ').lower()}")
        if position.get("realized_pnl") is not None:
            lines.append(f"Gross P&L: ₹{position['realized_pnl']:+,.2f}")
    lines.append(traded_at.astimezone(IST).strftime("%d %b %Y, %H:%M:%S IST"))
    return "\n".join(lines)


def _state_key(path):
    p = Path(path)
    if p.parent.name == "data" and p.stem in _STATE_STEMS:
        return p.stem
    return None


def _load_document(path, default):
    key = _state_key(path)
    if key:
        from core.state_store import load_state
        data = load_state(key, fallback_path=path, default=default)
    else:
        data = telegram.read_json(path)
    if callable(default) and data is None:
        return default()
    return data


def _save_document(path, data):
    key = _state_key(path)
    if key:
        from core.state_store import save_state
        save_state(key, data, cache_path=path)
    else:
        telegram.write_json(path, data)


def _receipts_path(ledger_path):
    return Path(ledger_path).with_name("paper_telegram_receipts.json")


def _outbox_path(ledger_path):
    path = Path(ledger_path)
    if path.stem == "paper_auto_trial":
        return path.with_name("paper_telegram_outbox.json")
    return path.with_name(f"{path.stem}_telegram_outbox.json")


def _file_stamp(path):
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    return [stat.st_mtime_ns, stat.st_size]


def _project_position(position):
    return {field: position[field] for field in _POSITION_FIELDS if field in position}


def _sent_ids(receipts, since):
    if isinstance(receipts, dict) and receipts.get("since") == since.isoformat():
        return set(receipts.get("sent", []))
    return set()


def _outbox_payload(ledger_path, since, events):
    positions = []
    seen = set()
    for _traded_at, _event_id, _kind, position in events:
        position_id = position.get("id")
        if position_id in seen:
            continue
        seen.add(position_id)
        positions.append(_project_position(position))
    return {
        "since": since.isoformat(),
        "ledger_stamp": _file_stamp(ledger_path),
        "positions": positions,
    }


def _write_outbox(outbox_path, payload):
    current = _load_document(outbox_path, dict)
    if current == payload:
        return
    _save_document(outbox_path, payload)


def publish_paper_telegram_outbox(ledger_path, positions):
    """Publish only undelivered trade events for the polling worker."""
    config = telegram.read_json(telegram.CONFIG_PATH)
    since = _event_time(config.get("paper_trades_since"))
    if since is None or not isinstance(positions, list):
        return
    receipts = _load_document(_receipts_path(ledger_path), dict)
    sent = _sent_ids(receipts, since)
    events = [event for event in _events(positions, since) if event[1] not in sent]
    _write_outbox(_outbox_path(ledger_path), _outbox_payload(ledger_path, since, events))


def _outbox_is_valid(outbox, ledger_path, since):
    return (
        isinstance(outbox, dict)
        and outbox.get("since") == since.isoformat()
        and isinstance(outbox.get("positions"), list)
        and outbox.get("ledger_stamp") == _file_stamp(ledger_path)
    )


def build_paper_telegram_outbox_events(ledger_path, positions):
    """Build deduplicated PostgreSQL outbox entries for undelivered opt-in events.

    Pure staging helper: writes nothing to Redis or PostgreSQL so callers can pass
    the result to ``state_store.save_state(outbox_events=...)`` inside the same
    transaction as authoritative trial state.
    """
    config = telegram.read_json(telegram.CONFIG_PATH)
    since = _event_time(config.get("paper_trades_since"))
    if since is None or not isinstance(positions, list):
        return []
    try:
        receipts = _load_document(_receipts_path(ledger_path), dict)
    except Exception:
        receipts = {}
    sent = _sent_ids(receipts, since)
    scope = _ledger_scope(ledger_path)
    entries = []
    for traded_at, event_id, kind, position in _events(positions, since):
        if event_id in sent:
            continue
        key = event_id if len(event_id) <= 128 else f"paper:{sha256(event_id.encode()).hexdigest()}"
        entries.append({
            "event_name": PAPER_TELEGRAM_EVENT_NAME,
            "idempotency_key": key,
            "payload": {
                "event_id": event_id,
                "ledger": scope,
                "kind": kind,
                "traded_at": traded_at.isoformat(),
                "position": _project_position(position),
            },
        })
    return entries


def _release_rows(repo, rows):
    mark_pending = getattr(repo, "mark_pending", None) or getattr(repo, "release", None)
    for row in rows:
        try:
            token = row.get("claim_token")
            if mark_pending is not None:
                mark_pending(row["id"], claim_token=token)
            else:
                repo.mark_failed(row["id"], "released", max_retries=None, claim_token=token)
        except Exception:
            pass


def _release_one(repo, row, error=None):
    row_id = row["id"] if isinstance(row, dict) else row
    token = row.get("claim_token") if isinstance(row, dict) else None
    try:
        if error is None:
            _release_rows(repo, [{"id": row_id, "claim_token": token}])
        else:
            repo.mark_failed(row_id, str(error), max_retries=None, claim_token=token)
    except Exception:
        try:
            repo.mark_failed(row_id, "delivery retry", max_retries=10**9, claim_token=token)
        except Exception:
            pass


def _drain_durable_outbox(ledger_path, receipts_path, config, since, credentials, outbox, limit):
    """Claim and drain durable PostgreSQL pending events.

    Returns ``(delivered_count, retry_delay_or_None)``. Never dead-letters
    Telegram rate limits; deduplicates against legacy receipts and idempotency.
    """
    from core.postgres_outbox import get_postgres_outbox

    repo = outbox or get_postgres_outbox()
    try:
        rows = repo.claim(limit=limit, event_name=PAPER_TELEGRAM_EVENT_NAME, lease_seconds=_PAPER_CLAIM_LEASE_SECONDS)
    except Exception as exc:
        logger.warning("Durable paper outbox claim unavailable; using legacy delivery (%s)", type(exc).__name__)
        return 0, None

    if not rows:
        return 0, None

    try:
        receipts = _load_document(receipts_path, dict)
    except Exception:
        receipts = {}
    if not isinstance(receipts, dict):
        receipts = {}
    sent = set(_sent_ids(receipts, since))
    delivered_count = 0
    scope = _ledger_scope(ledger_path)

    for index, row in enumerate(rows):
        latest = telegram.read_json(telegram.CONFIG_PATH)
        if latest.get("paper_trades_since") != config.get("paper_trades_since") or telegram.telegram_credentials(latest) != credentials:
            _release_rows(repo, rows[index:])
            break

        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        row_scope = payload.get("ledger")
        if row_scope is not None and row_scope != scope:
            _release_one(repo, row)
            continue

        event_id = payload.get("event_id") or row.get("idempotency_key") or row.get("id")
        traded_at = _event_time(payload.get("traded_at"))
        try:
            if traded_at is not None and traded_at < since:
                # Outside current opt-in window: close without notifying.
                repo.mark_dispatched(row["id"], claim_token=row.get("claim_token"))
                continue
            if event_id in sent:
                # Already confirmed by an earlier delivery/receipt; reconcile status.
                repo.mark_dispatched(row["id"], claim_token=row.get("claim_token"))
                continue

            text = payload.get("text") if isinstance(payload.get("text"), str) and payload.get("text") else None
            if text is None:
                position = payload.get("position") if isinstance(payload.get("position"), dict) else payload
                text = _message(traded_at or datetime.now(timezone.utc), payload.get("kind") or "fill", position)

            if delivered_count > 0:
                # Pace consecutive messages to one chat by at least one second.
                time.sleep(1)
            telegram.send_paper_message(credentials, latest, text)
        except telegram.TelegramError as error:
            logger.warning("Paper Telegram delivery pending: %s", error)
            _release_rows(repo, rows[index + 1:])
            _release_one(repo, row, error=str(error))
            return delivered_count, telegram.retry_after_delay(error)
        except Exception as error:
            # Keep malformed or transiently failing rows pending without blocking peers.
            logger.warning("Paper durable event deferred: %s", type(error).__name__)
            _release_one(repo, row, error=type(error).__name__)
            continue

        sent.add(event_id)
        delivered_count += 1
        try:
            _save_document(receipts_path, {"since": since.isoformat(), "sent": sorted(sent)})
        except Exception as exc:
            _release_one(repo, row, error=type(exc).__name__)
            _release_rows(repo, rows[index + 1:])
            return delivered_count, 30
        try:
            repo.mark_dispatched(row["id"], claim_token=row.get("claim_token"))
        except Exception as exc:
            # Receipt already prevents a resend; lease expiry also recovers the row.
            logger.warning("Could not mark durable paper event dispatched (%s)", type(exc).__name__)

    return delivered_count, None


def _migrate_legacy_outbox(ledger_path, since):
    """Import legacy events and a durable marker in one PostgreSQL transaction."""
    from core import state_store

    since_key = sha256(since.isoformat().encode()).hexdigest()[:16]
    ledger_fingerprint = sha256(str(Path(ledger_path).resolve()).encode()).hexdigest()[:16]
    marker_key = f"paper_telegram_legacy:{_ledger_scope(ledger_path)}:{ledger_fingerprint}:{since_key}"
    marker = state_store.load_state(
        marker_key, namespace=_PAPER_TELEGRAM_MIGRATION_NAMESPACE,
        default=None, authoritative=True,
    )
    if isinstance(marker, dict) and marker.get("migrated"):
        return True

    legacy = _load_document(_outbox_path(ledger_path), dict)
    if _outbox_is_valid(legacy, ledger_path, since):
        positions = legacy["positions"]
    else:
        ledger = _load_document(ledger_path, dict)
        positions = ledger.get("positions", []) if isinstance(ledger, dict) else []
    entries = build_paper_telegram_outbox_events(ledger_path, positions)
    saved = state_store.save_state(
        marker_key, {"migrated": True, "since": since.isoformat()},
        namespace=_PAPER_TELEGRAM_MIGRATION_NAMESPACE,
        authoritative=True, outbox_events=entries,
    )
    if not saved:
        raise RuntimeError("Legacy paper Telegram migration was not persisted")
    return True


def deliver_paper_telegram(ledger_path, receipts_path, *, outbox=None, batch_limit=10):
    """Drain durable events and safely migrate legacy events once when PostgreSQL is available."""
    config = telegram.read_json(telegram.CONFIG_PATH)
    since = _event_time(config.get("paper_trades_since"))
    credentials = telegram.telegram_credentials(config)
    if since is None or not credentials:
        return _idle_delay()

    try:
        migrated = _migrate_legacy_outbox(ledger_path, since)
    except Exception as exc:
        logger.warning("Legacy paper Telegram migration unavailable; using legacy delivery (%s)", type(exc).__name__)
        migrated = False

    if migrated:
        try:
            _durable_sent, durable_delay = _drain_durable_outbox(
                ledger_path, receipts_path, config, since, credentials, outbox, batch_limit,
            )
        except Exception as exc:
            logger.warning("Durable paper Telegram drain failed; using legacy path (%s)", type(exc).__name__)
            durable_delay = None
        if durable_delay is not None:
            return durable_delay
        return _idle_delay()

    try:
        durable_sent, durable_delay = _drain_durable_outbox(
            ledger_path, receipts_path, config, since, credentials, outbox, batch_limit,
        )
    except Exception as exc:
        logger.warning("Durable paper Telegram drain failed; using legacy path (%s)", type(exc).__name__)
        durable_sent, durable_delay = 0, None
    if durable_delay is not None:
        return durable_delay

    receipts = _load_document(receipts_path, dict)
    if not isinstance(receipts, dict):
        receipts = {}
    sent = _sent_ids(receipts, since)
    outbox_path = _outbox_path(ledger_path)
    outbox_doc = _load_document(outbox_path, dict)
    if _outbox_is_valid(outbox_doc, ledger_path, since):
        positions = outbox_doc["positions"]
        pending = [event for event in _events(positions, since) if event[1] not in sent]
    else:
        ledger = _load_document(ledger_path, dict)
        if not isinstance(ledger, dict):
            ledger = {}
        positions = ledger.get("positions", [])
        pending = [event for event in _events(positions, since) if event[1] not in sent]
        # Bootstrap the compact outbox once, then idle polls avoid the full ledger.
        _write_outbox(outbox_path, _outbox_payload(ledger_path, since, pending))

    delivered_in_batch = durable_sent
    for traded_at, event_id, kind, position in pending[:batch_limit]:
        latest = telegram.read_json(telegram.CONFIG_PATH)
        if latest.get("paper_trades_since") != config.get("paper_trades_since") or telegram.telegram_credentials(latest) != credentials:
            break
        if delivered_in_batch > 0:
            # Pace bursts to a single chat and persist receipts after each confirmation.
            time.sleep(1)
        try:
            telegram.send_paper_message(credentials, latest, _message(traded_at, kind, position))
        except telegram.TelegramError as error:
            logger.warning("Paper Telegram delivery pending: %s", error)
            return telegram.retry_after_delay(error)
        sent.add(event_id)
        delivered_in_batch += 1
        updated_receipts = {"since": since.isoformat(), "sent": sorted(sent)}
        _save_document(receipts_path, updated_receipts)
    return _idle_delay()


async def paper_telegram_loop(ledger_path, *, wakeup=None, outbox=None, channel=None):
    """Deliver durable paper Telegram events on wake-up or bounded fallback timeout."""
    from core.cache import get_default_wakeup

    receipts_path = _receipts_path(ledger_path)
    wakeup = wakeup or get_default_wakeup()
    channel = channel or paper_telegram_wakeup_channel()
    stop_event = threading.Event()
    try:
        while not stop_event.is_set():
            try:
                delay = await asyncio.to_thread(deliver_paper_telegram, ledger_path, receipts_path, outbox=outbox)
            except asyncio.CancelledError:
                raise
            except Exception:
                # A storage or notification failure must never affect execution.
                logger.exception("Paper Telegram worker failed")
                delay = 30
            if stop_event.is_set():
                break
            try:
                if hasattr(wakeup, "wait_async"):
                    await wakeup.wait_async(channel, delay)
                else:
                    await asyncio.to_thread(wakeup.wait, channel, delay, stop_event=stop_event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Paper Telegram wake-up wait failed; using timer fallback (%s)", type(exc).__name__)
                await asyncio.sleep(min(max(delay, 1), 30))
    finally:
        stop_event.set()
