"""Deliver recorded Paper Auto Trade fills and exits independently of scans."""

import asyncio
from datetime import datetime, timezone
import logging
from pathlib import Path
import time

from core import telegram
from core.trader_core.calendar import IST

logger = logging.getLogger(__name__)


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
    if p.parent.name == "data" and p.stem in {"paper_auto_trial", "paper_telegram_receipts"}:
        return p.stem
    return None


def deliver_paper_telegram(ledger_path, receipts_path):
    """Deliver at most ten pending events and return the next worker delay."""
    from core.state_store import load_state, save_state

    config = telegram.read_json(telegram.CONFIG_PATH)
    since = _event_time(config.get("paper_trades_since"))
    credentials = telegram.telegram_credentials(config)
    if since is None or not credentials:
        return 5

    receipts_key = _state_key(receipts_path)
    ledger_key = _state_key(ledger_path)
    receipts = load_state(receipts_key, fallback_path=receipts_path, default=dict) if receipts_key else telegram.read_json(receipts_path)
    if not isinstance(receipts, dict):
        receipts = {}
    sent = set(receipts.get("sent", [])) if receipts.get("since") == since.isoformat() else set()
    ledger = load_state(ledger_key, fallback_path=ledger_path, default=dict) if ledger_key else telegram.read_json(ledger_path)
    if not isinstance(ledger, dict):
        ledger = {}
    pending = [event for event in _events(ledger.get("positions", []), since) if event[1] not in sent]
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
        if receipts_key:
            save_state(receipts_key, updated_receipts, cache_path=receipts_path)
        else:
            telegram.write_json(receipts_path, updated_receipts)
        # Pace bursts to a single chat and persist receipts after each confirmation.
        time.sleep(1)
    return 5


async def paper_telegram_loop(ledger_path):
    receipts_path = Path(ledger_path).with_name("paper_telegram_receipts.json")
    while True:
        try:
            delay = await asyncio.to_thread(deliver_paper_telegram, ledger_path, receipts_path)
        except Exception:
            # A storage or notification failure must never affect execution.
            logger.exception("Paper Telegram worker failed")
            delay = 30
        await asyncio.sleep(delay)
