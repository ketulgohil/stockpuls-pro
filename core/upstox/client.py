import os
import json
import logging
import re
import threading
import time
import httpx
from typing import List, Dict, Optional, Any
from pathlib import Path

logger = logging.getLogger("upstox_client")

INSTRUMENTS_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "upstox_instruments.json"
FULL_INSTRUMENTS_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "upstox_instruments_full.json"

# Shared across all UpstoxClient instances so parallel callers (stream engine,
# REST endpoints, scanners) coalesce requests and honor 429 cooldowns together.
_QUOTE_CACHE_TTL = 2.0
_BACKOFF_BASE = 5.0
_BACKOFF_MAX = 60.0
_quote_cache_lock = threading.Lock()
_quote_cache: Dict[str, tuple[float, dict]] = {}
_rate_limit_until = 0.0
_rate_limit_streak = 0


def reset_quote_cache() -> None:
    """Clear the shared quote cache and 429 backoff state (used by tests)."""
    global _rate_limit_until, _rate_limit_streak
    with _quote_cache_lock:
        _quote_cache.clear()
        _rate_limit_until = 0.0
        _rate_limit_streak = 0


def get_rate_limit_wait() -> float:
    """Seconds remaining in the active Upstox 429 cooldown, or 0.0."""
    with _quote_cache_lock:
        return max(0.0, _rate_limit_until - time.monotonic())


def _cached_quotes_for_keys(key_to_orig: Dict[str, List[str]], keys: List[str]) -> Dict[str, dict]:
    quotes: Dict[str, dict] = {}
    with _quote_cache_lock:
        for key in keys:
            cached = _quote_cache.get(key)
            if not cached:
                continue
            _, quote_data = cached
            for sym in key_to_orig.get(key, ()):
                quotes[sym] = dict(quote_data, symbol=sym)
    return quotes


