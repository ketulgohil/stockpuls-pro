"""Scheduled IST Telegram digests for StockPulse Pro.

Sends once per trading day (with persisted date receipts so restarts never double-send):
- Pre-market digest (08:45 IST): active alerts count + latest Sentinel digest
- MIS warning (15:05 IST): heads-up if any intraday paper positions are still open
- Post-market wrap (15:45 IST): triggered alerts today + paper P&L + portfolio snapshot
"""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
from pathlib import Path
from typing import Optional

from core import telegram
from core.trader_core import IST, is_trading_day

logger = logging.getLogger("stockpulse_telegram_digest")

RECEIPTS_PATH = Path("data/telegram_digest_receipts.json")
CHECK_INTERVAL_SECONDS = 30.0
SEND_WINDOW_MINUTES = 20

SCHEDULE = (
    ("pre_market", datetime.time(8, 45)),
    ("mis_warning", datetime.time(15, 5)),
    ("post_market", datetime.time(15, 45)),
)


def _read_receipts(path: Path = RECEIPTS_PATH) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_receipts(receipts: dict, path: Path = RECEIPTS_PATH) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(receipts), encoding="utf-8")
    except OSError:
        pass


def _in_window(now: datetime.datetime, target: datetime.time) -> bool:
    scheduled = datetime.datetime.combine(now.date(), target, tzinfo=IST)
    delta_seconds = (now - scheduled).total_seconds()
    return 0 <= delta_seconds < SEND_WINDOW_MINUTES * 60


def build_pre_market_digest(now: datetime.datetime) -> str:
    from api import alerts
    from core.sentinel.dispatcher import dispatcher

    doc = alerts._load_json(alerts.ALERTS_FILE, {"rules": []})
    rules = doc.get("rules", []) if isinstance(doc, dict) else []
    active = [r for r in rules if (not r.get("rung") or r.get("rearm")) and not r.get("paused")]

    lines = [
        f"🌅 Pre-Market Brief · {now.strftime('%d %b %Y')}",
        f"Active alerts: {len(active)}",
    ]

    digests = dispatcher.get_digests() or []
    if digests:
        latest = digests[0]
        title = str(latest.get("title") or "").strip()
        summary = " ".join(str(latest.get("summary") or "").split())
        if title:
            lines.append(f"\nSentinel: {title}")
        if summary:
            lines.append(summary[:260] + ("…" if len(summary) > 260 else ""))
        focus = latest.get("top_stocks_in_focus") or []
        if focus:
            lines.append("Focus: " + ", ".join(str(s) for s in focus[:6]))

    lines.append("\nReply /q SYMBOL, /alerts, or /paper anytime.")
    return "\n".join(lines)


def build_mis_warning(now: datetime.datetime) -> Optional[str]:
    from core.state_store import load_state

    ledger = load_state("paper_auto_trial", fallback_path="data/paper_auto_trial.json", default=dict)
    positions = ledger.get("positions", []) if isinstance(ledger, dict) else []
    open_pos = [
        p for p in positions
        if str(p.get("status") or "").upper() == "OPEN" or not p.get("closed_at")
    ]
    if not open_pos:
        return None

    lines = [
        f"⏰ MIS Square-Off Heads-Up · {now.strftime('%H:%M IST')}",
        f"{len(open_pos)} open paper position(s):",
    ]
    for p in open_pos[:8]:
        sym = str(p.get("symbol") or "").upper()
        qty = float(p.get("quantity") or 0)
        entry = float(p.get("entry_price") or 0)
        lines.append(f"• {sym} × {qty:g} @ ₹{entry:,.2f}")
    if len(open_pos) > 8:
        lines.append(f"…and {len(open_pos) - 8} more.")
    return "\n".join(lines)


def build_post_market_digest(now: datetime.datetime) -> str:
    from api import alerts
    from core.telegram_bot import _format_paper_summary, _format_portfolio_summary

    today = now.date().isoformat()
    doc = alerts._load_json(alerts.ALERTS_FILE, {"rules": []})
    rules = doc.get("rules", []) if isinstance(doc, dict) else []
    triggered_today = [
        r for r in rules
        if r.get("rung_at") and str(r.get("rung_at")).startswith(today)
    ]

    lines = [
        f"📊 Post-Market Wrap · {now.strftime('%d %b %Y')}",
        f"Alerts triggered today: {len(triggered_today)}",
    ]
    for r in triggered_today[:5]:
        lines.append(f"• {r.get('symbol')} ({r.get('type')} {r.get('price') or r.get('at') or ''})")

    try:
        lines.append("\n" + _format_paper_summary())
    except Exception:
        pass

    try:
        lines.append("\n" + _format_portfolio_summary())
    except Exception:
        pass

    return "\n".join(lines)


_BUILDERS = {
    "pre_market": build_pre_market_digest,
    "mis_warning": build_mis_warning,
    "post_market": build_post_market_digest,
}


def run_digest_tick(now: Optional[datetime.datetime] = None, receipts_path: Path = RECEIPTS_PATH) -> list[str]:
    """Check schedule and send any due IST Telegram digests once per trading day."""
    current = (now or datetime.datetime.now(IST)).astimezone(IST)
    if not is_trading_day(current.date()):
        return []

    config = telegram.read_json(telegram.CONFIG_PATH)
    creds = telegram.telegram_credentials(config)
    if not creds:
        return []

    today = current.date().isoformat()
    receipts = _read_receipts(receipts_path)
    sent_now: list[str] = []
    digest_thread = telegram.topic_id(config, "digests")

    for key, target_time in SCHEDULE:
        if receipts.get(key) == today:
            continue
        if not _in_window(current, target_time):
            continue
        try:
            text = _BUILDERS[key](current)
        except Exception as exc:
            logger.warning("Failed to build %s Telegram digest: %s", key, exc)
            continue
        if text:
            try:
                thread_id = telegram.topic_id(config, "paper") if key == "mis_warning" else digest_thread
                telegram.send_telegram(creds, text, message_thread_id=thread_id)
            except telegram.TelegramError as exc:
                logger.warning("Failed to send %s Telegram digest: %s", key, exc)
                continue
        receipts[key] = today
        sent_now.append(key)

    if sent_now:
        _write_receipts(receipts, receipts_path)
    return sent_now


async def telegram_digest_loop() -> None:
    """Background task delivering scheduled IST Telegram digests."""
    logger.info("Starting StockPulse Telegram digest loop")
    while True:
        try:
            from core.db_usage import should_run_optional_background
            if should_run_optional_background():
                await asyncio.to_thread(run_digest_tick)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Telegram digest loop error")
        from core.db_usage import optional_background_interval
        await asyncio.sleep(optional_background_interval(CHECK_INTERVAL_SECONDS))
