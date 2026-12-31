from datetime import date, datetime
from math import isfinite
import json
import os

import httpx
from fastapi import APIRouter, HTTPException, Query

from core import upstox_data
from core.cache import Cache, cached, record_db_query, record_db_result_bytes
from core.trader_core.calendar import IST
from core.data_fetcher import ALL_SYMBOLS, SECTOR_MAP

router = APIRouter(prefix="/api/market", tags=["market"], redirect_slashes=False)

INDEX_META = {
    "^NSEI": {"name": "NIFTY 50", "exchange": "NSE"},
    "^BSESN": {"name": "SENSEX", "exchange": "BSE"},
    "^NSEBANK": {"name": "NIFTY Bank", "exchange": "NSE"},
    "^CNXIT": {"name": "NIFTY IT", "exchange": "NSE"},
    "^NSEMDCP50": {"name": "NIFTY Midcap", "exchange": "NSE"},
}

# Conservation mode: degrade to fewer reads, never stale authoritative state
_CONSERVATION_MODE = os.getenv("CACHE_CONSERVATION_MODE", "false").lower() == "true"
_QUERY_WARNING_THRESHOLD = int(os.getenv("CACHE_QUERY_WARNING_THRESHOLD", "50"))
_RESULT_BYTES_WARNING_THRESHOLD = int(os.getenv("CACHE_RESULT_BYTES_WARNING_THRESHOLD", "524288"))  # 512KB

_session_cache = Cache(ttl_seconds=300, namespace="market-sessions")
_overview_cache = Cache(ttl_seconds=30, namespace="market-overview")
_movers_cache = Cache(ttl_seconds=30, namespace="market-movers")
_pulse_cache = Cache(ttl_seconds=30, namespace="market-pulse")
_breadth_cache = Cache(ttl_seconds=30, namespace="market-breadth")


