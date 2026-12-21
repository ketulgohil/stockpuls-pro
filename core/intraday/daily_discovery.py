"""Shadow-mode daily setup discovery for the ₹50,000 paper trial.

The trial's daily layer answers one question per NSE session: which symbols
finished the last completed session with one of the five setup tags from
``trader-scanner``? It records the answer without placing any order. Intraday
confirmation is a later step and reads these records.

Design rules:

* Only completed daily candles are evaluated. A partial candle for the current
  session is never used, so a scan before the close cannot leak the future.
* Liquidity comes from the last completed session (close price and traded
  volume), not from a live pre-open quote.
* A run is keyed by the completed session date and stored as a single record
  per symbol, so reruns are idempotent.
* Every symbol that is not a setup carries an explicit status and reason
  (``missing_data``, ``stale_data``, ``illiquid``, ``short_history``, ...).
"""

from __future__ import annotations

import json
import math
from datetime import datetime, time, timedelta
from pathlib import Path

from core.intraday.daily_setups import (
    DEFAULT_MIN_VOLUME,
    DEFAULT_PRICE_FLOOR,
    MIN_DAILY_BARS,
    find_setups,
    reference_levels,
)
from core.trader_core.calendar import IST, get_default_calendar

STRATEGY_VERSION = "daily-setups-v1"
SESSION_CLOSE = time(15, 30)
KEEP_SESSIONS = 60
RETRY_AFTER = timedelta(minutes=5)


def last_completed_session(now, calendar=None):
    """Return the most recent NSE session whose daily candle should be complete.

    After the 15:30 close the current trading day is complete. Before it, and
    on non-trading days, walk back to the previous trading day. Returns
    ``None`` when the calendar cannot name a session within two weeks.
    """
    cal = calendar or get_default_calendar()
    day = now.date()
    if cal.is_trading_day(day) and now.time() >= SESSION_CLOSE:
        return day
    day -= timedelta(days=1)
    for _ in range(15):
        if cal.is_trading_day(day):
            return day
        day -= timedelta(days=1)
    return None


def preceding_session(day):
    """Find the NSE session strictly before the supplied trading date."""
    return last_completed_session(datetime.combine(day, time.min, IST))


def _completed_rows(df, session):
    """Rows up to ``session`` as (date, close, volume), oldest first."""
    rows = []
    for index, row in df.iterrows():
        day = str(index)[:10]
        if day > session.isoformat():
            continue
        try:
            close = float(row["Close"])
            volume = int(row["Volume"] or 0)
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(close) or close <= 0 or volume < 0:
            return None
        rows.append((day, close, volume))
    return rows


def evaluate_daily(symbol, df, session, now, min_price=DEFAULT_PRICE_FLOOR, min_volume=DEFAULT_MIN_VOLUME):
    """Evaluate one symbol's completed daily candles into a discovery record."""
    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    record = {
        "symbol": clean,
        "session_date": session.isoformat(),
        "setup_tags": [],
        "reference_levels": {},
        "liquidity": {"min_price": min_price, "min_volume": min_volume},
        "status": "missing_data",
        "reason": "No daily candles returned",
        "source": "trader-scanner",
        "strategy_version": STRATEGY_VERSION,
        "evaluated_at": now.isoformat(),
    }
    if df is None or getattr(df, "empty", True):
        return record

    rows = _completed_rows(df, session)
    if rows is None:
        record.update(status="malformed_data", reason="Daily candles contain a malformed close or volume")
        return record
    if not rows:
        return record
    if rows[-1][0] != session.isoformat():
        record.update(
            status="stale_data",
            reason="Latest completed candle is %s, expected %s" % (rows[-1][0], session.isoformat()),
        )
        return record
    if len(rows) < MIN_DAILY_BARS:
        record.update(
            status="short_history",
            reason="Only %d completed candles, need %d" % (len(rows), MIN_DAILY_BARS),
        )
        return record

    closes = [row[1] for row in rows]
    tags, numbers = find_setups(closes)
    price = closes[-1]
    volume = rows[-1][2]
    record["reference_levels"] = reference_levels(closes, numbers)
    record["liquidity"] = {
        "price": price,
        "volume": volume,
        "min_price": min_price,
        "min_volume": min_volume,
    }

    if price < min_price:
        record.update(status="illiquid", reason="Close %.2f is below the %.2f price floor" % (price, min_price))
    elif min_volume > 0 and volume < min_volume:
        record.update(
            status="illiquid",
            reason="Completed-session volume %d is below the %d floor" % (volume, min_volume),
        )
    elif not tags:
        record.update(status="no_setup", reason="No daily setup tag")
    else:
        record.update(setup_tags=tags, status="setup", reason=None)
    return record


