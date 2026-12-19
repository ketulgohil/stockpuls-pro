"""Upstox adapters for the paper-trading experiment.

Connects the Stage 1 worker shell to the existing ``UpstoxClient``:

* ``UpstoxQuoteSource`` is the async quote source passed to
  ``ExperimentWorker.run``. It normalizes quote fields and timestamps so the
  worker and health monitor see one consistent shape.
* ``warmup_experiment`` fetches completed five-minute candles for each symbol
  and loads them into a ``BarAggregator`` (at least 200 bars at 08:55).
* ``infer_volume_mode`` classifies live quote volume samples, because Upstox
  quote volume is cumulative day volume while candle volume is per bar.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional

from core.trader_core.calendar import IST, parse_ist_timestamp

from .bars import BarAggregator, VolumeMode, detect_volume_mode

logger = logging.getLogger(__name__)

SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)
BAR_INTERVAL = timedelta(minutes=5)


def clean_symbol(symbol: str) -> str:
    return str(symbol).upper().replace(".NS", "").replace(".BO", "").strip()


def parse_candle_timestamp(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=IST)
    if isinstance(value, (int, float)):
        divisor = 1000.0 if float(value) > 1e11 else 1.0
        return datetime.fromtimestamp(float(value) / divisor, IST)
    if not isinstance(value, str) or not value:
        return None
    try:
        return parse_ist_timestamp(value)
    except Exception:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)
        except ValueError:
            return None


def infer_volume_mode(samples: Iterable[float]) -> VolumeMode:
    """Public helper to classify provider quote volumes."""
    return detect_volume_mode(samples)


class UpstoxQuoteSource:
    """Async quote source calling ``UpstoxClient.get_quotes``.

    Upstox market-quote ``volume`` is cumulative traded volume for the day,
    while our bar aggregator sums increments. The source records raw samples
    for verification (``observed_mode``) and converts the quote's cumulative
    value into a per-poll increment before handing it to the worker. On the
    first poll of the day, or after a volume reset, the increment is the raw
    cumulative value (all of today's volume so far belongs to the forming bar).
    """

    def __init__(
        self,
        client: Any,
        *,
        on_error: Optional[Callable[[Exception], None]] = None,
        provider_volume_mode: VolumeMode = VolumeMode.CUMULATIVE,
        max_volume_samples: int = 10,
    ) -> None:
        self.client = client
        self.on_error = on_error
        self.provider_volume_mode = provider_volume_mode
        self.max_volume_samples = max(1, int(max_volume_samples))
        self.last_error: Optional[str] = None
        self.successful_polls = 0
        self.failed_polls = 0
        self._last_raw_volume: Dict[str, float] = {}
        self._last_volume_day: Dict[str, Optional[date]] = {}
        self._volume_samples: Dict[str, List[float]] = {}
        self._last_signature: Dict[str, tuple] = {}

    def observed_mode(self, symbol: str) -> Optional[VolumeMode]:
        """Best-effort classification of the raw volume series seen so far."""
        samples = self._volume_samples.get(clean_symbol(symbol), [])
        if len(samples) < 2:
            return None
        return detect_volume_mode(samples)

    def volume_samples(self, symbol: str) -> List[float]:
        return list(self._volume_samples.get(clean_symbol(symbol), []))

    def _volume_increment(self, symbol: str, raw_volume: Any, quote_day: Optional[date] = None) -> float:
        try:
            raw = max(0.0, float(raw_volume or 0))
        except (TypeError, ValueError):
            raw = 0.0
        samples = self._volume_samples.setdefault(symbol, [])
        if len(samples) < self.max_volume_samples:
            samples.append(raw)
        if self.provider_volume_mode != VolumeMode.CUMULATIVE:
            return raw
        previous = self._last_raw_volume.get(symbol)
        previous_day = self._last_volume_day.get(symbol)
        self._last_raw_volume[symbol] = raw
        self._last_volume_day[symbol] = quote_day
        if previous is None or raw < previous or (quote_day and previous_day and quote_day != previous_day):
            return raw  # first poll or new-day reset
        return raw - previous

    async def __call__(self, symbols: List[str]) -> Dict[str, Dict[str, Any]]:
        try:
            raw = await self.client.get_quotes(symbols)
        except Exception as exc:  # provider/network failure: stay fail-closed
            self.last_error = str(exc)
            self.failed_polls += 1
            if self.on_error is not None:
                self.on_error(exc)
            logger.warning("Upstox quote poll failed: %s", exc)
            return {}
        self.successful_polls += 1
        normalized: Dict[str, Dict[str, Any]] = {}
        for key, quote in (raw or {}).items():
            if not isinstance(quote, dict):
                continue
            symbol = clean_symbol(quote.get("symbol") or key)
            raw_volume = quote.get("volume", 0)
            raw_price = quote.get("last_price", quote.get("price"))
            timestamp = parse_candle_timestamp(quote.get("timestamp"))
            trade_time = parse_candle_timestamp(quote.get("last_trade_time"))
            signature = (quote.get("timestamp"), quote.get("last_trade_time"), raw_price, raw_volume)
            duplicate_poll = timestamp is not None and self._last_signature.get(symbol) == signature
            self._last_signature[symbol] = signature
            quote_day = timestamp.date() if timestamp is not None else None
            depth = quote.get("depth") if isinstance(quote.get("depth"), dict) else {}
            buy_levels = depth.get("buy") if isinstance(depth.get("buy"), list) else []
            sell_levels = depth.get("sell") if isinstance(depth.get("sell"), list) else []
            best_bid = best_ask = None
            bid_qty = ask_qty = 0.0
            for level in buy_levels:
                if isinstance(level, dict):
                    try:
                        level_price = float(level.get("price") or 0.0)
                        level_qty = float(level.get("quantity", level.get("qty", 0)) or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if level_price > 0 and level_qty > 0:
                        best_bid, bid_qty = level_price, level_qty
                        break
            for level in sell_levels:
                if isinstance(level, dict):
                    try:
                        level_price = float(level.get("price") or 0.0)
                        level_qty = float(level.get("quantity", level.get("qty", 0)) or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if level_price > 0 and level_qty > 0:
                        best_ask, ask_qty = level_price, level_qty
                        break
            normalized[symbol] = {
                "last_price": raw_price,
                "volume": 0.0 if duplicate_poll else self._volume_increment(symbol, raw_volume, quote_day),
                "raw_volume": raw_volume,
                "timestamp": timestamp,
                "last_trade_time": trade_time,
                "instrument_key": quote.get("instrument_key"),
                "duplicate_poll": duplicate_poll,
                "bid": best_bid,
                "ask": best_ask,
                "bid_qty": bid_qty,
                "ask_qty": ask_qty,
                "depth_present": best_bid is not None and best_ask is not None,
            }
        return normalized


def _valid_candle(candle: Dict[str, Any]) -> bool:
    try:
        open_p = float(candle["open"])
        high_p = float(candle["high"])
        low_p = float(candle["low"])
        close_p = float(candle["close"])
    except (KeyError, TypeError, ValueError):
        return False
    if min(open_p, high_p, low_p, close_p) <= 0:
        return False
    if high_p < max(open_p, close_p) or low_p > min(open_p, close_p) or high_p < low_p:
        return False
    return True


async def warmup_experiment(
    client: Any,
    symbols: Iterable[str],
    *,
    now: Optional[datetime] = None,
    required_bars: int = 200,
    lookback_days: int = 10,
    aggregator: Optional[BarAggregator] = None,
) -> Dict[str, Dict[str, Any]]:
    """Load completed five-minute history for warm-up.

    Returns a per-symbol report. Candles that are still forming at ``now`` and
    candles outside the regular session are excluded. Each symbol is fetched
    independently so one provider error does not hide the others.
    """
    current = now or datetime.now(IST)
    if current.tzinfo is None:
        current = current.replace(tzinfo=IST)
    else:
        current = current.astimezone(IST)
    today = current.date()
    from_day = today - timedelta(days=lookback_days)
    target_aggregator = aggregator or BarAggregator()
    report: Dict[str, Dict[str, Any]] = {}

    for raw_symbol in symbols:
        symbol = clean_symbol(raw_symbol)
        info: Dict[str, Any] = {
            "symbol": symbol,
            "loaded": 0,
            "warmed_up": False,
            "required": required_bars,
            "error": None,
        }
        try:
            candles = await client.get_candles(
                symbol,
                interval="5minute",
                to_date=today.isoformat(),
                from_date=from_day.isoformat(),
            )
        except Exception as exc:
            info["error"] = str(exc)
            report[symbol] = info
            continue

        cleaned: List[Dict[str, Any]] = []
        seen: set = set()
        for candle in candles or []:
            if not isinstance(candle, dict) or not _valid_candle(candle):
                continue
            start = parse_candle_timestamp(candle.get("timestamp"))
            if start is None:
                continue
            end = start + BAR_INTERVAL
            if end > current:
                continue  # still forming or in the future
            in_session = start.astimezone(IST).time() >= SESSION_OPEN and start.astimezone(IST).time() < SESSION_CLOSE
            if not in_session:
                continue
            key = start.astimezone(IST).isoformat()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append({
                "timestamp": key,
                "open": float(candle["open"]),
                "high": float(candle["high"]),
                "low": float(candle["low"]),
                "close": float(candle["close"]),
                "volume": float(candle.get("volume", 0) or 0),
            })

        cleaned.sort(key=lambda c: c["timestamp"])
        if aggregator is not None:
            loaded = target_aggregator.load_history(symbol, cleaned)
        else:
            loaded = len(cleaned[-target_aggregator.max_bars:])
        info["loaded"] = loaded
        info["warmed_up"] = len(cleaned) >= required_bars
        report[symbol] = info
    return report


def session_date_of(value: datetime) -> date:
    return (value if value.tzinfo else value.replace(tzinfo=IST)).astimezone(IST).date()
