"""Twelve Data client for international spot metals (XAU/USD)."""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import json
import os
from threading import Lock
from time import monotonic
from typing import Any, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc

BASE_URL = "https://api.twelvedata.com"
_CACHE_LOCK = Lock()
_CANDLE_CACHE: "OrderedDict[tuple, tuple[float, dict, float]]" = OrderedDict()
_PRICE_CACHE: Dict[str, tuple[float, dict]] = {}

_PRICE_TTL_SECONDS = 30.0
_CANDLE_TTL_SECONDS = 60.0
_REFRESH_COOLDOWN_SECONDS = 2.0
_MAX_CACHE_ENTRIES = 64

_ALIASES: Dict[str, str] = {
    "XAUUSD": "XAU/USD",
    "XAU/USD": "XAU/USD",
    "XAU": "XAU/USD",
    "GOLDUSD": "XAU/USD",
    "GOLD/USD": "XAU/USD",
}

_INTERVAL_MAP: Dict[str, str] = {
    "1m": "1min",
    "3m": "5min",  # Twelve Data has no native 3min; map cleanly to 5min
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "1h",
    "2h": "2h",
    "4h": "4h",
    "1d": "1day",
    "1D": "1day",
    "1wk": "1week",
    "1W": "1week",
    "1mo": "1month",
}

_SEARCH_ENTRY = {
    "symbol": "XAUUSD",
    "name": "Gold Spot / US Dollar",
    "exchange": "SPOT",
    "sector": "Precious Metals",
}


class TwelveDataError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def get_api_key() -> Optional[str]:
    key = os.getenv("TWELVEDATA_API_KEY", "").strip()
    return key or None


def normalize_symbol(symbol: str) -> Optional[str]:
    cleaned = str(symbol or "").strip().upper().replace(" ", "")
    return _ALIASES.get(cleaned)


def is_twelvedata_symbol(symbol: str) -> bool:
    return normalize_symbol(symbol) is not None


def search_symbol(query: str) -> List[Dict[str, str]]:
    q = str(query or "").strip().lower()
    if not q:
        return []
    tokens = ("xau", "xauusd", "xau/usd", "gold", "spot")
    if any(q in tok or tok in q for tok in tokens):
        return [dict(_SEARCH_ENTRY)]
    return []


def _get_json(path: str, params: Dict[str, Any], timeout: int = 10) -> Dict[str, Any]:
    api_key = get_api_key()
    if not api_key:
        raise TwelveDataError("TWELVEDATA_API_KEY is not configured.", status_code=503)

    query = urlencode({**params, "apikey": api_key})
    url = f"{BASE_URL}{path}?{query}"
    try:
        with urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 429:
            raise TwelveDataError("Twelve Data rate limit reached.", status_code=429) from exc
        raise TwelveDataError(f"Twelve Data request failed (HTTP {exc.code}).", status_code=502) from exc
    except (OSError, URLError, ValueError) as exc:
        raise TwelveDataError("Could not reach Twelve Data.", status_code=502) from exc

    if isinstance(payload, dict) and payload.get("status") == "error":
        code = int(payload.get("code") or 502)
        msg = str(payload.get("message") or "Twelve Data returned an error.")
        status_code = 429 if code == 429 else (503 if code in (401, 403) else 502)
        raise TwelveDataError(msg, status_code=status_code)
    return payload


def _parse_dt(raw: str) -> datetime:
    text = str(raw).strip()
    if len(text) == 10:  # YYYY-MM-DD
        dt = datetime.fromisoformat(f"{text}T00:00:00+00:00")
    else:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(IST)


def get_spot_price(symbol: str = "XAU/USD") -> Optional[Dict[str, Any]]:
    canonical = normalize_symbol(symbol)
    if not canonical or not get_api_key():
        return None

    now = monotonic()
    with _CACHE_LOCK:
        cached = _PRICE_CACHE.get(canonical)
        if cached and cached[0] > now:
            return dict(cached[1])

    try:
        payload = _get_json("/price", {"symbol": canonical}, timeout=8)
        price = float(payload["price"])
    except (TwelveDataError, KeyError, TypeError, ValueError):
        return None

    result = {
        "symbol": "XAUUSD",
        "pair": canonical,
        "name": "Gold Spot / US Dollar",
        "exchange": "SPOT",
        "currency": "USD",
        "price": round(price, 2),
        "ltp": round(price, 2),
        "source": "twelvedata",
        "updatedAt": datetime.now(UTC).isoformat(),
    }
    with _CACHE_LOCK:
        _PRICE_CACHE[canonical] = (monotonic() + _PRICE_TTL_SECONDS, result)
    return dict(result)