class DailyDiscovery:
    """Persist one idempotent daily-setup result set per completed session."""

    def __init__(self, storage_file, symbols=None, fetch=None):
        self.storage_file = str(storage_file)
        self.symbols = list(symbols) if symbols is not None else None
        self._fetch = fetch
        self._last_attempt = None
        self.state = self._load()

    def _load(self):
        try:
            data = json.loads(Path(self.storage_file).read_text())
        except (OSError, ValueError):
            return {"strategy_version": STRATEGY_VERSION, "runs": {}}
        if not isinstance(data, dict) or not isinstance(data.get("runs"), dict):
            return {"strategy_version": STRATEGY_VERSION, "runs": {}}
        return data

    def _save(self):
        path = Path(self.storage_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state, indent=2))
        temp.replace(path)

    def _fetch_daily(self, symbol):
        if self._fetch is not None:
            return self._fetch(symbol, period="1y", interval="1d")
        from core import upstox_data

        return upstox_data.get_stock_data(symbol, period="1y", interval="1d")

    def _symbols(self):
        if self.symbols is not None:
            return self.symbols
        from core.data_fetcher import ALL_SYMBOLS

        return ALL_SYMBOLS

    def run(self, now, force=False, calendar=None, min_price=DEFAULT_PRICE_FLOOR,
            min_volume=DEFAULT_MIN_VOLUME):
        """Evaluate the latest completed session once. Safe to call repeatedly."""
        try:
            session = last_completed_session(now, calendar)
        except Exception as exc:  # calendar payload expired or unavailable
            if self.state.get("status") != "calendar_unavailable":
                self.state["status"] = "calendar_unavailable"
                self.state["reason"] = str(exc)
                self._save()
            return self.review()
        if session is None:
            if self.state.get("status") != "no_session":
                self.state["status"] = "no_session"
                self.state["reason"] = "Calendar has no trading day in the last two weeks"
                self._save()
            return self.review()

        key = session.isoformat()
        existing = self.state["runs"].get(key)
        if existing and not force:
            complete = existing.get("complete")
            if complete is None:
                complete = not existing.get("counts", {}).get("failed")
            if complete:
                self.state["status"] = "scanned"
                self.state["reason"] = None
                return self.review()
            if self._last_attempt and now - self._last_attempt < RETRY_AFTER:
                self.state["status"] = "retry_pending"
                self.state["reason"] = "Previous scan was incomplete; retrying later"
                return self.review()
        self._last_attempt = now

        symbols = self._symbols()
        counts = {
            "requested": len(symbols), "fetched": 0, "failed": 0, "setup": 0,
            "no_setup": 0, "illiquid": 0, "short_history": 0, "stale_data": 0,
            "missing_data": 0, "malformed_data": 0,
        }
        candidates = {}
        for symbol in symbols:
            try:
                df = self._fetch_daily(symbol)
            except Exception:
                counts["failed"] += 1
                record = evaluate_daily(symbol, None, session, now, min_price, min_volume)
            else:
                if df is not None and not getattr(df, "empty", True):
                    counts["fetched"] += 1
                record = evaluate_daily(symbol, df, session, now, min_price, min_volume)
            candidates[record["symbol"]] = record
            counts[record["status"]] = counts.get(record["status"], 0) + 1

        # If every fetched symbol was older than the expected session, the
        # provider has not published the completed candle yet. Keep the run
        # retryable instead of freezing a stale result for the whole day.
        complete = counts["fetched"] > 0 and counts["stale_data"] < counts["fetched"]
        self.state["runs"][key] = {
            "session_date": key,
            "completed_at": now.isoformat(),
            "complete": complete,
            "counts": counts,
            "candidates": candidates,
        }
        self._prune()
        self.state["status"] = "scanned" if complete else "awaiting_session_data"
        if complete:
            self.state["reason"] = None
        elif not counts["fetched"]:
            self.state["reason"] = "No daily candles available yet"
        else:
            self.state["reason"] = "Completed daily candle not published yet"
        self._save()
        return self.review()

    def _prune(self):
        runs = self.state.get("runs", {})
        for stale in sorted(runs)[:-KEEP_SESSIONS]:
            del runs[stale]

    def review(self, session_date=None):
        runs = self.state.get("runs", {})
        key = session_date or (max(runs) if runs else None)
        run = runs.get(key, {}) if key else {}
        candidates = sorted(run.get("candidates", {}).values(), key=lambda row: row["symbol"])
        return {
            "strategy_version": STRATEGY_VERSION,
            "status": self.state.get("status", "never_scanned"),
            "reason": self.state.get("reason"),
            "last_session_date": key,
            "last_run_at": run.get("completed_at"),
            "complete": run.get("complete", False),
            "counts": run.get("counts", {}),
            "setups": [row for row in candidates if row["status"] == "setup"],
            "skipped": [row for row in candidates if row["status"] != "setup"],
            "candidates": candidates,
        }