class UpstoxClient:
    """
    High-performance asynchronous client for Upstox API v2 / v3.
    Supports batch quote queries, real 5-level market depth,
    historical/intraday candles, and instrument key resolution.
    """
    BASE_URL = "https://api.upstox.com/v2"

    def __init__(self, token: Optional[str] = None):
        self.token = token if token is not None else os.getenv("UPSTOX_ACCESS_TOKEN", "")
        self._instruments_cache: Dict[str, Any] = {}
        self._load_instruments()

    @property
    def is_authenticated(self) -> bool:
        """Returns True if an access token is configured."""
        return bool(self.token and len(self.token.strip()) > 0)

    def _load_instruments(self):
        """Loads bundled mappings plus the full NSE equity master when present."""
        if INSTRUMENTS_FILE.exists():
            try:
                with open(INSTRUMENTS_FILE, "r") as f:
                    self._instruments_cache = json.load(f)
            except Exception:
                self._instruments_cache = {}

        if FULL_INSTRUMENTS_FILE.exists():
            try:
                with open(FULL_INSTRUMENTS_FILE, "r") as f:
                    full = json.load(f)
                for sym, entry in full.items():
                    self._instruments_cache.setdefault(sym, entry)
                    self._instruments_cache.setdefault(sym.upper(), entry)
            except Exception:
                pass

    def resolve_instrument_key(self, symbol: str) -> str:
        """
        Resolves an equity trading symbol or index to its Upstox instrument_key.
        Examples:
          'RELIANCE' -> 'NSE_EQ|INE002A01018'
          'TCS' -> 'NSE_EQ|INE467B01029'
          'NIFTY 50' -> 'NSE_INDEX|Nifty 50'
          'BANK NIFTY' -> 'NSE_INDEX|Nifty Bank'
        """
        if not symbol:
            return ""

        clean_sym = symbol.strip()
        # If already formatted with exchange/segment pipe (e.g. NSE_EQ|INE002A01018)
        if "|" in clean_sym:
            return clean_sym

        clean_sym_upper = clean_sym.upper().replace(".NS", "").replace(".BO", "").strip()

        # Check instruments cache
        if clean_sym in self._instruments_cache:
            entry = self._instruments_cache[clean_sym]
            if isinstance(entry, dict):
                return entry.get("instrument_key", f"NSE_EQ|{clean_sym_upper}")
            return str(entry)

        if clean_sym_upper in self._instruments_cache:
            entry = self._instruments_cache[clean_sym_upper]
            key = entry.get("instrument_key", f"NSE_EQ|{clean_sym_upper}") if isinstance(entry, dict) else str(entry)
            if clean_sym.upper().endswith(".BO") and key.startswith("NSE_EQ|"):
                return key.replace("NSE_EQ|", "BSE_EQ|", 1)
            return key

        # Standard indices fallbacks
        if clean_sym_upper in ("^NSEI", "NIFTY", "NIFTY 50", "NIFTY50"):
            return "NSE_INDEX|Nifty 50"
        if clean_sym_upper in ("^BSESN", "SENSEX"):
            return "BSE_INDEX|SENSEX"
        if clean_sym_upper in ("^INDIAVIX", "INDIA VIX", "INDIAVIX"):
            return "NSE_INDEX|India VIX"
        if clean_sym_upper in ("^NSEMDCP50", "^NSEMDCP100", "NIFTY MIDCAP 50", "NIFTY MIDCAP 100"):
            return "NSE_INDEX|Nifty Midcap 50"
        if clean_sym_upper in ("^NSEBANK", "BANKNIFTY", "BANK NIFTY", "NIFTY BANK"):
            return "NSE_INDEX|Nifty Bank"
        if clean_sym_upper in ("NIFTY 500", "NIFTY500"):
            return "NSE_INDEX|Nifty 500"
        if clean_sym_upper in ("^CNXIT", "NIFTY IT", "NIFTYIT"):
            return "NSE_INDEX|Nifty IT"
        if clean_sym_upper in ("NIFTY AUTO", "NIFTYAUTO"):
            return "NSE_INDEX|Nifty Auto"

        return f"NSE_EQ|{clean_sym_upper}"

    def get_instrument_info(self, symbol: str) -> Optional[dict]:
        """Returns metadata info for symbol if available in instruments cache."""
        clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        entry = self._instruments_cache.get(clean_sym)
        if isinstance(entry, dict):
            return entry
        elif isinstance(entry, str):
            return {"instrument_key": entry, "symbol": clean_sym}
        return None

    def _get_headers(self) -> dict:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}" if self.token else ""
        }

    async def get_quotes(self, symbols: List[str]) -> Dict[str, dict]:
        """
        Fetches real-time market quotes in batch for up to 500 symbols.
        Returns parsed quotes mapped by symbol.
        """
        global _rate_limit_until, _rate_limit_streak
        if not symbols:
            return {}

        key_to_orig: Dict[str, List[str]] = {}
        clean_to_orig: Dict[tuple[str, str], List[str]] = {}
        instrument_keys: List[str] = []

        for s in symbols:
            key = self.resolve_instrument_key(s)
            # The resolver falls back to a ticker-shaped key for unknown equities.
            # Upstox requires an ISIN for these segments and can reject the whole batch.
            if key.startswith(("NSE_EQ|", "BSE_EQ|")) and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", key.split("|", 1)[1]):
                continue
            if not key:
                continue
            clean_s = s.upper().replace(".NS", "").replace(".BO", "").strip()

            if key not in instrument_keys:
                instrument_keys.append(key)

            key_to_orig.setdefault(key, []).append(s)
            key_to_orig.setdefault(key.replace("|", ":"), []).append(s)
            clean_to_orig.setdefault((key.split("|", 1)[0], clean_s), []).append(s)

        if not instrument_keys:
            return {}

        now = time.monotonic()
        fresh_quotes: Dict[str, dict] = {}
        stale_keys: List[str] = []
        with _quote_cache_lock:
            for key in instrument_keys:
                cached = _quote_cache.get(key)
                if cached and (now - cached[0]) < _QUOTE_CACHE_TTL:
                    _, quote_data = cached
                    for sym in key_to_orig.get(key, ()):
                        fresh_quotes[sym] = dict(quote_data, symbol=sym)
                else:
                    stale_keys.append(key)
            in_cooldown = now < _rate_limit_until
            cooldown_wait = max(0.0, _rate_limit_until - now)

        if not stale_keys:
            return fresh_quotes

        if in_cooldown:
            logger.debug(
                "Upstox quote fetch skipped during 429 cooldown (%.1fs remaining); serving %d cached keys",
                cooldown_wait,
                len(instrument_keys) - len(stale_keys),
            )
            fallback = _cached_quotes_for_keys(key_to_orig, stale_keys)
            fallback.update(fresh_quotes)
            return fallback

        params = {"instrument_key": ",".join(stale_keys)}
        headers = self._get_headers()

        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                resp = await client.get(f"{self.BASE_URL}/market-quote/quotes", params=params, headers=headers)
                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After", "").strip()
                    with _quote_cache_lock:
                        try:
                            delay = float(retry_after) if retry_after else 0.0
                        except ValueError:
                            delay = 0.0
                        if delay <= 0:
                            delay = min(_BACKOFF_BASE * (2 ** _rate_limit_streak), _BACKOFF_MAX)
                        _rate_limit_streak = min(_rate_limit_streak + 1, 6)
                        _rate_limit_until = time.monotonic() + delay
                    logger.warning(
                        "Upstox quote API returned HTTP 429; backing off for %.1fs (%s)",
                        delay,
                        resp.text[:200],
                    )
                    fallback = _cached_quotes_for_keys(key_to_orig, stale_keys)
                    fallback.update(fresh_quotes)
                    return fallback
                if resp.status_code != 200:
                    logger.warning(
                        "Upstox quote API returned HTTP %s: %s",
                        resp.status_code,
                        resp.text[:200],
                    )
                    fallback = _cached_quotes_for_keys(key_to_orig, stale_keys)
                    fallback.update(fresh_quotes)
                    return fallback
                payload = resp.json()
            except Exception as exc:
                logger.warning("Upstox quote API request failed: %s", exc)
                fallback = _cached_quotes_for_keys(key_to_orig, stale_keys)
                fallback.update(fresh_quotes)
                return fallback

        fetched_at = time.monotonic()
        with _quote_cache_lock:
            _rate_limit_streak = 0
            _rate_limit_until = 0.0

        raw_data = payload.get("data", {})
        quotes: Dict[str, dict] = dict(fresh_quotes)

        for raw_key, item in raw_data.items():
            sym_part = raw_key.split(":")[-1] if ":" in raw_key else raw_key
            sym_part_upper = sym_part.upper()

            # Find matching original symbol(s)
            matched_syms = set()
            if raw_key in key_to_orig:
                matched_syms.update(key_to_orig[raw_key])
            matched_syms.update(key_to_orig.get(item.get("instrument_token"), ()))
            alt_key = raw_key.replace(":", "|")
            if alt_key in key_to_orig:
                matched_syms.update(key_to_orig[alt_key])
            if not matched_syms:
                segment = alt_key.split("|", 1)[0]
                matched_syms.update(clean_to_orig.get((segment, sym_part_upper), ()))

            # If no direct match found, fallback to sym_part
            if not matched_syms:
                matched_syms = {sym_part}

            ohlc = item.get("ohlc", {}) or {}
            depth = item.get("depth", {}) or {}
            last_price = float(item.get("last_price", 0.0) or 0.0)
            vwap = float(item.get("average_price", 0.0) or item.get("vwap", 0.0) or last_price)
            net_change = float(item.get("net_change", 0.0) or 0.0)
            # Upstox `ohlc.close` is the latest traded close; derive the
            # previous close from net_change so change % is correct.
            close = float(ohlc.get("close", 0.0) or last_price)
            if net_change:
                close = last_price - net_change
            change_pct = round((net_change / close * 100), 2) if close > 0 else 0.0

            buy_depth = depth.get("buy", [])
            sell_depth = depth.get("sell", [])
            best_bid = float(buy_depth[0].get("price", 0.0) or 0.0) if buy_depth else 0.0
            best_ask = float(sell_depth[0].get("price", 0.0) or 0.0) if sell_depth else 0.0
            tot_buy = float(item.get("total_buy_quantity", sum(b.get("quantity", 0) for b in buy_depth)) or 0.0)
            tot_sell = float(item.get("total_sell_quantity", sum(s.get("quantity", 0) for s in sell_depth)) or 0.0)

            quote_data = {
                "symbol": sym_part,
                "instrument_key": item.get("instrument_token", raw_key),
                "last_price": last_price,
                "bid": best_bid if best_bid > 0 else None,
                "ask": best_ask if best_ask > 0 else None,
                "vwap": vwap,
                "open": float(ohlc.get("open", 0.0) or 0.0),
                "high": float(ohlc.get("high", 0.0) or 0.0),
                "low": float(ohlc.get("low", 0.0) or 0.0),
                "close": close,
                "volume": int(item.get("volume", 0) or 0),
                "net_change": net_change,
                "change_percent": change_pct,
                "lower_circuit": float(item.get("lower_circuit_limit", 0.0) or 0.0),
                "upper_circuit": float(item.get("upper_circuit_limit", 0.0) or 0.0),
                "timestamp": item.get("timestamp", ""),
                "last_trade_time": item.get("last_trade_time"),
                "depth": {
                    "buy": buy_depth,
                    "sell": sell_depth,
                    "total_buy_qty": tot_buy,
                    "total_sell_qty": tot_sell
                }
            }

            cache_key = item.get("instrument_token") or alt_key
            with _quote_cache_lock:
                _quote_cache[cache_key] = (fetched_at, quote_data)
                if alt_key != cache_key:
                    _quote_cache[alt_key] = (fetched_at, quote_data)

            for sym in matched_syms:
                quotes[sym] = dict(quote_data, symbol=sym)

        return quotes

    async def get_candles(
        self,
        symbol: str,
        interval: str = "5minute",
        to_date: Optional[str] = None,
        from_date: Optional[str] = None,
    ) -> List[dict]:
        """
        Retrieves historical or intraday candlesticks.
        Interval options: '1minute', '5minute', '15minute', '30minute', 'day' (or '1m', '5m', '15m', '30m', '1d').
        Returns list of dicts in chronological order:
        [{'timestamp': ..., 'open': ..., 'high': ..., 'low': ..., 'close': ..., 'volume': ..., 'oi': ...}]
        """
        instrument_key = self.resolve_instrument_key(symbol)
        headers = self._get_headers()

        interval_map = {
            "1m": "1minute",
            "5m": "5minute",
            "15m": "15minute",
            "30m": "30minute",
            "1d": "day",
            "D": "day"
        }
        normalized_interval = interval_map.get(interval, interval)

        if to_date and from_date:
            url = f"{self.BASE_URL}/historical-candle/{instrument_key}/{normalized_interval}/{to_date}/{from_date}"
        elif to_date:
            url = f"{self.BASE_URL}/historical-candle/{instrument_key}/{normalized_interval}/{to_date}"
        else:
            url = f"{self.BASE_URL}/historical-candle/intraday/{instrument_key}/{normalized_interval}"

        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                resp = await client.get(url, headers=headers)
                if resp.status_code != 200:
                    return []
                payload = resp.json()
            except Exception:
                return []

        candles_raw = payload.get("data", {}).get("candles", [])
        parsed_candles = []
        for c in candles_raw:
            if len(c) >= 6:
                parsed_candles.append({
                    "timestamp": c[0],
                    "open": float(c[1]),
                    "high": float(c[2]),
                    "low": float(c[3]),
                    "close": float(c[4]),
                    "volume": int(c[5]),
                    "oi": int(c[6]) if len(c) > 6 else 0
                })

        # Ensure candles are strictly sorted chronologically by timestamp
        parsed_candles.sort(key=lambda c: str(c["timestamp"]))
        return parsed_candles

    async def get_market_depth(self, symbol: str) -> dict:
        """
        Retrieves real-time 5-level DOM market depth for an equity.
        Provides both Upstox buy/sell nomenclature and DOM bids/asks.
        """
        quotes = await self.get_quotes([symbol])
        clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        q = quotes.get(symbol) or quotes.get(clean_sym)
        if not q:
            return {
                "symbol": clean_sym,
                "currentPrice": 0.0,
                "vwap": 0.0,
                "buy": [],
                "sell": [],
                "bids": [],
                "asks": [],
                "totalBidQty": 0.0,
                "totalAskQty": 0.0,
                "bidAskRatio": 0.0,
                "spread": 0.0,
                "spreadPercent": 0.0,
                "timestamp": "",
                "error": "No market depth available"
            }

        depth = q.get("depth", {})
        buy_orders = depth.get("buy", [])
        sell_orders = depth.get("sell", [])
        total_buy = depth.get("total_buy_qty", sum(b.get("quantity", 0) for b in buy_orders))
        total_sell = depth.get("total_sell_qty", sum(s.get("quantity", 0) for s in sell_orders))
        ratio = round(total_buy / total_sell, 2) if total_sell > 0 else 0.0

        best_bid = buy_orders[0]["price"] if buy_orders and len(buy_orders) > 0 else 0.0
        best_ask = sell_orders[0]["price"] if sell_orders and len(sell_orders) > 0 else 0.0
        spread = round(best_ask - best_bid, 2) if (best_ask > 0 and best_bid > 0) else 0.0

        return {
            "symbol": clean_sym,
            "currentPrice": q.get("last_price", 0.0),
            "vwap": q.get("vwap", 0.0),
            "buy": buy_orders,
            "sell": sell_orders,
            "bids": buy_orders,
            "asks": sell_orders,
            "totalBidQty": total_buy,
            "totalAskQty": total_sell,
            "bidAskRatio": ratio,
            "spread": spread,
            "spreadPercent": round((spread / q.get("last_price", 1.0)) * 100, 3) if q.get("last_price", 0) > 0 else 0.0,
            "timestamp": q.get("timestamp", "")
        }
