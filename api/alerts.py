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
import hashlib
import json
import os
import math
from functools import wraps
from threading import RLock
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel

from core import upstox_data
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


def _save_json(path, doc):
    save_state(_alert_db_key(path), doc, cache_path=path)


def _serialize_alert_changes(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        with _ALERT_LOCK:
            return handler(*args, **kwargs)
    return wrapped


def _record_alert_change(doc, event, alert_id, symbol):
    history = doc.setdefault("audit", [])
    history.append({"event": event, "id": alert_id, "symbol": symbol,
                    "time": datetime.datetime.now(IST).isoformat()})
    doc["audit"] = history[-500:]


def _alert_id(symbol, atype, price, at):
    blob = "%s|%s|%s|%s" % (symbol, atype, price, at)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


@router.get("/clock")
def alert_clock():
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
                _save_json(ALERT_STATE_FILE, state)
        _save_json(ALERTS_FILE, rules)
        return {"id": aid, "message": "alert rule added", "rule": entry}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/rules")
def list_alert_rules(auth: bool = Depends(verify_api_key)):
    """List all alert rules."""
    return _load_json(ALERTS_FILE, {"rules": []})


@router.get("/rules/audit")
def alert_audit(auth: bool = Depends(verify_api_key)):
    return {"events": _load_json(ALERTS_FILE, {}).get("audit", [])}


@router.patch("/rules/{alert_id}")
@_serialize_alert_changes
def set_alert_rule_state(alert_id: str, change: AlertRuleState, auth: bool = Depends(verify_api_key)):
    doc = _load_json(ALERTS_FILE, {"rules": []})
    rule = next((item for item in doc["rules"] if item.get("id") == alert_id), None)
    if rule is None:
        raise HTTPException(404, "Alert not found")
    rule["paused"] = change.paused
    _record_alert_change(doc, "pause" if change.paused else "resume", alert_id, rule["symbol"])
    _save_json(ALERTS_FILE, doc)
    return {"rule": rule}


@router.delete("/rules/{alert_id}")
@_serialize_alert_changes
def remove_alert_rule(alert_id: str, auth: bool = Depends(verify_api_key)):
    """Remove an alert rule by ID."""
    rules = _load_json(ALERTS_FILE, {"rules": []})
    deleted = next((item for item in rules["rules"] if item.get("id") == alert_id), None)
    before = len(rules["rules"])
    rules["rules"] = [r for r in rules["rules"] if r.get("id") != alert_id]
    if len(rules["rules"]) == before:
        raise HTTPException(status_code=404, detail="alert rule %s not found" % alert_id)
    _record_alert_change(rules, "delete", alert_id, deleted.get("symbol") if deleted else None)
    state = _load_json(ALERT_STATE_FILE, {})
    if state.pop(f"sample|{alert_id}", None) is not None:
        _save_json(ALERT_STATE_FILE, state)
    _save_json(ALERTS_FILE, rules)
    return {"id": alert_id, "message": "alert rule removed"}


@router.post("/check", response_model=AlertCheckResponse)
@_serialize_alert_changes
def check_alerts(auth: bool = Depends(verify_api_key)):
    """Check which alerts have fired since last check. Each rings once."""
    try:
        now = datetime.datetime.now(IST)
        rules = _load_json(ALERTS_FILE, {"rules": []})
        state = _load_json(ALERT_STATE_FILE, {})
        rang = []
        checked_at = now.isoformat()

        today = now.date().isoformat()
        phase = get_session_phase(now)
        quote_cache = {}
        indicator_cache = {}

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
                state[sample_key] = sample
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
                        msg = "%s at or above ₹%s (current ₹%s)" % (sym, threshold, price)
                elif atype in ("below", "stop"):
                    if price is not None and price <= threshold and not state.get(key):
                        fired = True
                        msg = "%s at or below ₹%s (current ₹%s)" % (sym, threshold, price)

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
                        msg = "%s moved %.2f%% %s from previous close ₹%s (current ₹%s)" % (
                            sym, abs(move_pct), direction, prev, price)

            if fired:
                r["rung"] = True
                r["rung_at"] = checked_at
                _record_alert_change(rules, "trigger", r.get("id"), sym)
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

        # Deliver fired alerts via Telegram when opted in
        telegram_rules = {
            rule.get("id"): rule
            for rule in rules.get("rules", [])
            if rule.get("telegram_delivery")
        }
        for fired in rang:
            rule = telegram_rules.get(fired["id"])
            if rule:
                message = (
                    f"🚨 StockPulse Alert\n"
                    f"{rule.get('symbol')} · {rule.get('type')}\n"
                    f"{fired['message']}\n"
                    f"{fired['rung_at']}"
                )
                send_telegram_message(message)

        # Persist updated rules (rung flags) and state
        _save_json(ALERTS_FILE, rules)
        _save_json(ALERT_STATE_FILE, state)

        return {"rang": rang, "checked_at": checked_at}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


async def alert_monitor_loop(interval_seconds: int = 15):
    """Continuously evaluate alert rules on the backend even without an open chart tab."""
    import asyncio
    while True:
        try:
            await asyncio.to_thread(check_alerts, True)
        except Exception:
            pass
        await asyncio.sleep(interval_seconds)
