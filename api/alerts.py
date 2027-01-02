"""Price Alerts API (port of trader-alerts from Indian Day Trader).

Price alerts, stop/target alerts, opening bell, and MIS square-off reminder.
Rules ring once per trigger. Advisory only — no automated execution.

Endpoints:
  GET  /api/alerts/clock              NSE open/closed status + session clock
  POST /api/alerts/quote/{symbol}     Fetch + save a quote
  POST /api/alerts/rules              Add a price/stop/target/pct/time alert
  GET  /api/alerts/rules              List active alerts
  POST /api/alerts/check              Check which alerts fired (since last check)
  DELETE /api/alerts/rules/{alert_id} Remove an alert rule
"""

from __future__ import annotations

import datetime
from copy import deepcopy
import hashlib
import html
import json
import logging
import os
import math
from functools import wraps
from threading import RLock
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel

from core import upstox_data
from core.cache import Cache, cached
from core.chart_alert_rules import CHART_RULE_TYPES, INDICATOR_TRANSITIONS, indicator_sample, transition
from core.trader_core import (
    IST,
    get_default_calendar,
    get_session_phase,
    is_trading_day,
)
from core.auth import verify_api_key
from api.advanced import send_telegram_message

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
logger = logging.getLogger(__name__)

# Cache instances
_alert_rules_cache = Cache(ttl_seconds=30, namespace="alert-rules")  # Per-user, short TTL
_alert_clock_cache = Cache(ttl_seconds=10, namespace="alert-clock")  # Very short for clock

PRICE_RULE_TYPES = {
    "above",
    "below",
    "target",
    "stop",
    "cross_above",
    "cross_below",
    "enter_range",
    "leave_range",
}
MAX_TELEGRAM_ATTEMPTS = 5


_ALERT_META = {
    "above": ("📈", "Above Alert"),
    "cross_above": ("📈", "Crossed Above"),
    "below": ("📉", "Below Alert"),
    "cross_below": ("📉", "Crossed Below"),
    "target": ("🎯", "Target Hit"),
    "stop": ("🛑", "Stop Hit"),
    "pct_move": ("⚡", "Price Move"),
    "opening_bell": ("🔔", "Opening Bell"),
    "time": ("⏰", "Reminder"),
    "enter_range": ("↔️", "Entered Range"),
    "leave_range": ("↕️", "Left Range"),
    "rsi_above": ("📈", "RSI Crossed Above"),
    "rsi_below": ("📉", "RSI Crossed Below"),
    "ma_cross_above": ("📈", "SMA Crossed Above"),
    "ma_cross_below": ("📉", "SMA Crossed Below"),
}


def _fmt_rupee(value: Optional[float], decimals: int = 2) -> str:
    if value is None or not math.isfinite(float(value)):
        return "—"
    v = float(value)
    if decimals == 0 or v.is_integer():
        return f"₹{v:,.0f}"
    return f"₹{v:,.{decimals}f}"


