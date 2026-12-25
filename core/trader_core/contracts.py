"""Shared normalized market data contracts for quotes, bars, and freshness.

Unifies ``core/trader_core``, ``core/upstox/stream.py``, chart/history endpoints,
and execution/experiment pipelines on a single IST-aware representation with
strict validation and the no-Yahoo execution data rule.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .calendar import IST
from .providers.base import ProviderPolicyError

ALLOWED_FRESHNESS = ("live", "delayed", "partial", "closed", "unavailable", "stale")
ALLOWED_PROVIDERS = ("upstox",)


class MarketDataValidationError(ValueError):
    """Raised when a quote or bar violates contract integrity invariants."""


def normalize_symbol(symbol: str) -> str:
    """Return a stable canonical uppercase symbol without exchange suffixes."""
    if not symbol or not isinstance(symbol, str):
        raise MarketDataValidationError("Symbol must be a non-empty string")
    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    if not clean:
        raise MarketDataValidationError("Symbol must be a non-empty string")
    return clean


def ensure_ist(dt: Optional[datetime], *, default_now: Optional[datetime] = None) -> Optional[datetime]:
    """Normalize a datetime to timezone-aware IST."""
    if dt is None:
        return default_now.astimezone(IST) if default_now is not None else None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def assert_authorized_provider(provider: str) -> str:
    """Enforce the no-Yahoo execution data rule across normalized contracts."""
    clean = (provider or "").strip().lower()
    if clean == "yahoo":
        raise ProviderPolicyError(
            "INV-07 / THR-02: Yahoo Finance is prohibited for normalized market data."
        )
    if clean not in ALLOWED_PROVIDERS:
        raise ProviderPolicyError(
            f"Unsupported market data provider {provider!r}; allowed: {ALLOWED_PROVIDERS}"
        )
    return clean


def classify_freshness(
    exchange_timestamp: Optional[datetime],
    now: datetime,
    *,
    market_open: bool = True,
    is_partial: bool = False,
    max_live_age_seconds: int = 90,
    max_delayed_age_seconds: int = 300,
) -> str:
    """Classify quote/bar freshness for execution gating and UI badges."""
    if not market_open:
        return "closed"
    if exchange_timestamp is None:
        return "unavailable"
    now_ist = ensure_ist(now)
    ex_ist = ensure_ist(exchange_timestamp)
    age = (now_ist - ex_ist).total_seconds()
    if age < -5:
        return "stale"
    if is_partial:
        return "partial"
    if age <= max_live_age_seconds:
        return "live"
    if age <= max_delayed_age_seconds:
        return "delayed"
    return "stale"


@dataclass(frozen=True)
class NormalizedQuote:
    symbol: str
    last_price: float
    volume: int
    exchange_timestamp: Optional[str]
    received_timestamp: str
    freshness: str
    provider: str = "upstox"
    exchange: str = "NSE"
    instrument_key: Optional[str] = None
    vwap: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class NormalizedBar:
    symbol: str
    interval: str
    bar_time: str
    received_timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    is_complete: bool = True
    quality: str = "live"
    provider: str = "upstox"
    exchange: str = "NSE"
    instrument_key: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_quote_dict(
    symbol: str,
    raw_quote: Dict[str, Any],
    *,
    provider: str = "upstox",
    exchange: str = "NSE",
    instrument_key: Optional[str] = None,
    now: Optional[datetime] = None,
    market_open: bool = True,
) -> NormalizedQuote:
    """Bridge legacy quote dicts (e.g., UpstoxMarketEngine) to NormalizedQuote."""
    prov = assert_authorized_provider(provider)
    clean_sym = normalize_symbol(symbol)
    now_ist = ensure_ist(now) or datetime.now(IST)

    price = float(raw_quote.get("last_price") or raw_quote.get("ltp") or raw_quote.get("price") or 0.0)
    if not math.isfinite(price) or price <= 0:
        raise MarketDataValidationError(f"Invalid quote price for {clean_sym}: {price}")

    vol = max(0, int(raw_quote.get("volume") or 0))
    vwap_raw = raw_quote.get("vwap")
    vwap = float(vwap_raw) if vwap_raw is not None and math.isfinite(float(vwap_raw)) else None

    ex_dt: Optional[datetime] = None
    ts_raw = raw_quote.get("last_trade_time") or raw_quote.get("timestamp")
    if isinstance(ts_raw, datetime):
        ex_dt = ensure_ist(ts_raw)
    elif isinstance(ts_raw, (int, float)) and ts_raw > 0:
        scale = 1000.0 if ts_raw > 1e12 else 1.0
        ex_dt = datetime.fromtimestamp(ts_raw / scale, tz=IST)
    elif isinstance(ts_raw, str) and ts_raw.strip():
        try:
            ex_dt = ensure_ist(datetime.fromisoformat(ts_raw.replace("Z", "+00:00")))
        except ValueError:
            ex_dt = None

    freshness = classify_freshness(ex_dt, now_ist, market_open=market_open)
    return NormalizedQuote(
        symbol=clean_sym,
        last_price=price,
        volume=vol,
        exchange_timestamp=ex_dt.isoformat() if ex_dt else None,
        received_timestamp=now_ist.isoformat(),
        freshness=freshness,
        provider=prov,
        exchange=exchange,
        instrument_key=instrument_key or raw_quote.get("instrument_key"),
        vwap=vwap,
    )


def validate_bar_sequence(
    bars: List[Dict[str, Any]],
    *,
    now: Optional[datetime] = None,
    max_future_skew_seconds: int = 5,
    max_stale_age_seconds: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Validate and filter a sequence of OHLCV bars.

    Rejects:
    - future bars (beyond ``max_future_skew_seconds``)
    - stale bars (when ``max_stale_age_seconds`` is specified)
    - out-of-order bars
    - duplicate timestamps
    - invalid OHLC bounds or negative volume
    """
    now_ist = ensure_ist(now) if now is not None else None
    accepted: List[Dict[str, Any]] = []
    rejected: List[str] = []
    prev_dt: Optional[datetime] = None

    for bar in bars:
        ts_raw = bar.get("bar_time") or bar.get("timestamp") or bar.get("time")
        try:
            if isinstance(ts_raw, datetime):
                dt = ensure_ist(ts_raw)
            else:
                dt = ensure_ist(datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00")))
            o = float(bar["open"])
            h = float(bar["high"])
            low = float(bar["low"])
            c = float(bar["close"])
            v = float(bar.get("volume", 0.0))
        except (KeyError, TypeError, ValueError):
            rejected.append("invalid_bar_fields")
            continue

        if not all(math.isfinite(x) for x in (o, h, low, c, v)) or v < 0:
            rejected.append("invalid_ohlcv_values")
            continue
        if h < low or h < o or h < c or low > o or low > c:
            rejected.append("invalid_ohlc_bounds")
            continue
        if now_ist is not None and dt > now_ist + timedelta(seconds=max_future_skew_seconds):
            rejected.append("future_bar")
            continue
        if (
            now_ist is not None
            and max_stale_age_seconds is not None
            and (now_ist - dt).total_seconds() > max_stale_age_seconds
        ):
            rejected.append("stale_bar")
            continue
        if prev_dt is not None:
            if dt == prev_dt:
                rejected.append("duplicate_bar")
                continue
            if dt < prev_dt:
                rejected.append("out_of_order_bar")
                continue

        prev_dt = dt
        accepted.append(bar)

    return accepted, rejected
