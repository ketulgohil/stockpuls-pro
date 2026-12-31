"""Deliver recorded Paper Auto Trade fills and exits independently of scans."""

import asyncio
from datetime import datetime, timezone
import logging
from pathlib import Path
import time

from core import telegram
from core.trader_core.calendar import IST

logger = logging.getLogger(__name__)

_STATE_STEMS = {"paper_auto_trial", "paper_telegram_receipts", "paper_telegram_outbox"}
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


def deliver_paper_telegram(ledger_path, receipts_path):
    """Deliver at most ten pending events and return the next worker delay."""
    config = telegram.read_json(telegram.CONFIG_PATH)
    since = _event_time(config.get("paper_trades_since"))
    credentials = telegram.telegram_credentials(config)
    if since is None or not credentials:
        return 5

    receipts = _load_document(receipts_path, dict)
    if not isinstance(receipts, dict):
        receipts = {}
    sent = _sent_ids(receipts, since)
    outbox_path = _outbox_path(ledger_path)
    outbox = _load_document(outbox_path, dict)
    if _outbox_is_valid(outbox, ledger_path, since):
        positions = outbox["positions"]
        pending = [event for event in _events(positions, since) if event[1] not in sent]
    else:
        ledger = _load_document(ledger_path, dict)
        if not isinstance(ledger, dict):
            ledger = {}
        positions = ledger.get("positions", [])
        pending = [event for event in _events(positions, since) if event[1] not in sent]
        # Bootstrap the compact outbox once, then idle polls avoid the full ledger.
        _write_outbox(outbox_path, _outbox_payload(ledger_path, since, pending))
    for traded_at, event_id, kind, position in pending[:10]:
        latest = telegram.read_json(telegram.CONFIG_PATH)
        if latest.get("paper_trades_since") != config.get("paper_trades_since") or telegram.telegram_credentials(latest) != credentials:
            break
        try:
            thread_id = telegram.topic_id(latest, "paper")
            if thread_id:
                telegram.send_telegram(credentials, _message(traded_at, kind, position), message_thread_id=thread_id)
            else:
                telegram.send_telegram(credentials, _message(traded_at, kind, position))
        except telegram.TelegramError as error:
            logger.warning("Paper Telegram delivery pending: %s", error)
            return max(30, error.retry_after)
        sent.add(event_id)
        updated_receipts = {"since": since.isoformat(), "sent": sorted(sent)}
        _save_document(receipts_path, updated_receipts)
        # Pace bursts to a single chat and persist receipts after each confirmation.
        time.sleep(1)
    return 5


async def paper_telegram_loop(ledger_path):
    receipts_path = _receipts_path(ledger_path)
    while True:
        try:
            delay = await asyncio.to_thread(deliver_paper_telegram, ledger_path, receipts_path)
        except Exception:
            # A storage or notification failure must never affect execution.
            logger.exception("Paper Telegram worker failed")
            delay = 30
        await asyncio.sleep(delay)