def format_alert_telegram(rule: dict, body: str, rung_ts: str) -> str:
    """Format a clean, scannable HTML Telegram alert message."""
    raw_sym = str(rule.get("symbol") or "").upper()
    sym = html.escape(raw_sym.removesuffix(".NS").removesuffix(".BO"))
    atype = str(rule.get("type") or "")
    icon, label = _ALERT_META.get(atype, ("🔔", atype.replace("_", " ").title() or "Alert"))

    lines = [f"{icon} <b>{sym}</b>  ·  {html.escape(label)}", ""]

    last_price = rule.get("last_price")
    threshold = rule.get("price")
    change_pct = rule.get("last_change_pct")

    if atype in ("above", "below", "target", "stop", "cross_above", "cross_below") and last_price is not None:
        price_str = _fmt_rupee(last_price, decimals=2)
        if change_pct is not None and math.isfinite(float(change_pct)):
            price_str += f"  ({float(change_pct):+.2f}%)"
        lines.append(f"Price:   <b>{html.escape(price_str)}</b>")
        if threshold is not None:
            lines.append(f"Level:   <code>{html.escape(_fmt_rupee(threshold, decimals=0 if float(threshold).is_integer() else 2))}</code>")
    elif atype in ("enter_range", "leave_range") and last_price is not None:
        lines.append(f"Price:   <b>{html.escape(_fmt_rupee(last_price, decimals=2))}</b>")
        if threshold is not None and rule.get("upper") is not None:
            lines.append(
                f"Range:   <code>{html.escape(_fmt_rupee(threshold, decimals=0))} – "
                f"{html.escape(_fmt_rupee(rule.get('upper'), decimals=0))}</code>"
            )
    elif atype == "pct_move" and last_price is not None:
        lines.append(f"Price:   <b>{html.escape(_fmt_rupee(last_price, decimals=2))}</b>")
        if change_pct is not None and math.isfinite(float(change_pct)):
            lines.append(f"Move:    <code>{float(change_pct):+.2f}%</code>")
    else:
        lines.append(html.escape(body))

    lines.append(f"Time:    {html.escape(rung_ts)}")
    return "\n".join(lines)


def normalize_alert_price(value: Optional[float]) -> Optional[float]:
    """Round Indian equity alert prices to whole rupees."""
    if value is None or not math.isfinite(value):
        return value
    return float(round(value))

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
ALERTS_FILE = os.path.join(DATA_DIR, "alerts.json")
ALERT_STATE_FILE = os.path.join(DATA_DIR, "alert_state.json")
_ALERT_LOCK = RLock()

OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
MIS_SQUARE_OFF = "15:15"


class AlertError(Exception):
    pass


class QuoteRequest(BaseModel):
    symbol: str


class AlertRule(BaseModel):
    symbol: str
    type: str  # above, below, target, stop, pct_move, opening_bell, time
    price: Optional[float] = None
    pct: Optional[float] = None
    ref: Optional[float] = None
    at: Optional[str] = None  # HH:MM IST for 'time' type
    label: Optional[str] = None
    rearm: bool = False
    date: Optional[str] = None  # YYYY-MM-DD (plan-specific date)
    upper: Optional[float] = None
    period: int = 14
    slow_period: int = 21
    expires: Optional[datetime.date] = None
    session_only: bool = False
    browser_notifications: bool = False
    telegram_delivery: bool = False


class AlertRuleState(BaseModel):
    paused: bool


class AlertCheckResponse(BaseModel):
    rang: list[dict]
    checked_at: str


from core.state_store import load_state, save_state


def _alert_db_key(path: str) -> Optional[str]:
    base = os.path.splitext(os.path.basename(path))[0]
    if os.path.normpath(os.path.dirname(path)) == os.path.normpath(DATA_DIR) and base in {
        "alerts", "alert_state", "prices"
    }:
        return base
    return None


def _load_json(path, default):
    expect_list = isinstance(default, list)
    return load_state(
        _alert_db_key(path),
        fallback_path=path,
        default=lambda: default,
        expect_list=expect_list,
    )


_DEFAULT_LOAD_JSON = _load_json
_MONITOR_DOCUMENT_CACHE = {}
_MONITOR_PERSISTENCE_UNCERTAIN = False


def _document_stamp(path):
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return (stat.st_ino, stat.st_mtime_ns, stat.st_size)


def _monitor_load(path, default):
    if _load_json is not _DEFAULT_LOAD_JSON:
        return _load_json(path, default)
    stamp = _document_stamp(path)
    cached = _MONITOR_DOCUMENT_CACHE.get(path)
    if cached is not None and stamp is not None and cached[0] == stamp:
        return cached[1]
    doc = _load_json(path, default)
    after = _document_stamp(path)
    if after is not None:
        _MONITOR_DOCUMENT_CACHE[path] = (after, doc)
    return doc


