"""Feed and quote freshness monitoring for the paper experiment.

The plan requires failing safely:

* block a symbol when its last fresh quote is more than five seconds old,
* detect feed silence even if no price moved (an unchanged price is not a
  dead connection; a missing event is),
* keep heartbeat timestamps so an external watchdog can alert when the worker
  disappears,
* record health incidents and label degraded periods.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple

from core.trader_core.calendar import IST

DEFAULT_STALE_AFTER_SECONDS = 5.0
DEFAULT_FEED_SILENCE_SECONDS = 10.0
DEFAULT_HEARTBEAT_SECONDS = 15.0


class HealthState(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


def _to_ist(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


@dataclass
class HealthIncident:
    at: datetime
    kind: str
    detail: str

    def to_dict(self) -> Dict[str, str]:
        return {"at": self.at.isoformat(), "kind": self.kind, "detail": self.detail}


@dataclass
class HealthSnapshot:
    state: HealthState
    at: datetime
    feed_silent: bool
    feed_age_seconds: Optional[float]
    heartbeat_age_seconds: Optional[float]
    stale_symbols: List[str] = field(default_factory=list)
    missing_symbols: List[str] = field(default_factory=list)
    max_quote_age_seconds: Optional[float] = None
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {
            "state": self.state.value,
            "at": self.at.isoformat(),
            "feed_silent": self.feed_silent,
            "feed_age_seconds": self.feed_age_seconds,
            "heartbeat_age_seconds": self.heartbeat_age_seconds,
            "stale_symbols": list(self.stale_symbols),
            "missing_symbols": list(self.missing_symbols),
            "max_quote_age_seconds": self.max_quote_age_seconds,
            "reasons": list(self.reasons),
        }


class HealthMonitor:
    """In-memory freshness tracker. State is persisted by the worker store."""

    def __init__(
        self,
        stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS,
        feed_silence_seconds: float = DEFAULT_FEED_SILENCE_SECONDS,
        heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
        clock=None,
    ) -> None:
        self.stale_after_seconds = stale_after_seconds
        self.feed_silence_seconds = feed_silence_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self._now = clock or (lambda: datetime.now(IST))
        self._last_quote: Dict[str, datetime] = {}
        self._last_trade: Dict[str, datetime] = {}
        self._last_feed_event: Optional[datetime] = None
        self._last_heartbeat: Optional[datetime] = None
        self._last_price: Dict[str, float] = {}
        self.unchanged_price_events = 0
        self.incidents: List[HealthIncident] = []

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------
    def record_quote(
        self,
        symbol: str,
        at: Optional[datetime] = None,
        price: Optional[float] = None,
        received_at: Optional[datetime] = None,
        last_trade_time: Optional[datetime] = None,
    ) -> None:
        """Record receipt of a quote observation for ``symbol``.

        ``at`` is the exchange quote/event time used for staleness (block a
        symbol once its quote is over five seconds old). ``received_at`` is
        local receipt time used for feed-liveness: a poll that keeps returning
        the same quote still proves the connection is alive, while the quote
        itself remains stale. Unchanged prices are tracked separately.
        """
        when = _to_ist(at) if at else _to_ist(received_at or self._now())
        received = _to_ist(received_at) if received_at else when
        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        if price is not None:
            previous = self._last_price.get(sym)
            if previous is not None and previous == price:
                self.unchanged_price_events += 1
            self._last_price[sym] = price
        self._last_quote[sym] = when
        if last_trade_time is not None:
            self._last_trade[sym] = _to_ist(last_trade_time)
        if self._last_feed_event is None or received > self._last_feed_event:
            self._last_feed_event = received

    def record_heartbeat(self, at: Optional[datetime] = None) -> None:
        self._last_heartbeat = _to_ist(at) if at else _to_ist(self._now())

    def record_incident(self, kind: str, detail: str, at: Optional[datetime] = None) -> HealthIncident:
        incident = HealthIncident(
            at=_to_ist(at) if at else _to_ist(self._now()),
            kind=str(kind),
            detail=str(detail),
        )
        self.incidents.append(incident)
        return incident

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def quote_age(self, symbol: str, now: Optional[datetime] = None) -> Optional[float]:
        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        last = self._last_quote.get(sym)
        if last is None:
            return None
        current = _to_ist(now) if now else _to_ist(self._now())
        return max(0.0, (current - last).total_seconds())

    def is_fresh(self, symbol: str, now: Optional[datetime] = None) -> bool:
        age = self.quote_age(symbol, now)
        return age is not None and age <= self.stale_after_seconds

    def last_trade_time(self, symbol: str) -> Optional[datetime]:
        sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        return self._last_trade.get(sym)

    def can_monitor_exits(symbol: str, now: Optional[datetime] = None) -> bool:
        return HealthMonitor.is_fresh(self, symbol, now)

    def feed_age(self, now: Optional[datetime] = None) -> Optional[float]:
        if self._last_feed_event is None:
            return None
        current = _to_ist(now) if now else _to_ist(self._now())
        return max(0.0, (current - self._last_feed_event).total_seconds())

    def heartbeat_age(self, now: Optional[datetime] = None) -> Optional[float]:
        if self._last_heartbeat is None:
            return None
        current = _to_ist(now) if now else _to_ist(self._now())
        return max(0.0, (current - self._last_heartbeat).total_seconds())

    def snapshot(
        self,
        expected_symbols: Iterable[str],
        now: Optional[datetime] = None,
    ) -> HealthSnapshot:
        current = _to_ist(now) if now else _to_ist(self._now())
        symbols = sorted({s.upper().replace(".NS", "").replace(".BO", "").strip() for s in expected_symbols})
        stale: List[str] = []
        missing: List[str] = []
        ages: List[float] = []
        for sym in symbols:
            age = self.quote_age(sym, current)
            if age is None:
                missing.append(sym)
            else:
                ages.append(age)
                if age > self.stale_after_seconds:
                    stale.append(sym)

        feed_age = self.feed_age(current)
        feed_silent = feed_age is None or feed_age > self.feed_silence_seconds
        heartbeat_age = self.heartbeat_age(current)
        reasons: List[str] = []
        if feed_silent:
            reasons.append("feed silent")
        if stale:
            reasons.append("%d stale symbol(s)" % len(stale))
        if missing:
            reasons.append("%d symbol(s) without quotes" % len(missing))
        if heartbeat_age is None:
            reasons.append("heartbeat missing")
        elif heartbeat_age > self.heartbeat_seconds:
            reasons.append("heartbeat stale")

        if feed_silent or stale or missing:
            state = HealthState.DEGRADED
        elif heartbeat_age is None or heartbeat_age > self.heartbeat_seconds:
            state = HealthState.UNHEALTHY
        else:
            state = HealthState.OK

        return HealthSnapshot(
            state=state,
            at=current,
            feed_silent=feed_silent,
            feed_age_seconds=feed_age,
            heartbeat_age_seconds=heartbeat_age,
            stale_symbols=stale,
            missing_symbols=missing,
            max_quote_age_seconds=max(ages) if ages else None,
            reasons=reasons,
        )