@cached(_session_cache)
def _exchange_sessions(day: date):
    client = upstox_data.get_client()
    try:
        response = httpx.get(
            f"https://api.upstox.com/v2/market/timings/{day.isoformat()}",
            headers=client._get_headers(),
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload["data"]
        if payload.get("status") != "success" or not isinstance(rows, list):
            raise ValueError("Unexpected market timings response")
        exchanges = {}
        for row in rows:
            start = datetime.fromtimestamp(row["start_time"] / 1000, IST)
            end = datetime.fromtimestamp(row["end_time"] / 1000, IST)
            if start.date() != day or end <= start:
                raise ValueError("Invalid session bounds")
            exchanges.setdefault(row["exchange"], []).append({
                "start": start.isoformat(), "end": end.isoformat(),
            })
        return exchanges
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
        raise HTTPException(503, "Exchange session schedule unavailable") from exc


@router.get("/sessions")
def market_sessions(day: date):
    return {"date": day.isoformat(), "exchanges": _exchange_sessions(day)}


def _market_overview_key() -> str:
    return "indices"


@cached(_overview_cache)
def _market_overview_cached():
    quotes = upstox_data.get_market_indices(list(INDEX_META))

    results = []
    for symbol, info in INDEX_META.items():
        quote = quotes.get(symbol)
        if not quote:
            continue
        results.append({
            "symbol": symbol,
            "name": info["name"],
            "exchange": info["exchange"],
            "price": quote.get("price", 0),
            "change": quote.get("change", 0),
            "changePercent": quote.get("changePercent", 0),
            "dayHigh": quote.get("dayHigh") or None,
            "dayLow": quote.get("dayLow") or None,
            "previousClose": quote.get("previousClose") or None
        })

    payload = {"indices": results}
    record_db_query("market_overview", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
    return payload


@router.get("")
def market_overview():
    # In conservation mode, USE cache for fewer reads (non-authoritative, safe to cache)
    if _CONSERVATION_MODE:
        return _market_overview_cached()
    return _market_overview_cached.__wrapped__()  # type: ignore[attr-defined]


@router.options("")
@router.options("/")
def market_overview_options():
    """Handle CORS preflight requests."""
    return {}


def _mover_row(quote: dict) -> dict:
    symbol = quote.get("symbol", "")
    return {
        "symbol": symbol,
        "name": symbol.replace(".NS", ""),
        "price": quote.get("price", 0),
        "changePercent": quote.get("changePercent", 0)
    }


def _top_movers_key(limit: int) -> str:
    return f"movers:limit={limit}"


@cached(_movers_cache)
def _top_movers_cached(limit: int):
    movers = upstox_data.get_top_movers(ALL_SYMBOLS, limit=limit)
    payload = {
        "gainers": [_mover_row(q) for q in movers.get("gainers", [])],
        "losers": [_mover_row(q) for q in movers.get("losers", [])]
    }
    record_db_query("top_movers", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
    return payload


@router.get("/top-movers")
def top_movers(limit: int = Query(10, ge=1, le=50)):
    """Combined endpoint for top gainers and losers - single quote fetch."""
    if _CONSERVATION_MODE:
        return _top_movers_cached(limit)
    return _top_movers_cached.__wrapped__(limit)  # type: ignore[attr-defined]


@router.get("/top-gainers")
def top_gainers():
    """Legacy endpoint - redirects to combined."""
    movers = upstox_data.get_top_movers(ALL_SYMBOLS, limit=10)
    return {"gainers": [_mover_row(q) for q in movers.get("gainers", [])]}


@router.get("/top-losers")
def top_losers():
    """Legacy endpoint - redirects to combined."""
    movers = upstox_data.get_top_movers(ALL_SYMBOLS, limit=10)
    return {"losers": [_mover_row(q) for q in movers.get("losers", [])]}


@router.get("/quotes")
def market_quotes(symbols: str = Query("", description="Comma-separated symbols")):
    """Batch quote lookup used as a REST fallback when the WebSocket is unavailable."""
    requested = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not requested:
        requested = list(INDEX_META)
    requested = requested[:200]

    quotes = upstox_data.get_quotes(requested)
    prices = {}
    for symbol, quote in quotes.items():
        prices[symbol] = {
            "price": quote.get("price", 0),
            "change": quote.get("change", 0),
            "changePercent": quote.get("changePercent", 0),
            "timestamp": quote.get("timestamp"),
            "tradeTimestamp": quote.get("tradeTimestamp"),
            "dayHigh": quote.get("dayHigh"),
            "dayLow": quote.get("dayLow"),
            "volume": quote.get("volume"),
            "vwap": quote.get("vwap"),
            "sector": SECTOR_MAP.get(symbol) or SECTOR_MAP.get(symbol + ".NS"),
        }
    return {"prices": prices, "count": len(prices)}


@cached(_pulse_cache)
def _market_pulse_cached():
    quotes = upstox_data.get_market_indices(list(INDEX_META))
    changes = []
    for symbol in INDEX_META:
        quote = quotes.get(symbol)
        if quote and "changePercent" in quote:
            changes.append(quote["changePercent"])

    avg_change = sum(changes) / len(changes) if changes else 0.0
    score = int(min(max(50 + (avg_change * 25), 0), 100))

    if score >= 65:
        label = "Bullish"
        color = "#10b981"
    elif score <= 35:
        label = "Bearish"
        color = "#ef4444"
    else:
        label = "Neutral"
        color = "#f59e0b"

    payload = {
        "score": score,
        "label": label,
        "color": color,
        "avgChange": round(avg_change, 2)
    }
    record_db_query("market_pulse", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
    return payload


@router.get("/pulse")
def market_pulse():
    if _CONSERVATION_MODE:
        return _market_pulse_cached()
    return _market_pulse_cached.__wrapped__()  # type: ignore[attr-defined]


@cached(_breadth_cache)
def _market_breadth_cached():
    symbols = [symbol for symbol in ALL_SYMBOLS if symbol.endswith(".NS")]
    quotes = upstox_data.get_quotes(symbols)
    now = datetime.now(IST)
    observations = []
    for symbol in symbols:
        quote = quotes.get(symbol, {})
        try:
            stamp = datetime.fromisoformat(quote["tradeTimestamp"])
            price = float(quote["price"])
            previous = float(quote["previousClose"])
        except (KeyError, TypeError, ValueError):
            continue
        if stamp.tzinfo is None or stamp > now or not all(isfinite(value) and value > 0 for value in (price, previous)):
            continue
        observations.append((stamp.astimezone(IST), price - previous))

    if not observations:
        payload = {"session_date": None, "as_of": None, "covered": 0, "total": len(symbols),
                "advances": None, "declines": None, "unchanged": None}
        record_db_query("market_breadth", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
        return payload

    latest = max(stamp for stamp, _ in observations)
    changes = [change for stamp, change in observations if stamp.date() == latest.date()]
    payload = {"session_date": latest.date().isoformat(), "as_of": latest.isoformat(),
            "covered": len(changes), "total": len(symbols),
            "advances": sum(change > 0 for change in changes),
            "declines": sum(change < 0 for change in changes),
            "unchanged": sum(change == 0 for change in changes)}
    record_db_query("market_breadth", result_bytes=len(json.dumps(payload, separators=(",", ":"))))
    return payload


@router.get("/breadth")
def market_breadth():
    if _CONSERVATION_MODE:
        return _market_breadth_cached()
    return _market_breadth_cached.__wrapped__()  # type: ignore[attr-defined]