def _save_json(path, doc, *, authoritative=False):
    saved = save_state(
        _alert_db_key(path), doc, cache_path=path, authoritative=authoritative
    )
    if not saved and authoritative:
        raise AlertError(f"Failed to persist alert document: {path}")
    if not saved:
        return False
    if path == ALERTS_FILE:
        # The file/DB write is authoritative; invalidate derived copies only
        # after it succeeds so failed saves cannot expose an uncommitted state.
        _alert_rules_cache.invalidate_sync("_list_alert_rules_cached:():{}")
        _MONITOR_DOCUMENT_CACHE.pop(path, None)
    stamp = _document_stamp(path)
    if stamp is not None and _load_json is _DEFAULT_LOAD_JSON:
        _MONITOR_DOCUMENT_CACHE[path] = (stamp, doc)


def _serialize_alert_changes(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        with _ALERT_LOCK:
            return handler(*args, **kwargs)
    return wrapped


def _restore_monitor_document(target, original):
    target.clear()
    target.update(deepcopy(original))


def _rollback_monitor_persistence(
    original_rules, original_state, rules_attempted, state_attempted
):
    """Restore monitor memory and compensate any document saved before failure."""
    compensation_failed = False
    if rules_attempted:
        try:
            _save_json(ALERTS_FILE, original_rules, authoritative=True)
        except Exception:
            compensation_failed = True
            logger.exception("Could not compensate alert-rule monitor save")
    if state_attempted:
        try:
            _save_json(ALERT_STATE_FILE, original_state, authoritative=True)
        except Exception:
            compensation_failed = True
            logger.exception("Could not compensate alert-state monitor save")
    _MONITOR_DOCUMENT_CACHE.pop(ALERTS_FILE, None)
    _MONITOR_DOCUMENT_CACHE.pop(ALERT_STATE_FILE, None)
    return not compensation_failed


def reset_alert_monitor_persistence():
    """Clear the fail-closed latch after an operator repairs durable state."""
    global _MONITOR_PERSISTENCE_UNCERTAIN
    _MONITOR_PERSISTENCE_UNCERTAIN = False


def _record_alert_change(doc, event, alert_id, symbol):
    history = doc.setdefault("audit", [])
    history.append({"event": event, "id": alert_id, "symbol": symbol,
                    "time": datetime.datetime.now(IST).isoformat()})
    doc["audit"] = history[-500:]


def _alert_id(symbol, atype, price, at):
    blob = "%s|%s|%s|%s" % (symbol, atype, price, at)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


@cached(_alert_clock_cache)
def _alert_clock_cached():
    """NSE market clock: open/closed, session phase, IST time."""
    now = datetime.datetime.now(IST)
    cal = get_default_calendar()
    trading = cal.is_trading_day(now.date())
    phase = get_session_phase(now)
    is_open = trading and phase in ("pre-open", "orb", "active", "pre-close")

    # Next open
    next_open = None
    d = now.date()
    for i in range(1, 16):
        nd = d + datetime.timedelta(days=i)
        if cal.is_trading_day(nd):
            next_open = "%s 09:15 IST" % nd.isoformat()
            break

    return {
        "ist_time": now.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "date": d.isoformat(),
        "is_trading_day": trading,
        "session_phase": phase,
        "is_open": is_open,
        "market_open": "09:15 IST",
        "market_close": "15:30 IST",
        "mis_square_off": MIS_SQUARE_OFF + " IST",
        "next_open": next_open,
    }


@router.get("/clock")
def alert_clock():
    return _alert_clock_cached()


@router.post("/quote/{symbol}")
def alert_quote(symbol: str, req: QuoteRequest, auth: bool = Depends(verify_api_key)):
    """Fetch and save a quote for alert reference."""
    sym = (req.symbol or symbol).upper()
    try:
        q = latest_quote(sym)
        if not q:
            raise HTTPException(status_code=404, detail="No quote for %s" % sym)
        doc = {
            "symbol": sym,
            "price": q.get("price"),
            "change": q.get("change"),
            "change_percent": q.get("changePercent"),
            "fetched": datetime.datetime.now(IST).isoformat(),
            "source": "upstox",
        }
        _save_json(ALERTS_FILE.replace("alerts.json", "prices.json"), doc)
        return doc
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/rules")
@_serialize_alert_changes
def add_alert_rule(rule: AlertRule, auth: bool = Depends(verify_api_key)):
    """Add a price/stop/target/pct/time alert rule."""
    try:
        sym = rule.symbol.upper()
        rules = _load_json(ALERTS_FILE, {"rules": []})

        # Validate type
        valid_types = ("above", "below", "target", "stop", "pct_move", "opening_bell", "time")
        if rule.type not in valid_types and rule.type not in CHART_RULE_TYPES:
            raise HTTPException(status_code=400, detail="invalid type: %s" % rule.type)

        if rule.type in ("above", "below", "target", "stop") and rule.price is None:
            raise HTTPException(status_code=400, detail="type %s requires a price" % rule.type)
        if rule.type == "pct_move" and rule.pct is None:
            raise HTTPException(status_code=400, detail="pct_move requires a pct value")
        if rule.type == "time" and not rule.at:
            raise HTTPException(status_code=400, detail="time type requires an at (HH:MM)")

        if rule.type in PRICE_RULE_TYPES:
            if rule.price is not None:
                rule.price = normalize_alert_price(rule.price)
            if rule.upper is not None:
                rule.upper = normalize_alert_price(rule.upper)

        if rule.type in CHART_RULE_TYPES:
            if not rule.type.startswith("ma_") and (rule.price is None or not math.isfinite(rule.price) or rule.price <= 0):
                raise HTTPException(400, "A positive threshold is required")
            if rule.type in ("enter_range", "leave_range") and (
                rule.upper is None or not math.isfinite(rule.upper) or rule.upper <= rule.price
            ):
                raise HTTPException(400, "The upper level must exceed the lower level")
            if rule.type.startswith("rsi_") and not 0 < rule.price <= 100:
                raise HTTPException(400, "RSI threshold must be between 0 and 100")
            if rule.type in INDICATOR_TRANSITIONS and not 2 <= rule.period <= 200:
                raise HTTPException(400, "Indicator period must be between 2 and 200")
            if rule.type.startswith("ma_") and not rule.period < rule.slow_period <= 250:
                raise HTTPException(400, "Slow average must be longer than the fast average")
        identity = rule.at
        if rule.type in CHART_RULE_TYPES:
            identity = f"{rule.upper}|{rule.period}|{rule.slow_period}"
        aid = _alert_id(sym, rule.type, rule.price, identity)
        existing = any(item.get("id") == aid for item in rules["rules"])
        entry = {
            "id": aid,
            "symbol": sym,
            "type": rule.type,
            "price": rule.price,
            "pct": rule.pct,
            "ref": rule.ref,
            "at": rule.at,
            "label": rule.label or ("%s alert on %s" % (rule.type, sym)),
            "rearm": rule.rearm,
            "date": rule.date,
            "upper": rule.upper,
            "period": rule.period,
            "slow_period": rule.slow_period,
            "expires": rule.expires.isoformat() if rule.expires else None,
            "session_only": rule.session_only,
            "browser_notifications": rule.browser_notifications,
            "telegram_delivery": rule.telegram_delivery,
            "paused": False,
            "created": datetime.datetime.now(IST).isoformat(),
            "rung": False,
            "rung_at": None,
        }
        rules["rules"] = [r for r in rules["rules"] if r.get("id") != aid] + [entry]
        _record_alert_change(rules, "update" if existing else "create", aid, sym)
        if rule.type in CHART_RULE_TYPES:
            state = _load_json(ALERT_STATE_FILE, {})
            if state.pop(f"sample|{aid}", None) is not None:
                _save_json(ALERT_STATE_FILE, state, authoritative=True)
        _save_json(ALERTS_FILE, rules, authoritative=True)
        return {"id": aid, "message": "alert rule added", "rule": entry}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@cached(_alert_rules_cache)
def _list_alert_rules_cached():
    """List all alert rules."""
    return _load_json(ALERTS_FILE, {"rules": []})


@router.get("/rules")
def list_alert_rules(auth: bool = Depends(verify_api_key)):
    """List all alert rules."""
    return _list_alert_rules_cached()


@router.get("/rules/audit")
def alert_audit(auth: bool = Depends(verify_api_key)):
    return {"events": _load_json(ALERTS_FILE, {}).get("audit", [])}


@router.patch("/rules/{alert_id}")
@_serialize_alert_changes
def set_alert_rule_state(alert_id: str, change: AlertRuleState, auth: bool = Depends(verify_api_key)):
    try:
        doc = _load_json(ALERTS_FILE, {"rules": []})
        rule = next((item for item in doc["rules"] if item.get("id") == alert_id), None)
        if rule is None:
            raise HTTPException(404, "Alert not found")
        rule["paused"] = change.paused
        _record_alert_change(doc, "pause" if change.paused else "resume", alert_id, rule["symbol"])
        _save_json(ALERTS_FILE, doc, authoritative=True)
        return {"rule": rule}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/rules/{alert_id}")
@_serialize_alert_changes
def remove_alert_rule(alert_id: str, auth: bool = Depends(verify_api_key)):
    """Remove an alert rule by ID."""
    try:
        rules = _load_json(ALERTS_FILE, {"rules": []})
        deleted = next((item for item in rules["rules"] if item.get("id") == alert_id), None)
        before = len(rules["rules"])
        rules["rules"] = [r for r in rules["rules"] if r.get("id") != alert_id]
        if len(rules["rules"]) == before:
            raise HTTPException(status_code=404, detail="alert rule %s not found" % alert_id)
        _record_alert_change(rules, "delete", alert_id, deleted.get("symbol") if deleted else None)
        state = _load_json(ALERT_STATE_FILE, {})
        if state.pop(f"sample|{alert_id}", None) is not None:
            _save_json(ALERT_STATE_FILE, state, authoritative=True)
        _save_json(ALERTS_FILE, rules, authoritative=True)
        return {"id": alert_id, "message": "alert rule removed"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/check", response_model=AlertCheckResponse)
@_serialize_alert_changes
def check_alerts(auth: bool = Depends(verify_api_key)):
    """Check which alerts have fired since last check. Each rings once."""
    global _MONITOR_PERSISTENCE_UNCERTAIN
    if _MONITOR_PERSISTENCE_UNCERTAIN:
        raise HTTPException(
            status_code=503,
            detail="Alert monitor persistence requires operator recovery",
        )
    try:
        now = datetime.datetime.now(IST)
        rules = _monitor_load(ALERTS_FILE, {"rules": []})
        state = _monitor_load(ALERT_STATE_FILE, {})
        original_rules = deepcopy(rules)
        original_state = deepcopy(state)
        rules_dirty = False
        state_dirty = False
        rules_attempted = False
        state_attempted = False
        rang = []
        checked_at = now.isoformat()

        today = now.date().isoformat()
        phase = get_session_phase(now)
        quote_cache = {}
        indicator_cache = {}

        quote_symbols = []
        for r in rules.get("rules", []):
            if r.get("paused") or (r.get("expires") and r["expires"] < today):
                continue
            if r.get("session_only") and (not is_trading_day(now.date()) or not OPEN <= now.time() < CLOSE):
                continue
            if r.get("rung") and not r.get("rearm"):
                continue
            if r.get("date") and r.get("date") != today:
                continue
            atype = r.get("type")
            sym = r.get("symbol")
            if sym and (
                atype in ("above", "below", "target", "stop", "pct_move")
                or (atype in CHART_RULE_TYPES and atype not in INDICATOR_TRANSITIONS)
            ):
                if sym not in quote_symbols:
                    quote_symbols.append(sym)
        if quote_symbols:
            try:
                batch = upstox_data.get_quotes(quote_symbols) or {}
                quote_cache.update(batch)
            except Exception as exc:
                logger.warning("Batch quote fetch failed during alert check: %s", exc)

        def latest_quote(symbol):
            if symbol not in quote_cache:
                quote_cache[symbol] = upstox_data.get_quote(symbol)
            return quote_cache[symbol]

        for r in rules.get("rules", []):
            if r.get("paused") or (r.get("expires") and r["expires"] < today):
                continue
            if r.get("session_only") and (not is_trading_day(now.date()) or not OPEN <= now.time() < CLOSE):
                continue
            if r.get("rung") and not r.get("rearm"):
                continue
            sym = r.get("symbol")
            atype = r.get("type")
            date_filter = r.get("date")
            if date_filter and date_filter != today:
                continue

            fired = False
            key = None
            msg = ""
            triggered_quote = None

            if atype in CHART_RULE_TYPES:
                if atype in INDICATOR_TRANSITIONS:
                    if sym not in indicator_cache:
                        indicator_cache[sym] = upstox_data.get_stock_data(sym, period="2y", interval="1d")
                    sample = indicator_sample(indicator_cache[sym], atype, r.get("period", 14), r.get("slow_period", 21))
                else:
                    quote = latest_quote(sym)
                    sample = quote.get("price") if quote else None
                if sample is None or not math.isfinite(sample):
                    continue
                sample_key = f"sample|{r['id']}"
                previous = state.get(sample_key)
                if previous != sample:
                    state[sample_key] = sample
                    state_dirty = True
                threshold = 0 if atype.startswith("ma_") else r["price"]
                if transition(atype, previous, sample, threshold, r.get("upper")):
                    fired = True
                    msg = f"{sym}: {atype.replace('_', ' ')} (value {sample:.2f})"

            elif atype == "opening_bell":
                key = sym + "|opening_bell|" + today
                if phase == "orb" and not state.get(key):
                    fired = True
                    msg = "NSE opening bell (09:15 IST)"

            elif atype == "time":
                if r.get("at"):
                    hh, mm = r["at"].split(":")
                    at_t = datetime.time(int(hh), int(mm))
                    now_t = now.time()
                    # Ring once when clock passes the time
                    key = sym + "|time|" + r["at"] + "|" + today
                    if now_t >= at_t and not state.get(key):
                        fired = True
                        msg = r.get("label") or ("%s IST reminder" % r["at"])

            elif atype in ("above", "below", "target", "stop") and r.get("price") is not None:
                q = latest_quote(sym)
                if not q:
                    continue
                price = q.get("price")
                threshold = r["price"]
                key = sym + "|" + atype + "|" + str(threshold) + "|" + today
                if atype in ("above", "target"):
                    if price is not None and price >= threshold and not state.get(key):
                        fired = True
                        triggered_quote = q
                        msg = "%s at or above %s (current %s)" % (sym, _fmt_rupee(threshold), _fmt_rupee(price))
                elif atype in ("below", "stop"):
                    if price is not None and price <= threshold and not state.get(key):
                        fired = True
                        triggered_quote = q
                        msg = "%s at or below %s (current %s)" % (sym, _fmt_rupee(threshold), _fmt_rupee(price))

            elif atype == "pct_move" and r.get("pct") is not None:
                q = latest_quote(sym)
                if not q:
                    continue
                price = q.get("price")
                prev = q.get("previousClose") or price
                if prev and price is not None and prev > 0:
                    move_pct = ((price - prev) / prev) * 100
                    key = sym + "|pct_move|" + str(r["pct"]) + "|" + today
                    direction = r.get("ref") or ("up" if move_pct >= 0 else "down")
                    if abs(move_pct) >= r["pct"] and not state.get(key):
                        fired = True
                        triggered_quote = q
                        msg = "%s moved %.2f%% %s from previous close %s (current %s)" % (
                            sym, abs(move_pct), direction, _fmt_rupee(prev), _fmt_rupee(price))

            if fired:
                r["rung"] = True
                r["rung_at"] = checked_at
                r["last_message"] = msg
                if triggered_quote is not None:
                    r["last_price"] = triggered_quote.get("price")
                    r["last_change_pct"] = triggered_quote.get("changePercent")
                else:
                    r["last_price"] = None
                    r["last_change_pct"] = None
                r["telegram_sent"] = False
                r["telegram_attempts"] = 0
                r["telegram_error"] = None
                _record_alert_change(rules, "trigger", r.get("id"), sym)
                rules_dirty = True
                rang.append({
                    "id": r.get("id"),
                    "symbol": sym,
                    "type": atype,
                    "message": msg,
                    "rung_at": checked_at,
                    "browser_notifications": r.get("browser_notifications", False),
                })
                if key is not None:
                    state[key] = True
                    state_dirty = True

        # Deliver fired alerts (and retry any failed deliveries) via Telegram when opted in
        for rule in rules.get("rules", []):
            if not rule.get("telegram_delivery") or not rule.get("rung"):
                continue
            if rule.get("telegram_sent"):
                continue
            attempts = int(rule.get("telegram_attempts") or 0)
            if attempts >= MAX_TELEGRAM_ATTEMPTS:
                continue
            body = rule.get("last_message") or ""
            if not body:
                continue
            rung_at_raw = rule.get("rung_at") or checked_at
            try:
                rung_ts = datetime.datetime.fromisoformat(rung_at_raw).astimezone(IST).strftime("%d %b, %I:%M %p IST")
            except (TypeError, ValueError):
                rung_ts = str(rung_at_raw)
            message = format_alert_telegram(rule, body, rung_ts)
            rule["telegram_attempts"] = attempts + 1
            rules_dirty = True
            result = send_telegram_message(message, parse_mode="HTML", channel="alerts")
            if isinstance(result, dict) and result.get("ok"):
                rule["telegram_sent"] = True
                rule["telegram_error"] = None
            else:
                error_text = result.get("error") if isinstance(result, dict) else "Unknown delivery error"
                rule["telegram_sent"] = False
                rule["telegram_error"] = error_text
                logger.warning(
                    "Telegram alert delivery failed for %s (%s), attempt %d/%d: %s",
                    rule.get("symbol"),
                    rule.get("id"),
                    rule["telegram_attempts"],
                    MAX_TELEGRAM_ATTEMPTS,
                    error_text,
                )

        # Persist only documents that actually changed.
        try:
            if rules_dirty:
                rules_attempted = True
                _save_json(ALERTS_FILE, rules, authoritative=True)
            if state_dirty:
                state_attempted = True
                _save_json(ALERT_STATE_FILE, state, authoritative=True)
        except Exception:
            compensated = _rollback_monitor_persistence(
                original_rules, original_state, rules_attempted, state_attempted,
            )
            _restore_monitor_document(rules, original_rules)
            _restore_monitor_document(state, original_state)
            if not compensated:
                _MONITOR_PERSISTENCE_UNCERTAIN = True
                logger.critical(
                    "Alert monitor persistence could not be fully compensated; "
                    "monitor remains fail-closed until durable state is repaired"
                )
            raise

        return {"rang": rang, "checked_at": checked_at}
    except Exception as e:
        if "rules" in locals() and "original_rules" in locals():
            _restore_monitor_document(rules, original_rules)
        if "state" in locals() and "original_state" in locals():
            _restore_monitor_document(state, original_state)
        raise HTTPException(status_code=500, detail=str(e))


def _has_active_off_hours_rules(now: datetime.datetime) -> Optional[bool]:
    """Inspect cached alert rules (zero DB hit).

    Returns ``None`` when the cache has not been hydrated yet (cold start),
    distinct from ``False`` when the loaded rules document is empty or all rules
    are ``session_only``.
    """
    if ALERTS_FILE not in _MONITOR_DOCUMENT_CACHE:
        return None
    cached = _MONITOR_DOCUMENT_CACHE.get(ALERTS_FILE)
    if not cached or not isinstance(cached[1], dict):
        return False
    today = now.date().isoformat()
    for r in cached[1].get("rules", []):
        if r.get("paused") or (r.get("expires") and r["expires"] < today):
            continue
        if r.get("rung") and not r.get("rearm"):
            continue
        if r.get("date") and r["date"] != today:
            continue
        if not r.get("session_only"):
            return True
    return False


def _seconds_until_next_market_open(now: datetime.datetime) -> float:
    """Return bounded seconds until the next NSE session OPEN (IST)."""
    current = now.astimezone(IST)
    for days_ahead in range(0, 8):
        target_date = current.date() + datetime.timedelta(days=days_ahead)
        if not is_trading_day(target_date):
            continue
        candidate = datetime.datetime.combine(target_date, OPEN, tzinfo=IST)
        if candidate > current:
            return max(1.0, (candidate - current).total_seconds())
    return 360.0


def _alert_loop_interval(base_seconds: int, now: datetime.datetime | None = None) -> float:
    """Fast polling in-session; deadline-aware sleep off-hours while preserving non-session alerts."""
    from core.db_usage import optional_background_interval
    current = now or datetime.datetime.now(IST)
    in_session = is_trading_day(current.date()) and OPEN <= current.time() < CLOSE
    if in_session:
        return optional_background_interval(base_seconds)
    try:
        off_hours = max(float(base_seconds), float(os.getenv("ALERT_OFF_HOURS_INTERVAL_SECONDS", "360")))
    except (TypeError, ValueError):
        off_hours = max(float(base_seconds), 360.0)
    off_hours_state = _has_active_off_hours_rules(current)
    if off_hours_state is True:
        try:
            reminder_interval = max(float(base_seconds), float(os.getenv("ALERT_OFF_HOURS_REMINDER_INTERVAL_SECONDS", "60")))
        except (TypeError, ValueError):
            reminder_interval = max(float(base_seconds), 60.0)
        off_hours = min(off_hours, reminder_interval)
    until_open = _seconds_until_next_market_open(current)
    # Clamp quota-adjusted sleep to market-opening deadline so conservation never oversleeps OPEN.
    return min(optional_background_interval(off_hours), until_open)


async def alert_monitor_loop(interval_seconds: int = 15):
    """Continuously evaluate alert rules on the backend even without an open chart tab."""
    import asyncio
    # Hydrate persisted alert rules once on cold start so non-session-only alerts
    # survive Railway restarts even when the restart occurs outside market hours.
    if ALERTS_FILE not in _MONITOR_DOCUMENT_CACHE and not _MONITOR_PERSISTENCE_UNCERTAIN:
        try:
            await asyncio.to_thread(_monitor_load, ALERTS_FILE, {"rules": []})
        except Exception:
            logger.warning("Initial alert rules hydration failed; will retry in loop")
    while True:
        try:
            if _MONITOR_PERSISTENCE_UNCERTAIN:
                await asyncio.sleep(interval_seconds)
                continue
            from core.db_usage import should_run_optional_background
            now = datetime.datetime.now(IST)
            in_session = is_trading_day(now.date()) and OPEN <= now.time() < CLOSE
            off_hours_state = _has_active_off_hours_rules(now)
            should_check_off_hours = off_hours_state is None or off_hours_state is True
            if should_run_optional_background() and (in_session or should_check_off_hours):
                await asyncio.to_thread(check_alerts, True)
        except Exception:
            logger.exception("Alert monitor check failed")
        await asyncio.sleep(_alert_loop_interval(interval_seconds))
