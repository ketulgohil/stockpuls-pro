"""Market Scanner API (port of trader-scanner from Indian Day Trader).

Scans Nifty 50 charts for setups on NSE/BSE:
  - Daily pre-market setups (breakout_20d, bull_flag, reclaim_ma20, oversold, oversold_bounce)
  - Opening-range breakout (ORB) intraday scans

Endpoints:
  GET  /api/scanner/universe     Nifty 50 universe list
  POST /api/scanner/daily        Pre-market daily setups
  POST /api/scanner/orb          Intraday ORB breakouts
"""

from __future__ import annotations

import datetime
import json
import os
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from core import upstox_data
from core.cache import Cache, cached, record_db_query, record_db_result_bytes
from core.data_fetcher import NIFTY50_SYMBOLS, ALL_SYMBOLS
from core.intraday.daily_setups import (
    DEFAULT_MIN_VOLUME,
    DEFAULT_PRICE_FLOOR,
    LABEL,
    MIN_DAILY_BARS,
    SETUPS,
    find_setups,
    rsi,
)
from core.trader_core import (
    IST,
    get_default_calendar,
    is_trading_day,
)
from core.auth import verify_api_key

router = APIRouter(prefix="/api/scanner", tags=["scanner"])

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
SCANS_FILE = os.path.join(DATA_DIR, "scanner_scans.json")

MIN_RANGE_RATIO = 0.003
MAX_RANGE_RATIO = 0.030

OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
BAR_MIN = 5

# Conservation mode
_CONSERVATION_MODE = os.getenv("CACHE_CONSERVATION_MODE", "false").lower() == "true"

# Cache instances
_universe_cache = Cache(ttl_seconds=3600, namespace="scanner-universe")  # 1 hour for static universe
_daily_scan_cache = Cache(ttl_seconds=300, namespace="scanner-daily")  # 5 min for daily scans
_orb_scan_cache = Cache(ttl_seconds=60, namespace="scanner-orb")  # 1 min for intraday ORB


class ScannerError(Exception):
    pass


class DailyScanRequest(BaseModel):
    symbols: Optional[list[str]] = None
    min_price: float = DEFAULT_PRICE_FLOOR
    min_volume: int = DEFAULT_MIN_VOLUME
    limit: Optional[int] = None


class OrbScanRequest(BaseModel):
    symbols: Optional[list[str]] = None
    or_minutes: int = 15
    min_price: float = DEFAULT_PRICE_FLOOR
    min_volume: int = 0
    min_range_ratio: float = MIN_RANGE_RATIO
    max_range_ratio: float = MAX_RANGE_RATIO
    max_confirm: int = 200
    at: Optional[str] = None  # HH:MM IST cutoff
    until: Optional[str] = None  # HH:MM IST no entries after


def _save_scan(doc: dict) -> None:
    from core.state_store import save_state
    save_state("scanner_scans", doc, cache_path=SCANS_FILE)


def _universe_key(full: bool) -> str:
    return f"universe:full={full}"


