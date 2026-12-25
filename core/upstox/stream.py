import asyncio
import logging
from datetime import datetime, time
from typing import Dict, List, Optional, Any, Callable
from core.upstox.client import UpstoxClient, get_rate_limit_wait
from core.trader_core import IST

logger = logging.getLogger("upstox_stream")

from core.data_fetcher import ALL_SYMBOLS


def quote_trade_time(value):
    try:
        if str(value).isdigit():
            return datetime.fromtimestamp(int(value) / 1000, IST)
        parsed = datetime.fromisoformat(str(value))
        return parsed.astimezone(IST) if parsed.utcoffset() is not None else None
    except (ValueError, OverflowError, OSError):
        return None

NIFTY50_SYMBOLS = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
    "HINDUNILVR", "SBIN", "BHARTIARTL", "ITC", "KOTAKBANK",
    "LT", "AXISBANK", "ASIANPAINT", "MARUTI", "TATAMOTORS",
    "SUNPHARMA", "TITAN", "ULTRACEMCO", "NESTLEIND", "WIPRO",
    "ONGC", "TATASTEEL", "NTPC", "POWERGRID", "M&M",
    "JSWSTEEL", "ADANIENT", "ADANIPORTS", "TECHM", "HCLTECH",
    "BAJFINANCE", "BAJAJFINSV", "INDUSINDBK", "DRREDDY", "CIPLA",
    "DIVISLAB", "EICHERMOT", "GRASIM", "HEROMOTOCO", "HINDALCO",
    "TATACONSUM", "APOLLOHOSP", "COALINDIA", "BRITANNIA", "BPCL",
    "COLPAL", "SBILIFE", "HDFCLIFE", "BAJAJ-AUTO"
]