def get_candles(
    symbol: str,
    resolution: str = "15m",
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    limit: int = 500,
    *,
    refresh: bool = False,
) -> Dict[str, Any]:
    canonical = normalize_symbol(symbol)
    if not canonical:
        raise TwelveDataError(f"Unsupported Twelve Data symbol: {symbol}", status_code=404)

    interval = _INTERVAL_MAP.get(resolution)
    if not interval:
        raise TwelveDataError(f"Unsupported resolution: {resolution}", status_code=422)

    bounded_limit = max(1, min(int(limit or 500), 5000))
    start_ist = start.astimezone(IST) if start else None
    end_ist = end.astimezone(IST) if end else None
    cache_key = (canonical, interval, start_ist.date().isoformat() if start_ist else None,
                 end_ist.date().isoformat() if end_ist else None, bounded_limit)

    with _CACHE_LOCK:
        now = monotonic()
        request_started = now
        cached = _CANDLE_CACHE.get(cache_key)
        if cached and cached[0] > now and (not refresh or now - cached[2] < _REFRESH_COOLDOWN_SECONDS):
            _CANDLE_CACHE.move_to_end(cache_key)
            return dict(cached[1])

    params: Dict[str, Any] = {
        "symbol": canonical,
        "interval": interval,
        "outputsize": bounded_limit,
        "timezone": "UTC",
        "order": "ASC",
    }
    if start_ist:
        params["start_date"] = start_ist.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
    if end_ist:
        params["end_date"] = end_ist.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")

    payload = _get_json("/time_series", params, timeout=12)
    raw_values = payload.get("values") or []

    candles: List[Dict[str, Any]] = []
    for row in raw_values:
        try:
            dt = _parse_dt(row["datetime"])
            if start_ist and dt < start_ist:
                continue
            if end_ist and dt >= end_ist:
                continue
            candles.append({
                "time": dt.isoformat(),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": int(float(row.get("volume") or 0)),
            })
        except (KeyError, TypeError, ValueError):
            continue

    candles.sort(key=lambda item: item["time"])
    if len(candles) > bounded_limit:
        candles = candles[-bounded_limit:]

    result: Dict[str, Any] = {
        "symbol": "XAUUSD",
        "exchange": "SPOT",
        "resolution": resolution,
        "timezone": IST.key,
        "data_as_of": candles[-1]["time"] if candles else None,
        "next_to": None,
        "candles": candles,
    }

    with _CACHE_LOCK:
        cached = _CANDLE_CACHE.get(cache_key)
        if cached and cached[2] > request_started:
            return dict(cached[1])
        _CANDLE_CACHE[cache_key] = (monotonic() + _CANDLE_TTL_SECONDS, result, request_started)
        _CANDLE_CACHE.move_to_end(cache_key)
        if len(_CANDLE_CACHE) > _MAX_CACHE_ENTRIES:
            _CANDLE_CACHE.popitem(last=False)

    return dict(result)


def get_dataframe(symbol: str, period: str = "6mo", interval: str = "1d") -> Optional[pd.DataFrame]:
    """Return a pandas DataFrame matching upstox_data.get_stock_data shape."""
    output_sizes = {
        "1d": 120,
        "5d": 250,
        "1mo": 300,
        "3mo": 400,
        "6mo": 500,
        "1y": 500,
        "2y": 600,
        "5y": 1000,
    }
    limit = output_sizes.get(period, 250)
    try:
        res = get_candles(symbol, resolution=interval, limit=limit)
    except TwelveDataError:
        return None
    rows = res.get("candles") or []
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["time"])
    df = df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})
    return df[["Open", "High", "Low", "Close", "Volume"]]