@cached(_universe_cache)
def _scanner_universe_cached(full: bool):
    """Return the scan universe."""
    from core.data_fetcher import ALL_SYMBOLS, SECTOR_MAP
    if full:
        from core import upstox_data
        instruments = upstox_data.ensure_instruments()
        universe = []
        for clean, entry in sorted(instruments.items()):
            universe.append({
                "symbol": "%s.NS" % clean,
                "name": entry.get("short_name") or entry.get("name") or clean,
                "sector": "Unknown",
            })
        payload = {"count": len(universe), "universe": universe, "full": True}
        record_db_query("scanner_universe_full", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
        return payload
    universe = []
    for sym in ALL_SYMBOLS:
        name = sym.replace(".NS", "")
        universe.append({
            "symbol": sym,
            "name": name,
            "sector": SECTOR_MAP.get(sym, "Unknown"),
        })
    payload = {"count": len(universe), "universe": universe, "full": False}
    record_db_query("scanner_universe", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
    return payload


@router.get("/universe")
def scanner_universe(full: bool = False, auth: bool = Depends(verify_api_key)):
    """Return the scan universe.

    Default: the curated ALL_SYMBOLS list. ``full=true`` returns every
    NSE equity instrument Upstox provides (slower scans, use with care).
    """
    if _CONSERVATION_MODE:
        return _scanner_universe_cached.__wrapped__(full)  # type: ignore[attr-defined]
    return _scanner_universe_cached(full)


def _daily_scan_key(req: DailyScanRequest) -> str:
    symbols = req.symbols or ALL_SYMBOLS
    if req.limit:
        symbols = symbols[:req.limit]
    sym_hash = hash(tuple(sorted(symbols))) if symbols else "all"
    return f"daily:min_price={req.min_price}:min_volume={req.min_volume}:limit={req.limit or 'none'}:syms={sym_hash}"


@cached(_daily_scan_cache)
def _scanner_daily_cached(req: DailyScanRequest):
    """Pre-market daily setups scan across Nifty 50 (daily closes)."""
    now = datetime.datetime.now(IST)
    cal = get_default_calendar()
    if not cal.is_trading_day(now.date()):
        raise ScannerError("Market is closed today (%s). Daily scan runs on trading days." % now.date())

    symbols = req.symbols or ALL_SYMBOLS
    if req.limit:
        symbols = symbols[:req.limit]

    hits = []
    counts = {"requested": len(symbols), "fetched": 0, "illiquid": 0, "short": 0, "scanned": 0, "hits": 0}
    pre_open = now.time() < OPEN

    for sym in symbols:
        clean = sym.replace(".NS", "")
        df = upstox_data.get_stock_data(sym, period="1y", interval="1d")
        counts["fetched"] += 1
        if df is None or df.empty or len(df) < MIN_DAILY_BARS:
            counts["short"] += 1
            continue

        closes = [float(x) for x in df["Close"].tolist()]
        highs = [float(x) for x in df["High"].tolist()]
        lows = [float(x) for x in df["Low"].tolist()]
        dates = df.index.tolist()

        last_close = closes[-1]
        last_date = dates[-1]
        if hasattr(last_date, "strftime"):
            last_date_str = last_date.strftime("%Y-%m-%d")
        else:
            last_date_str = str(last_date)[:10]

        info = upstox_data.get_quote(sym)
        price = info.get("price") if info else None
        if price is None:
            price = last_close
        volume = info.get("volume") if info else 0
        if price is None or price < req.min_price:
            counts["illiquid"] += 1
            continue
        if req.min_volume > 0 and not pre_open and (volume is None or volume < req.min_volume):
            counts["illiquid"] += 1
            continue

        counts["scanned"] += 1
        tags, nums = find_setups(closes)
        if tags:
            hits.append({
                "symbol": sym,
                "setups": tags,
                "price": round(last_close, 2),
                "close_date": last_date_str,
                "rsi": round(nums["rsi"], 1) if nums["rsi"] is not None else None,
                "volume": int(volume) if volume else None,
                "high20": round(nums["high20"], 2),
                "ma20": round(nums["ma20"], 2),
            })

    hits.sort(key=lambda h: (-(h["price"] * (h["volume"] or 0)), h["symbol"]))
    counts["hits"] = len(hits)

    doc = {
        "created_by": "trader-scanner",
        "created_at": now.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "mode": "daily",
        "as_of": last_date_str if hits else None,
        "universe": len(symbols),
        "scanned": counts["scanned"],
        "failed": counts["requested"] - counts["fetched"],
        "source": "upstox",
        "filters": {"min_price": req.min_price, "min_volume": req.min_volume},
        "note": "A scan is a list of charts that match a rule, not a list of stocks to buy.",
        "hits": hits,
        "counts": counts,
    }
    record_db_query("scanner_daily", result_bytes=len(json.dumps(doc, separators=(",", ":"))))
    return doc


@router.post("/daily")
def scanner_daily(req: DailyScanRequest, auth: bool = Depends(verify_api_key)):
    """Pre-market daily setups scan across Nifty 50 (daily closes)."""
    try:
        if _CONSERVATION_MODE:
            return _scanner_daily_cached.__wrapped__(req)  # type: ignore[attr-defined]
        return _scanner_daily_cached(req)
    except ScannerError as se:
        raise HTTPException(status_code=400, detail=str(se))


def _orb_scan_key(req: OrbScanRequest) -> str:
    symbols = req.symbols or ALL_SYMBOLS
    if req.max_confirm:
        symbols = symbols[:req.max_confirm]
    sym_hash = hash(tuple(sorted(symbols))) if symbols else "all"
    return (f"orb:or_minutes={req.or_minutes}:min_price={req.min_price}:min_volume={req.min_volume}:"
            f"min_range_ratio={req.min_range_ratio}:max_range_ratio={req.max_range_ratio}:"
            f"max_confirm={req.max_confirm}:at={req.at or 'none'}:until={req.until or 'none'}:syms={sym_hash}")


@cached(_orb_scan_cache)
def _scanner_orb_cached(req: OrbScanRequest):
    """Intraday opening-range breakout (ORB) scan across Nifty 50."""
    now = datetime.datetime.now(IST)
    cal = get_default_calendar()
    if not cal.is_trading_day(now.date()):
        raise ScannerError("Market is closed today. ORB scan runs on trading days.")

    # Parse cutoff time
    cutoff = now
    if req.at:
        try:
            hh, mm = req.at.split(":")
            cutoff = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        except ValueError:
            raise ScannerError("--at wants an IST time like 10:15")
    if req.until:
        try:
            uh, um = req.until.split(":")
            until_t = datetime.time(int(uh), int(um))
            if cutoff.time() > until_t:
                raise ScannerError("It is %s IST, after %s: no new entries." % (cutoff.strftime("%H:%M"), req.until))
        except ValueError:
            raise ScannerError("--until wants an IST time like 15:00")

    day = now.date()
    or_end = datetime.datetime.combine(day, OPEN, tzinfo=IST) + datetime.timedelta(minutes=req.or_minutes)
    first_close = or_end + datetime.timedelta(minutes=BAR_MIN)

    if cutoff < first_close:
        raise ScannerError(
            "It is %s IST: the %d-minute opening range runs 09:15 to %s and the first bar after it closes at %s."
            % (cutoff.strftime("%H:%M"), req.or_minutes, or_end.strftime("%H:%M"), first_close.strftime("%H:%M"))
        )

    n_range = req.or_minutes // BAR_MIN
    symbols = req.symbols or ALL_SYMBOLS
    if req.max_confirm:
        symbols = symbols[:req.max_confirm]

    hits = []
    counts = {"requested": len(symbols), "fetched": 0, "usable": 0, "illiquid": 0, "scanned": 0,
              "candidates": 0, "confirmed": 0, "hits": 0}

    for sym in symbols:
        counts["fetched"] += 1
        df = upstox_data.get_stock_data(sym, period="1d", interval="5m")
        if df is None or df.empty:
            continue

        # Filter to today's session bars
        today_bars = []
        for idx, row in df.iterrows():
            ts = idx
            if hasattr(ts, "strftime"):
                ts_str = ts.strftime("%Y-%m-%d %H:%M")
            else:
                ts_str = str(ts)[:16]
            if not ts_str.startswith(day.isoformat()):
                continue
            try:
                bar_dt = datetime.datetime.strptime(ts_str, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
            except ValueError:
                continue
            if bar_dt.time() < OPEN or bar_dt.time() >= CLOSE:
                continue
            today_bars.append({
                "start": bar_dt,
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": int(row["Volume"]) if "Volume" in row and row["Volume"] is not None else 0,
                "slot": int((bar_dt - datetime.datetime.combine(day, OPEN, tzinfo=IST)).total_seconds() // (BAR_MIN * 60)),
            })

        if not today_bars:
            continue
        counts["usable"] += 1

        # Check range completeness
        range_bars = [b for b in today_bars if b["slot"] < n_range]
        if len(range_bars) < n_range:
            continue

        # Last price / volume filter
        last_bar = today_bars[-1]
        info = upstox_data.get_quote(sym)
        price = info.get("price") if info else last_bar["close"]
        volume = sum(b["volume"] for b in today_bars)
        if price is None or price < req.min_price:
            counts["illiquid"] += 1
            continue
        if req.min_volume > 0 and volume < req.min_volume:
            counts["illiquid"] += 1
            continue

        counts["scanned"] += 1

        # ORB candidate: range high/low filters
        rng = range_bars
        oh = max(b["high"] for b in rng)
        ol = min(b["low"] for b in rng)
        if ol <= 0 or oh < req.min_price:
            continue
        ratio = (oh - ol) / ol
        if not (req.min_range_ratio <= ratio <= req.max_range_ratio):
            continue
        counts["candidates"] += 1

        # Find first bar after range closing strictly above range high
        hit = None
        for b in today_bars:
            if b["slot"] < n_range:
                continue
            if b["close"] > oh:
                closes_at = b["start"] + datetime.timedelta(minutes=BAR_MIN)
                hit = {
                    "symbol": sym,
                    "setups": ["orb"],
                    "price": round(b["close"], 2),
                    "at": closes_at.strftime("%I:%M %p"),
                    "bar_start": b["start"].strftime("%H:%M"),
                    "bar_index": b["slot"],
                    "or_high": round(oh, 2),
                    "or_low": round(ol, 2),
                    "range_size": round(oh - ol, 2),
                    "range_ratio_pct": round(ratio * 100, 2),
                    "pct_over": round((b["close"] / oh - 1) * 100, 2),
                }
                break

        if hit:
            hits.append(hit)
            counts["confirmed"] += 1

    hits.sort(key=lambda x: x["bar_start"])
    counts["hits"] = len(hits)

    doc = {
        "created_by": "trader-scanner",
        "created_at": now.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "mode": "orb",
        "as_of": "%s %s IST" % (day.isoformat(), cutoff.strftime("%H:%M")),
        "universe": len(symbols),
        "scanned": counts["scanned"],
        "failed": counts["requested"] - counts["fetched"],
        "source": "upstox",
        "or_minutes": req.or_minutes,
        "interval": "5m",
        "filters": {
            "min_price": req.min_price,
            "min_volume": req.min_volume,
            "min_range_ratio": req.min_range_ratio,
            "max_range_ratio": req.max_range_ratio,
        },
        "note": "A scan is a list of charts that match a rule, not a list of stocks to buy.",
        "hits": hits,
        "counts": counts,
    }
    record_db_query("scanner_orb", result_bytes=len(json.dumps(doc, separators=(",", ":"))))
    return doc


@router.post("/orb")
def scanner_orb(req: OrbScanRequest, auth: bool = Depends(verify_api_key)):
    """Intraday opening-range breakout (ORB) scan across Nifty 50."""
    try:
        if _CONSERVATION_MODE:
            return _scanner_orb_cached.__wrapped__(req)  # type: ignore[attr-defined]
        return _scanner_orb_cached(req)
    except ScannerError as se:
        raise HTTPException(status_code=400, detail=str(se))