class UpstoxMarketEngine:
    """
    Background market engine that polls Upstox quotes, aggregates 5-minute candles,
    tracks the 09:15-09:30 IST opening range, and manages real-time broadcast queues/listeners.
    """
    def __init__(self, client: Optional[UpstoxClient] = None, symbols: Optional[List[str]] = None):
        self.client = client or UpstoxClient()
        self.symbols = symbols or ALL_SYMBOLS
        self._quotes: Dict[str, dict] = {}
        self._ticks: Dict[str, List[dict]] = {}  # raw ticks per symbol
        self._candles_5m: Dict[str, List[dict]] = {}  # aggregated 5m candles per symbol
        self._opening_ranges: Dict[str, dict] = {}  # high, low, locked status
        self._running = False
        self.started_at: Optional[datetime] = None
        self._task: Optional[asyncio.Task] = None
        self._subscribers: List[Callable] = []
        self._polled_volume: Dict[str, tuple] = {}
        self._recovered_bars: Dict[str, list[dict]] = {}

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self):
        if self._running:
            return
        self._running = True
        self.started_at = datetime.now(IST)
        try:
            loop = asyncio.get_running_loop()
            self._task = loop.create_task(self._poll_loop())
        except RuntimeError:
            pass
        logger.info("🚀 UpstoxMarketEngine started.")

    def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None
        logger.info("🛑 UpstoxMarketEngine stopped.")

    async def poll_once(self):
        try:
            if self.client and hasattr(self.client, "get_quotes"):
                quotes = await self.client.get_quotes(self.symbols)
                if quotes:
                    now = datetime.now(IST)
                    # Keep the full client quote (vwap, change, ohlc...) but
                    # keyed by the clean symbol, so one entry per symbol.
                    merged = {}
                    for sym, q in quotes.items():
                        clean = sym.upper().replace(".NS", "").replace(".BO", "").strip()
                        merged[clean] = q
                    self._quotes = merged
                    for sym, q in merged.items():
                        ltp = q.get("last_price", 0.0)
                        vol = int(q.get("volume") or 0)
                        if ltp > 0:
                            trade_time = quote_trade_time(q.get("last_trade_time"))
                            if trade_time is None or trade_time.date() != now.date() or trade_time > now:
                                continue
                            previous = self._polled_volume.get(sym)
                            if previous and trade_time <= previous[0]:
                                continue
                            if previous and trade_time.date() != previous[0].date():
                                self._opening_ranges.pop(sym, None)
                            delta = max(0, vol - previous[1]) if previous and previous[0].date() == trade_time.date() else 0
                            self._polled_volume[sym] = (trade_time, vol)
                            self.record_tick(sym, ltp, delta, trade_time, cumulative_volume=vol)
                    # Push the fresh batch to every WebSocket subscriber.
                    await self.broadcast(self._broadcast_payload())
        except Exception as e:
            logger.error(f"Error in Upstox poll_once: {e}")

    def _compact_quotes(self) -> dict:
        """Lightweight per-symbol snapshot for WebSocket clients (no depth)."""
        compact = {}
        for sym, q in self._quotes.items():
            try:
                ltp = float(q.get("last_price", 0) or 0)
            except (TypeError, ValueError):
                ltp = 0.0
            if ltp <= 0:
                continue
            def _f(key):
                try:
                    return float(q.get(key, 0) or 0)
                except (TypeError, ValueError):
                    return 0.0
            try:
                vol = int(q.get("volume", 0) or 0)
            except (TypeError, ValueError):
                vol = 0
            compact[sym] = {
                "ltp": ltp,
                "change": _f("net_change"),
                "change_pct": _f("change_percent"),
                "vwap": _f("vwap"),
                "volume": vol,
                "open": _f("open"),
                "high": _f("high"),
                "low": _f("low"),
            }
        return compact

    def _broadcast_payload(self) -> dict:
        return {
            "type": "quotes",
            "ts": datetime.now().isoformat(),
            "quotes": self._compact_quotes(),
        }

    def hello_payload(self) -> dict:
        """First message sent to every new WebSocket client."""
        return {
            "type": "hello",
            "engine_running": self.is_running,
            "authenticated": bool(getattr(self.client, "is_authenticated", False)),
            "ts": datetime.now().isoformat(),
            "quotes": self._compact_quotes(),
        }

    async def _poll_loop(self):
        while self._running:
            await self.poll_once()
            await asyncio.sleep(max(5.0, get_rate_limit_wait()))

    def subscribe(self, callback: Callable):
        if callback not in self._subscribers:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable):
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    async def broadcast(self, data: Any):
        for sub in list(self._subscribers):
            try:
                if asyncio.iscoroutinefunction(sub):
                    await sub(data)
                else:
                    sub(data)
            except Exception as e:
                logger.error(f"Error broadcasting to subscriber: {e}")

    def record_tick(self, symbol: str, price: float, volume: int, timestamp: datetime, *,
                    cumulative_volume: Optional[int] = None):
        clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        quote_volume = volume if cumulative_volume is None else cumulative_volume

        # Reject duplicate or out-of-order ticks (same-bucket and cross-bucket)
        # before mutating quote cache, opening range, or candles.
        prev_ticks = self._ticks.get(clean_sym)
        if prev_ticks and timestamp <= prev_ticks[-1]["time"]:
            return
        existing_candles = self._candles_5m.get(clean_sym)
        minute_bucket = (timestamp.minute // 5) * 5
        bucket_time = timestamp.replace(minute=minute_bucket, second=0, microsecond=0).isoformat()
        if existing_candles and bucket_time < existing_candles[-1]["timestamp"]:
            return

        # Update quote cache — merge into the existing full quote (vwap,
        # change %, ohlc) instead of replacing it with a minimal dict.
        existing = self._quotes.get(clean_sym)
        if isinstance(existing, dict):
            existing.update({"last_price": price, "volume": quote_volume, "timestamp": timestamp.isoformat()})
        else:
            self._quotes[clean_sym] = {
                "symbol": clean_sym,
                "last_price": price,
                "volume": quote_volume,
                "timestamp": timestamp.isoformat()
            }

        # 1. Store tick
        if clean_sym not in self._ticks:
            self._ticks[clean_sym] = []
        self._ticks[clean_sym].append({"price": price, "volume": volume, "time": timestamp})

        # 2. Check Opening Range (09:15 to 09:30 IST)
        t_time = timestamp.time()
        orb_start = time(9, 15, 0)
        orb_end = time(9, 30, 0)

        if timestamp.hour == 9 and 15 <= timestamp.minute < 30:
            if clean_sym not in self._opening_ranges:
                self._opening_ranges[clean_sym] = {"high": price, "low": price, "locked": False}
            else:
                orb = self._opening_ranges[clean_sym]
                if not orb["locked"]:
                    if price > orb["high"]:
                        orb["high"] = price
                    if price < orb["low"]:
                        orb["low"] = price
        elif (timestamp.hour > 9 or (timestamp.hour == 9 and timestamp.minute >= 30)):
            if clean_sym in self._opening_ranges and not self._opening_ranges[clean_sym]["locked"]:
                orb = self._opening_ranges[clean_sym]
                orb["locked"] = True
                high = orb["high"]
                low = orb["low"]
                spread = high - low
                orb["spread_pct"] = round((spread / low) * 100, 3) if low > 0 else 0.0

        # Also ensure spread_pct is computed if locked
        if clean_sym in self._opening_ranges:
            orb = self._opening_ranges[clean_sym]
            if orb["low"] > 0:
                orb["spread_pct"] = round(((orb["high"] - orb["low"]) / orb["low"]) * 100, 3)

        # 3. Aggregate 5-minute candles
        minute_bucket = (timestamp.minute // 5) * 5
        bucket_time = timestamp.replace(minute=minute_bucket, second=0, microsecond=0).isoformat()

        if clean_sym not in self._candles_5m:
            self._candles_5m[clean_sym] = []

        candles = self._candles_5m[clean_sym]
        if candles and bucket_time < candles[-1]["timestamp"]:
            # Reject out-of-order ticks that would corrupt historical bar order
            return
        if candles and candles[-1]["timestamp"] == bucket_time:
            c = candles[-1]
            c["high"] = max(c["high"], price)
            c["low"] = min(c["low"], price)
            c["close"] = price
            c["volume"] += volume  # Accumulate incremental tick volume
        else:
            # New 5m candle - first tick of this bucket defines open
            candles.append({
                "timestamp": bucket_time,
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": volume
            })
            if len(candles) > 100:
                self._candles_5m[clean_sym] = candles[-100:]

    def get_latest_quotes(self) -> Dict[str, dict]:
        return self._quotes

    def get_normalized_quotes(self, now: Optional[datetime] = None, *, market_open: bool = True) -> Dict[str, dict]:
        """Return latest quotes normalized through ``core.trader_core.contracts``."""
        from core.trader_core.contracts import MarketDataValidationError, normalize_quote_dict

        out: Dict[str, dict] = {}
        for sym, q in self._quotes.items():
            try:
                norm = normalize_quote_dict(sym, q, provider="upstox", now=now, market_open=market_open)
                out[norm.symbol] = norm.to_dict()
            except MarketDataValidationError:
                continue
        return out

    def get_5m_candles(self, symbol: str) -> List[dict]:
        clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        return self._candles_5m.get(clean_sym, [])

    def set_recovered_bars(self, symbol: str, bars: List[dict]):
        self._recovered_bars[symbol] = bars

    def get_recovered_bars(self, symbol: str) -> List[dict]:
        return self._recovered_bars.get(symbol, [])

    def get_opening_range(self, symbol: str) -> dict:
        clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        orb = self._opening_ranges.get(clean_sym, {"high": 0.0, "low": 0.0, "locked": False, "spread_pct": 0.0})
        if "spread_pct" not in orb and orb["low"] > 0:
            orb["spread_pct"] = round(((orb["high"] - orb["low"]) / orb["low"]) * 100, 3)
        return orb

# Global singleton instance
upstox_engine = UpstoxMarketEngine()
