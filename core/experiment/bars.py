"""Five-minute bar aggregation from tick events.

Design goals from the plan:

* preserve exchange event time and local receipt time separately,
* deduplicate events and reject stale/out-of-order ticks,
* support both incremental and cumulative provider volume,
* reset at the session boundary and keep memory bounded,
* only expose bars as *completed* once the clock passes their end,
* report gaps instead of inventing missing bars.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple, Union

from core.trader_core.calendar import IST


class VolumeMode(str, Enum):
    INCREMENTAL = "incremental"
    CUMULATIVE = "cumulative"


def _to_ist(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


def _clean_symbol(symbol: str) -> str:
    return symbol.upper().replace(".NS", "").replace(".BO", "").strip()


def _bucket_start(value: datetime, interval_minutes: int) -> datetime:
    minute = (value.minute // interval_minutes) * interval_minutes
    return value.replace(minute=minute, second=0, microsecond=0)


def detect_volume_mode(samples: Iterable[Union[int, float]]) -> VolumeMode:
    """Classify raw provider volumes.

    A strictly non-decreasing series with at least one increase looks like a
    cumulative day volume. Anything else is treated as incremental. Constant
    series are ambiguous, so incremental is the conservative default.
    """
    values = [float(v) for v in samples]
    if len(values) < 2:
        return VolumeMode.INCREMENTAL
    increased = False
    for previous, current in zip(values, values[1:]):
        if current < previous:
            return VolumeMode.INCREMENTAL
        if current > previous:
            increased = True
    return VolumeMode.CUMULATIVE if increased else VolumeMode.INCREMENTAL


@dataclass
class Bar:
    symbol: str
    start: datetime
    end: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    ticks: int = 0
    is_complete: bool = False
    last_event_time: Optional[datetime] = None
    last_received_at: Optional[datetime] = None
    last_trade_time: Optional[datetime] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "symbol": self.symbol,
            "timestamp": self.start.isoformat(),
            "end": self.end.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "ticks": self.ticks,
            "is_complete": self.is_complete,
            "last_event_time": self.last_event_time.isoformat() if self.last_event_time else None,
            "last_received_at": self.last_received_at.isoformat() if self.last_received_at else None,
            "last_trade_time": self.last_trade_time.isoformat() if self.last_trade_time else None,
        }


@dataclass
class BarIngestResult:
    accepted: bool
    reason: str
    symbol: str
    bar_start: Optional[datetime] = None
    completed_bar: Optional[Bar] = None
    duplicate: bool = False
    out_of_order: bool = False


@dataclass
class _SymbolState:
    forming: Optional[Bar] = None
    bars: List[Bar] = field(default_factory=list)
    last_event_time: Optional[datetime] = None
    last_cumulative_volume: Optional[float] = None
    seen: "OrderedDict[Tuple[str, float, float], None]" = field(default_factory=OrderedDict)


class BarAggregator:
    """Aggregate ticks into interval bars for many symbols."""

    def __init__(
        self,
        interval_minutes: int = 5,
        max_bars: int = 400,
        volume_mode: VolumeMode = VolumeMode.INCREMENTAL,
        max_seen_keys: int = 4096,
        completion_grace_seconds: float = 0.0,
    ) -> None:
        if interval_minutes <= 0:
            raise ValueError("interval_minutes must be positive")
        if max_bars < 1:
            raise ValueError("max_bars must be positive")
        self.interval_minutes = interval_minutes
        self.max_bars = max_bars
        self.volume_mode = volume_mode
        self.max_seen_keys = max_seen_keys
        self.completion_grace_seconds = max(0.0, completion_grace_seconds)
        self._state: Dict[str, _SymbolState] = {}
        self._session_day: Optional[date] = None
        self.stats = {
            "accepted": 0,
            "duplicates": 0,
            "out_of_order": 0,
            "volume_resets": 0,
            "bars_completed": 0,
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def ingest(
        self,
        symbol: str,
        price: float,
        volume: Union[int, float],
        event_time: datetime,
        received_time: Optional[datetime] = None,
        last_trade_time: Optional[datetime] = None,
    ) -> BarIngestResult:
        """Ingest one tick.

        ``event_time`` is the exchange quote/event timestamp used for
        bucketing. ``last_trade_time`` and local ``received_time`` are
        preserved on the bar separately and are never used for bucketing.
        """
        received = _to_ist(received_time) if received_time is not None else None
        trade_time = _to_ist(last_trade_time) if last_trade_time is not None else None
        sym = _clean_symbol(symbol)
        if not sym:
            return BarIngestResult(False, "empty symbol", sym)
        if price <= 0 or price != price:  # NaN guard
            return BarIngestResult(False, "invalid price", sym)

        when = _to_ist(event_time)
        day = when.date()
        if self._session_day is not None and day != self._session_day:
            self._roll_session(day)
        elif self._session_day is None:
            self._session_day = day

        state = self._state.setdefault(sym, _SymbolState())

        key = (when.isoformat(), float(price), float(volume))
        if key in state.seen:
            self.stats["duplicates"] += 1
            return BarIngestResult(False, "duplicate", sym, duplicate=True)
        state.seen[key] = None
        if len(state.seen) > self.max_seen_keys:
            state.seen.popitem(last=False)

        start = _bucket_start(when, self.interval_minutes)
        end = start + timedelta(minutes=self.interval_minutes)

        forming = state.forming
        if forming is None and state.bars and start <= state.bars[-1].start:
            self.stats["out_of_order"] += 1
            return BarIngestResult(False, "out of order", sym, out_of_order=True)
        if forming is not None and start < forming.start:
            self.stats["out_of_order"] += 1
            return BarIngestResult(False, "out of order", sym, out_of_order=True)
        if forming is not None and start == forming.start and state.last_event_time and when < state.last_event_time:
            self.stats["out_of_order"] += 1
            return BarIngestResult(False, "out of order", sym, out_of_order=True)

        completed: Optional[Bar] = None
        if forming is None:
            forming = Bar(sym, start, end, price, price, price, price)
            state.forming = forming
        elif start > forming.start:
            forming.is_complete = True
            completed = forming
            state.bars.append(forming)
            self._trim(state)
            self.stats["bars_completed"] += 1
            forming = Bar(sym, start, end, price, price, price, price)
            state.forming = forming

        increment = self._volume_increment(sym, state, volume, forming)
        forming.high = max(forming.high, float(price))
        forming.low = min(forming.low, float(price))
        forming.close = float(price)
        forming.volume += increment
        forming.ticks += 1
        forming.last_event_time = when
        if received is not None and (
            forming.last_received_at is None or received > forming.last_received_at
        ):
            forming.last_received_at = received
        if trade_time is not None and (
            forming.last_trade_time is None or trade_time > forming.last_trade_time
        ):
            forming.last_trade_time = trade_time
        if state.last_event_time is None or when > state.last_event_time:
            state.last_event_time = when

        self.stats["accepted"] += 1
        return BarIngestResult(True, "accepted", sym, bar_start=start, completed_bar=completed)

    def complete_due(self, now: datetime) -> List[Bar]:
        """Mark forming bars complete once the clock has passed their end."""
        current = _to_ist(now)
        completed: List[Bar] = []
        grace = timedelta(seconds=self.completion_grace_seconds)
        for state in self._state.values():
            bar = state.forming
            if bar is None:
                continue
            if current >= bar.end + grace:
                bar.is_complete = True
                state.bars.append(bar)
                self._trim(state)
                state.forming = None
                self.stats["bars_completed"] += 1
                completed.append(bar)
        return completed

    def completed_bars(self, symbol: str) -> List[Bar]:
        state = self._state.get(_clean_symbol(symbol))
        return list(state.bars) if state else []

    def forming_bar(self, symbol: str) -> Optional[Bar]:
        state = self._state.get(_clean_symbol(symbol))
        return state.forming if state else None

    def latest_completed_bar(self, symbol: str) -> Optional[Bar]:
        bars = self.completed_bars(symbol)
        return bars[-1] if bars else None

    def is_warmed_up(self, symbol: str, required: int = 200) -> bool:
        return len(self.completed_bars(symbol)) >= required

    def load_history(self, symbol: str, bars: Iterable[Union[Bar, Dict[str, object]]]) -> int:
        """Load completed historical bars for warm-up. Returns bars kept."""
        sym = _clean_symbol(symbol)
        state = self._state.setdefault(sym, _SymbolState())
        parsed: List[Bar] = []
        for raw in bars:
            if isinstance(raw, Bar):
                bar = Bar(
                    sym, raw.start, raw.end, raw.open, raw.high, raw.low, raw.close,
                    raw.volume, raw.ticks, True,
                )
            else:
                start = _to_ist(datetime.fromisoformat(str(raw["timestamp"])))
                end = start + timedelta(minutes=self.interval_minutes)
                bar = Bar(
                    sym, start, end,
                    float(raw["open"]), float(raw["high"]), float(raw["low"]), float(raw["close"]),
                    float(raw.get("volume", 0)), int(raw.get("ticks", 0)), True,
                )
            parsed.append(bar)
        parsed.sort(key=lambda bar: bar.start)
        deduped: "OrderedDict[datetime, Bar]" = OrderedDict()
        for bar in parsed:
            deduped[bar.start] = bar
        state.bars = list(deduped.values())[-self.max_bars:]
        if self._session_day is None and state.bars:
            self._session_day = state.bars[-1].start.date()
        return len(state.bars)

    def reset_session(self, day: Optional[date] = None) -> None:
        """Hard reset: drop all in-memory state, including warm-up history."""
        self._state.clear()
        self._session_day = day

    def _roll_session(self, day: date) -> None:
        """Start a new session while keeping completed history for warm-up."""
        for state in self._state.values():
            state.forming = None
            state.last_cumulative_volume = None
            state.last_event_time = None
            state.seen.clear()
        self._session_day = day

    def detect_gaps(self, symbol: str, session_open: datetime, now: datetime) -> List[datetime]:
        """Return expected bucket starts that have no completed bar.

        The bucket containing ``now`` is excluded because it is still forming.
        """
        sym = _clean_symbol(symbol)
        state = self._state.get(sym)
        if state is None:
            return []
        start = _to_ist(session_open)
        current = _to_ist(now)
        if current <= start:
            return []
        present = {bar.start for bar in state.bars}
        if state.forming is not None:
            present.add(state.forming.start)
        gaps: List[datetime] = []
        cursor = _bucket_start(start, self.interval_minutes)
        current_bucket = _bucket_start(current, self.interval_minutes)
        while cursor < current_bucket:
            if cursor >= start and cursor not in present:
                gaps.append(cursor)
            cursor += timedelta(minutes=self.interval_minutes)
        return gaps

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _volume_increment(
        self,
        symbol: str,
        state: _SymbolState,
        raw_volume: Union[int, float],
        bar: Bar,
    ) -> float:
        del symbol, bar
        raw = float(raw_volume)
        if raw < 0:
            return 0.0
        if self.volume_mode == VolumeMode.INCREMENTAL:
            return raw
        previous = state.last_cumulative_volume
        state.last_cumulative_volume = raw
        if previous is None:
            return raw
        delta = raw - previous
        if delta < 0:
            self.stats["volume_resets"] += 1
            return raw
        return delta

    def _trim(self, state: _SymbolState) -> None:
        if len(state.bars) > self.max_bars:
            del state.bars[: len(state.bars) - self.max_bars]
