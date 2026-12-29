"""Unified two-way Telegram Bot router for StockPulse Pro.

Polls getUpdates once on a single loop (avoiding offset conflicts) and handles:
- Slash commands (/help, /q, /quote, /alerts, /alert, /paper, /portfolio)
- Inline button callbacks for alert management (pause / resume / delete)
- Forwarded videos, documents, and Instagram reel links (delegated to Strategy Lab inbox)

Strictly restricted to the configured allowed_chat ID.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import re
from pathlib import Path
from typing import Optional

from core import telegram
from core.trader_core.calendar import IST

logger = logging.getLogger("stockpulse_telegram_bot")

POLL_SECONDS = 5.0
OFFSET_PATH = Path("data/telegram_bot_offset.json")
ALERT_CMD_RE = re.compile(
    r"^/alert(?:@\w+)?\s+([A-Za-z0-9.&_-]+)\s*(>=|<=|>|<|above|below|target|stop)\s*₹?\s*([0-9]+(?:\.[0-9]+)?)$",
    re.IGNORECASE,
)
SYMBOL_RE = re.compile(r"^[A-Za-z0-9.&_-]{1,24}$")
MAX_ALERTS_SHOWN = 8


def _read_offset(path: Path = OFFSET_PATH) -> int:
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get("offset") or 0)
    except (OSError, ValueError):
        return 0


def _write_offset(offset: int, path: Path = OFFSET_PATH) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"offset": int(offset)}), encoding="utf-8")
    except OSError:
        pass


BOT_COMMANDS = [
    {"command": "q", "description": "Live quote & day stats (/q RELIANCE)"},
    {"command": "chart", "description": "Candlestick PNG chart with alert lines"},
    {"command": "alerts", "description": "List active alerts with pause/delete"},
    {"command": "alert", "description": "Create whole-rupee alert (/alert TCS > 4000)"},
    {"command": "paper", "description": "Open paper positions & today's P&L"},
    {"command": "portfolio", "description": "Holdings summary & day P&L"},
    {"command": "lab", "description": "Review Strategy Lab drafts"},
    {"command": "topics", "description": "View Forum Topic routing"},
    {"command": "settopic", "description": "Route alerts/paper/sentinel/digests"},
    {"command": "help", "description": "List all bot commands & features"},
]


def _help_text() -> str:
    return "\n".join([
        "<b>StockPulse Pro — Telegram Features</b>",
        "",
        "<b>Market &amp; Portfolio</b>",
        "• <code>/q SYMBOL</code> — Live LTP, %, day H/L, VWAP &amp; volume",
        "• <code>/chart SYMBOL</code> — 3M daily PNG chart with alert lines",
        "• <code>/paper</code> — Open paper trades &amp; today's P&amp;L",
        "• <code>/portfolio</code> — Holdings value, P&amp;L &amp; top mover",
        "",
        "<b>Alerts &amp; Strategy Lab</b>",
        "• <code>/alerts</code> — Active alerts with Pause / Delete buttons",
        "• <code>/alert SYMBOL &gt; PRICE</code> — Create whole-rupee alert",
        "• <code>/lab</code> — Approve or discard Strategy Lab drafts",
        "",
        "<b>Forum Topics</b>",
        "• <code>/topics</code> — View topic routing",
        "• <code>/settopic CHANNEL [ID]</code> — Route <code>alerts</code>, <code>paper</code>, <code>sentinel</code>, <code>strategy_lab</code>, <code>digests</code>",
        "",
        "<b>Automatic Features (no command needed)</b>",
        "• Ask any plain-text question → Gemini AI market Q&amp;A",
        "• Forward a reel link or video → Strategy Lab inbox",
        "• Scheduled IST briefs → 08:45 pre-market, 15:05 MIS heads-up, 15:45 EOD wrap",
        "• Auto-pushes → Price alerts, paper fills/exits, Sentinel alerts &amp; digests",
        "",
        "<code>/help</code> — Show this menu",
    ])


def _send_chart_snapshot(creds: tuple[str, str], symbol: str, thread_id: Optional[int] = None) -> str:
    from api import alerts
    from core import upstox_data
    from core.telegram_chart import render_candlestick_png

    sym = symbol.upper().strip()
    if not SYMBOL_RE.match(sym):
        return "Invalid symbol. Example: /chart RELIANCE"

    df = upstox_data.get_stock_data(sym, period="3mo", interval="1d")
    if df is None or getattr(df, "empty", True):
        return f"No chart data found for {sym}."

    candles = []
    for _, row in df.tail(60).iterrows():
        o = row.get("Open", row.get("open"))
        h = row.get("High", row.get("high"))
        l = row.get("Low", row.get("low"))
        c = row.get("Close", row.get("close"))
        v = row.get("Volume", row.get("volume", 0))
        if None not in (o, h, l, c):
            candles.append({"open": float(o), "high": float(h), "low": float(l), "close": float(c), "volume": float(v or 0)})

    if not candles:
        return f"No valid candles found for {sym}."

    base = sym.removesuffix(".NS").removesuffix(".BO")
    doc = alerts._load_json(alerts.ALERTS_FILE, {"rules": []})
    rules = doc.get("rules", []) if isinstance(doc, dict) else []
    levels = [
        float(r["price"])
        for r in rules
        if (not r.get("rung") or r.get("rearm"))
        and not r.get("paused")
        and r.get("type") in alerts.PRICE_RULE_TYPES
        and r.get("price") is not None
        and str(r.get("symbol") or "").upper().removesuffix(".NS").removesuffix(".BO") == base
    ]

    png = render_candlestick_png(candles, alert_levels=levels)
    last = candles[-1]["close"]
    caption = f"📊 {base} · 3M Daily · Close ₹{last:,.2f}"
    if levels:
        caption += " · Alerts: " + ", ".join(f"₹{lvl:,.0f}" for lvl in levels[:4])
    telegram.send_photo(
        creds,
        png,
        caption=caption,
        filename=f"{base}_chart.png",
        message_thread_id=thread_id,
    )
    return ""


def _render_lab_view(store=None) -> tuple[str, Optional[dict]]:
    from core.strategy_lab import Store
    from core.strategy_lab.strategies import list_strategies

    s = store or Store()
    strategies = list_strategies(s) or []
    pending = [
        st for st in strategies
        if str(st.get("status") or "").lower() in ("draft", "pending", "extracted", "review", "unapproved")
    ]
    if not pending:
        return "Strategy Lab: no strategies waiting for approval.", None

    lines = [f"Strategy Lab Drafts ({len(pending)}):"]
    keyboard = []
    for st in pending[:5]:
        sid = str(st.get("id") or "")
        ver_id = str(st.get("latest_version_id") or st.get("version_id") or sid)
        name = str(st.get("name") or sid)[:40]
        status = str(st.get("status") or "draft")
        lines.append(f"• {name} ({status})")
        keyboard.append([
            {"text": f"✅ Approve", "callback_data": f"lab:approve:{ver_id}"},
            {"text": f"🗑 Discard", "callback_data": f"lab:discard:{sid}"},
        ])
    return "\n".join(lines), {"inline_keyboard": keyboard}


def _discard_strategy(store, strategy_id: str) -> None:
    with store._transaction() as db:
        cur = db.execute("UPDATE trading_strategies SET status='archived' WHERE id=?", (strategy_id,))
        if cur.rowcount == 0:
            raise ValueError("Strategy not found.")


def _ask_ai(question: str) -> str:
    from api.gemini import _load_gemini_api_key
    from core.gemini import ai_chat, configure_gemini, get_market_context

    api_key = _load_gemini_api_key()
    if not api_key:
        return "Gemini AI is not configured yet. Set GEMINI_API_KEY in .env or AI Settings."
    try:
        configure_gemini(api_key)
        ctx = ""
        try:
            ctx = get_market_context()
        except Exception:
            pass
        result = ai_chat(question, context=ctx)
        if isinstance(result, dict):
            reply = result.get("response") or result.get("answer") or result.get("error")
            if reply:
                text = str(reply).strip()
                return text[:3500] + ("…" if len(text) > 3500 else "")
        return str(result)[:3500]
    except Exception as exc:
        logger.warning("Telegram AI Q&A failed: %s", exc)
        return "AI request failed right now. Please try again shortly."


def _format_topics_status() -> str:
    config = telegram.read_json(telegram.CONFIG_PATH)
    topics = config.get("topics") if isinstance(config.get("topics"), dict) else {}
    channels = ("alerts", "paper", "sentinel", "strategy_lab", "digests")
    lines = ["Telegram Forum Topic Routing:"]
    for ch in channels:
        tid = topics.get(ch)
        lines.append(f"• {ch}: {tid if tid else 'default chat'}")
    lines.append("\nSet inside a topic with: /settopic alerts")
    lines.append("Or explicitly: /settopic alerts 123 (or 'clear')")
    return "\n".join(lines)


def _handle_settopic(arg: str, msg: dict) -> str:
    parts = arg.split()
    if not parts:
        return "Usage: /settopic <alerts|paper|sentinel|strategy_lab|digests> [thread_id|clear]"
    channel = parts[0].lower()
    if len(parts) >= 2:
        if parts[1].lower() in ("clear", "none", "off", "0"):
            tid = None
        else:
            try:
                tid = int(parts[1])
            except ValueError:
                return "Topic ID must be a number or 'clear'."
    else:
        tid = msg.get("message_thread_id")
        if not tid:
            return "Send this command inside a Forum Topic, or pass a thread_id explicitly."
    try:
        telegram.set_topic_id(channel, tid)
    except ValueError as exc:
        return str(exc)
    return f"✅ Routed '{channel}' to {'topic ' + str(tid) if tid else 'the default chat'}."


def _format_quote(symbol: str) -> str:
    from core import upstox_data

    sym = symbol.upper().strip()
    if not SYMBOL_RE.match(sym):
        return "Invalid symbol. Example: /q RELIANCE"
    quote = upstox_data.get_quote(sym)
    if not quote or quote.get("price") is None:
        return f"No quote found for {sym}."
    price = float(quote["price"])
    chg = float(quote.get("change") or 0.0)
    pct = float(quote.get("changePercent") or 0.0)
    arrow = "🟢" if chg >= 0 else "🔴"
    lines = [
        f"{arrow} {sym}",
        f"LTP: ₹{price:,.2f} ({chg:+,.2f} / {pct:+.2f}%)",
    ]
    if quote.get("dayHigh") is not None and quote.get("dayLow") is not None:
        lines.append(f"Day H/L: ₹{float(quote['dayHigh']):,.2f} / ₹{float(quote['dayLow']):,.2f}")
    if quote.get("vwap") is not None:
        lines.append(f"VWAP: ₹{float(quote['vwap']):,.2f}")
    if quote.get("volume") is not None:
        lines.append(f"Vol: {int(quote['volume']):,}")
    return "\n".join(lines)


def _render_alerts_view() -> tuple[str, Optional[dict]]:
    from api import alerts

    doc = alerts._load_json(alerts.ALERTS_FILE, {"rules": []})
    rules = doc.get("rules", []) if isinstance(doc, dict) else []
    pending = [r for r in rules if not r.get("rung") or r.get("rearm")]
    if not pending:
        return "No active alerts right now.\nCreate one with: /alert RELIANCE > 1300", None

    lines = [f"Active Alerts ({len(pending)}):"]
    keyboard = []
    for r in pending[:MAX_ALERTS_SHOWN]:
        rid = str(r.get("id") or "")
        sym = str(r.get("symbol") or "").upper()
        rtype = str(r.get("type") or "")
        status = "⏸ " if r.get("paused") else "🔔 "
        if r.get("price") is not None:
            level = f"₹{float(r['price']):,.0f}" if rtype in alerts.PRICE_RULE_TYPES else f"{float(r['price']):g}"
        elif r.get("pct") is not None:
            level = f"{float(r['pct']):g}%"
        elif r.get("at"):
            level = f"{r['at']} IST"
        else:
            level = ""
        lines.append(f"{status}{sym} · {rtype} {level}".strip())

        toggle_label = "Resume" if r.get("paused") else "Pause"
        toggle_action = "resume" if r.get("paused") else "pause"
        keyboard.append([
            {"text": f"{toggle_label} {sym}", "callback_data": f"alert:{toggle_action}:{rid}"},
            {"text": "🗑 Delete", "callback_data": f"alert:del:{rid}"},
        ])

    if len(pending) > MAX_ALERTS_SHOWN:
        lines.append(f"…and {len(pending) - MAX_ALERTS_SHOWN} more in the web app.")
    return "\n".join(lines), {"inline_keyboard": keyboard}


def _create_alert_from_command(text: str) -> str:
    from api import alerts

    match = ALERT_CMD_RE.match(text.strip())
    if not match:
        return "Usage: /alert SYMBOL > PRICE or /alert SYMBOL < PRICE\nExample: /alert KRISHANA > 260"
    sym, raw_op, raw_price = match.group(1).upper(), match.group(2).lower(), match.group(3)
    op_map = {
        ">": "above",
        ">=": "above",
        "above": "above",
        "target": "target",
        "<": "below",
        "<=": "below",
        "below": "below",
        "stop": "stop",
    }
    atype = op_map[raw_op]
    price = alerts.normalize_alert_price(float(raw_price))
    if not price or price <= 0:
        return "Alert price must be a positive number."
    rule = alerts.AlertRule(
        symbol=sym,
        type=atype,
        price=price,
        session_only=True,
        telegram_delivery=True,
    )
    result = alerts.add_alert_rule(rule, True)
    saved_price = result["rule"]["price"]
    return f"✅ Alert set: {sym} {atype} ₹{saved_price:,.0f} (Telegram enabled)."


def _format_paper_summary() -> str:
    from core import upstox_data
    from core.state_store import load_state

    ledger = load_state("paper_auto_trial", fallback_path="data/paper_auto_trial.json", default=dict)
    positions = ledger.get("positions", []) if isinstance(ledger, dict) else []
    open_pos = [p for p in positions if str(p.get("status") or "").upper() == "OPEN" or not p.get("closed_at")]
    today = datetime.datetime.now(IST).date().isoformat()
    closed_today = [
        p for p in positions
        if p.get("closed_at") and str(p.get("closed_at")).startswith(today)
    ]
    realized_today = sum(float(p.get("realized_pnl") or 0.0) for p in closed_today)

    lines = ["Paper Auto Trade"]
    if not open_pos:
        lines.append("Open positions: None")
    else:
        syms = sorted({str(p.get("symbol") or "").upper() for p in open_pos if p.get("symbol")})
        quotes = {}
        try:
            quotes = upstox_data.get_quotes(syms) or {}
        except Exception:
            pass
        unrealized = 0.0
        lines.append(f"Open positions ({len(open_pos)}):")
        for p in open_pos[:10]:
            sym = str(p.get("symbol") or "").upper()
            qty = float(p.get("quantity") or 0)
            entry = float(p.get("entry_price") or 0)
            ltp = float((quotes.get(sym) or {}).get("price") or entry)
            pnl = (ltp - entry) * qty
            unrealized += pnl
            lines.append(f"• {sym} × {qty:g} @ ₹{entry:,.2f} → ₹{ltp:,.2f} ({pnl:+,.2f})")
        if len(open_pos) > 10:
            lines.append(f"…and {len(open_pos) - 10} more.")
        lines.append(f"Unrealized P&L: ₹{unrealized:+,.2f}")

    lines.append(f"Closed today: {len(closed_today)} · Realized P&L: ₹{realized_today:+,.2f}")
    return "\n".join(lines)


def _format_portfolio_summary() -> str:
    from core import portfolio, upstox_data

    holdings = portfolio.get_portfolio() or []
    if not holdings:
        return "Portfolio is empty."

    syms = sorted({str(h.get("symbol") or "").upper() for h in holdings if h.get("symbol")})
    quotes = {}
    try:
        quotes = upstox_data.get_quotes(syms) or {}
    except Exception:
        pass

    invested = 0.0
    current = 0.0
    day_pnl = 0.0
    movers = []
    for h in holdings:
        sym = str(h.get("symbol") or "").upper()
        qty = float(h.get("quantity") or 0)
        buy = float(h.get("buyPrice") or 0)
        q = quotes.get(sym) or {}
        ltp = float(q.get("price") or buy)
        chg = float(q.get("change") or 0)
        pct = float(q.get("changePercent") or 0)
        invested += buy * qty
        current += ltp * qty
        day_pnl += chg * qty
        movers.append((abs(pct), pct, sym))

    total_pnl = current - invested
    total_pct = (total_pnl / invested * 100.0) if invested > 0 else 0.0
    lines = [
        f"Portfolio ({len(holdings)} holdings)",
        f"Value: ₹{current:,.2f} (Invested ₹{invested:,.2f})",
        f"Total P&L: ₹{total_pnl:+,.2f} ({total_pct:+.2f}%)",
        f"Day P&L: ₹{day_pnl:+,.2f}",
    ]
    if movers:
        movers.sort(reverse=True)
        _, pct, sym = movers[0]
        lines.append(f"Top mover: {sym} ({pct:+.2f}%)")
    return "\n".join(lines)


def _handle_callback(token: str, creds: tuple[str, str], callback: dict, allowed_chat: str, store=None) -> bool:
    from api import alerts

    msg = callback.get("message") or {}
    chat_id = str((msg.get("chat") or {}).get("id") or "")
    if chat_id != str(allowed_chat):
        return False

    cb_id = str(callback.get("id") or "")
    data = str(callback.get("data") or "")
    message_id = msg.get("message_id")
    reply_text = "Done."

    parts = data.split(":")
    if len(parts) == 3 and parts[0] == "alert":
        action, alert_id = parts[1], parts[2]
        try:
            if action == "pause":
                alerts.set_alert_rule_state(alert_id, alerts.AlertRuleState(paused=True), True)
                reply_text = "Alert paused."
            elif action == "resume":
                alerts.set_alert_rule_state(alert_id, alerts.AlertRuleState(paused=False), True)
                reply_text = "Alert resumed."
            elif action == "del":
                alerts.remove_alert_rule(alert_id, True)
                reply_text = "Alert deleted."
        except Exception as exc:
            reply_text = f"Could not update alert: {exc}"

        if message_id is not None:
            text, markup = _render_alerts_view()
            try:
                telegram.edit_message(creds, message_id, text, reply_markup=markup)
            except telegram.TelegramError as exc:
                logger.warning("Failed to edit Telegram alerts message: %s", exc)

    elif len(parts) == 3 and parts[0] == "lab":
        from core.strategy_lab import Store
        from core.strategy_lab.strategies import approve_strategy_version

        s = store or Store()
        action, target_id = parts[1], parts[2]
        try:
            if action == "approve":
                approve_strategy_version(
                    s,
                    target_id,
                    authenticated_identity="telegram",
                    approval_note="Approved via Telegram bot",
                )
                reply_text = "Strategy approved."
            elif action == "discard":
                _discard_strategy(s, target_id)
                reply_text = "Strategy discarded."
        except Exception as exc:
            reply_text = f"Could not update strategy: {exc}"

        if message_id is not None:
            text, markup = _render_lab_view(s)
            try:
                telegram.edit_message(creds, message_id, text, reply_markup=markup)
            except telegram.TelegramError as exc:
                logger.warning("Failed to edit Telegram lab message: %s", exc)

    if cb_id:
        try:
            telegram.answer_callback_query(token, cb_id, text=reply_text)
        except telegram.TelegramError:
            pass
    return True


def _handle_message(token: str, creds: tuple[str, str], msg: dict, update_id: int, store=None) -> bool:
    text = str(msg.get("text") or "").strip()
    thread_id = msg.get("message_thread_id")
    if text.startswith("/"):
        parts = text.split(maxsplit=1)
        cmd = parts[0].split("@", 1)[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        markup = None
        parse_mode = None
        if cmd in ("/start", "/help"):
            reply = _help_text()
            parse_mode = "HTML"
        elif cmd in ("/q", "/quote"):
            reply = _format_quote(arg) if arg else "Usage: /q SYMBOL (example: /q RELIANCE)"
        elif cmd == "/chart":
            if not arg:
                reply = "Usage: /chart SYMBOL (example: /chart KRISHANA)"
            else:
                try:
                    reply = _send_chart_snapshot(creds, arg, thread_id=thread_id)
                except telegram.TelegramError as exc:
                    reply = f"Could not send chart: {exc}"
                if not reply:
                    return True
        elif cmd == "/alerts":
            reply, markup = _render_alerts_view()
        elif cmd == "/alert":
            reply = _create_alert_from_command(text)
        elif cmd == "/paper":
            reply = _format_paper_summary()
        elif cmd == "/portfolio":
            reply = _format_portfolio_summary()
        elif cmd == "/lab":
            reply, markup = _render_lab_view(store)
        elif cmd == "/topics":
            reply = _format_topics_status()
        elif cmd == "/settopic":
            reply = _handle_settopic(arg, msg)
        else:
            reply = f"Unknown command: {cmd}\n\n{_help_text()}"
            parse_mode = "HTML"
        try:
            telegram.send_telegram(creds, reply, parse_mode=parse_mode, reply_markup=markup, message_thread_id=thread_id)
        except telegram.TelegramError as exc:
            logger.warning("Failed to reply to Telegram command %s: %s", cmd, exc)
        return True

    # Delegate videos, documents, and Instagram reel links to Strategy Lab inbox.
    from core.strategy_lab.telegram_inbox import handle_media_or_reference_message

    if handle_media_or_reference_message(token, creds, msg, update_id, store):
        return True

    # Plain-text questions fall through to Gemini AI market Q&A.
    if text:
        reply = _ask_ai(text)
        try:
            telegram.send_telegram(creds, reply, message_thread_id=thread_id)
        except telegram.TelegramError as exc:
            logger.warning("Failed to send Telegram AI reply: %s", exc)
        return True
    return False


def poll_telegram_bot_once(store=None, offset_path: Path = OFFSET_PATH) -> int:
    """Poll Telegram getUpdates once and dispatch commands, callbacks, and Strategy Lab media."""
    config = telegram.read_json(telegram.CONFIG_PATH)
    creds = telegram.telegram_credentials(config)
    if not creds:
        return 0
    token, allowed_chat = creds
    offset = _read_offset(offset_path)

    params = {"timeout": 1, "limit": 20}
    if offset:
        params["offset"] = offset
    try:
        updates = telegram.call_telegram_api(token, "getUpdates", params, timeout=20)
    except telegram.TelegramError as exc:
        logger.warning("Telegram getUpdates failed: %s", exc)
        return 0
    if not isinstance(updates, list):
        return 0

    handled = 0
    next_offset = offset
    for update in updates:
        if not isinstance(update, dict):
            continue
        update_id = int(update.get("update_id") or 0)
        if update_id >= next_offset:
            next_offset = update_id + 1

        callback = update.get("callback_query")
        if isinstance(callback, dict):
            if _handle_callback(token, creds, callback, allowed_chat, store=store):
                handled += 1
            continue

        msg = update.get("message") or update.get("channel_post") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or "")
        if chat_id != str(allowed_chat):
            continue

        if _handle_message(token, creds, msg, update_id, store):
            handled += 1

    if next_offset != offset:
        _write_offset(next_offset, offset_path)
    return handled


async def telegram_bot_loop() -> None:
    """Unified background task polling Telegram for commands, callbacks, and Strategy Lab inbox."""
    from core.strategy_lab import Store

    store = Store()
    logger.info("Starting unified StockPulse Telegram bot loop")
    config = telegram.read_json(telegram.CONFIG_PATH)
    creds = telegram.telegram_credentials(config)
    if creds:
        try:
            await asyncio.to_thread(
                telegram.call_telegram_api,
                creds[0],
                "setMyCommands",
                {"commands": BOT_COMMANDS},
                10,
            )
        except Exception as exc:
            logger.warning("Failed to register Telegram bot commands menu: %s", exc)
    while True:
        try:
            await asyncio.to_thread(poll_telegram_bot_once, store)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Telegram bot loop error")
        await asyncio.sleep(POLL_SECONDS)
