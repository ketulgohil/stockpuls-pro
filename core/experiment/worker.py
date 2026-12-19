"""Stage 1 worker shell for the continuously monitored paper experiment.

The worker owns the experiment lease, ingests quotes into the bar aggregator
and freshness monitor, completes bars on the clock, records a heartbeat and
persists health-transition incidents. Strategy evaluation and simulated fills
are added in Stage 2; nothing here submits orders.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Set

from core.trader_core.calendar import IST, ExchangeCalendar, get_default_calendar

from .bars import Bar, BarAggregator, BarIngestResult
from .health import HealthMonitor, HealthSnapshot, HealthState
from .session import SessionPlan, build_session_plan
from .state import ExperimentStore, LeaseInfo, LeaseLostError

QuoteSource = Callable[[List[str]], Awaitable[Dict[str, Any]]]


@dataclass
class WorkerStatus:
    owner_id: str
    fencing_token: int
    running: bool
    session: SessionPlan
    health: HealthSnapshot
    heartbeat: bool
    ingested_ticks: int
    completed_bars: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "owner_id": self.owner_id,
            "fencing_token": self.fencing_token,
            "running": self.running,
            "session": {
                "trading_date": self.session.trading_date.isoformat(),
                "is_trading_day": self.session.is_trading_day,
                "entries_allowed": self.session.entries_allowed,
                "reason": self.session.reason,
            },
            "health": self.health.to_dict(),
            "heartbeat": self.heartbeat,
            "ingested_ticks": self.ingested_ticks,
            "completed_bars": self.completed_bars,
        }


def _clean_symbol(symbol: str) -> str:
    return str(symbol).upper().replace(".NS", "").replace(".BO", "").strip()


def _to_ist(value: datetime) -> datetime:
    return value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)


def _parse_time(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=IST)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value) / (1000.0 if value > 1e11 else 1.0), IST)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)
        except ValueError:
            return fallback
    return fallback


class ExperimentWorker:
    """Single-owner worker with lease fencing and heartbeat."""

    def __init__(
        self,
        symbols: Iterable[str],
        *,
        store: Optional[ExperimentStore] = None,
        calendar: Optional[ExchangeCalendar] = None,
        aggregator: Optional[BarAggregator] = None,
        health: Optional[HealthMonitor] = None,
        owner_id: Optional[str] = None,
        lease_ttl_seconds: float = 30.0,
        heartbeat_interval_seconds: float = 5.0,
        clock: Optional[Callable[[], datetime]] = None,
        quote_hook: Optional[Callable[[Dict[str, Any], datetime], None]] = None,
        cycle_hook: Optional[Callable[[datetime], None]] = None,
    ) -> None:
        self.symbols: List[str] = sorted({_clean_symbol(s) for s in symbols if str(s).strip()})
        if not self.symbols:
            raise ValueError("at least one symbol is required")
        self.store = store or ExperimentStore()
        self.calendar = calendar or get_default_calendar()
        self.aggregator = aggregator or BarAggregator()
        self.clock = clock or (lambda: datetime.now(IST))
        self.health = health or HealthMonitor(clock=self.clock)
        self.owner_id = owner_id or "worker-%d-%s" % (os.getpid(), uuid.uuid4().hex[:8])
        self.quote_hook = quote_hook
        self.cycle_hook = cycle_hook
        self.lease_ttl_seconds = float(lease_ttl_seconds)
        self.heartbeat_interval_seconds = float(heartbeat_interval_seconds)
        self._lease: Optional[LeaseInfo] = None
        self._running = False
        self._ingested_ticks = 0
        self._last_heartbeat_at: Optional[datetime] = None
        self._plan: Optional[SessionPlan] = None
        self._day_plans: Dict[date, SessionPlan] = {}
        self._active_reasons: Set[str] = set()
        self._stop_event: Optional[asyncio.Event] = None

    @property
    def ingested_ticks(self) -> int:
        return self._ingested_ticks

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self, now: Optional[datetime] = None) -> LeaseInfo:
        when = now or self.clock()
        lease = self.store.acquire_lease(self.owner_id, self.lease_ttl_seconds, now=when)
        if lease is None:
            raise RuntimeError("another worker owns the experiment lease")
        self._lease = lease
        self._running = True
        self._ensure_plan(when)
        self._write_heartbeat(when, initial=True)
        return lease

    def stop(self, now: Optional[datetime] = None) -> None:
        self._running = False
        if self._stop_event is not None:
            self._stop_event.set()
        if self._lease is not None:
            self.store.release_lease(self._lease.owner_id, self._lease.fencing_token)
            self._lease = None

    def _require_lease(self, now: datetime) -> LeaseInfo:
        if self._lease is None:
            raise LeaseLostError("worker has not been started")
        if not self.store.verify_lease(self._lease.owner_id, self._lease.fencing_token, now=now):
            self._running = False
            raise LeaseLostError("worker lease is no longer valid")
        return self._lease

    # ------------------------------------------------------------------
    # Data ingestion
    # ------------------------------------------------------------------
    def ingest_tick(
        self,
        symbol: str,
        price: float,
        volume: float,
        event_time: datetime,
        received_time: Optional[datetime] = None,
        last_trade_time: Optional[datetime] = None,
    ) -> BarIngestResult:
        now = received_time or self.clock()
        self._require_lease(now)
        when = _to_ist(event_time)
        day_plan = self._plan_for(when)
        if (
            not day_plan.is_trading_day
            or day_plan.session_start is None
            or day_plan.session_end is None
            or when < day_plan.session_start
            or when > day_plan.session_end
        ):
            return BarIngestResult(False, "outside session", _clean_symbol(symbol))
        result = self.aggregator.ingest(
            symbol,
            price,
            volume,
            event_time,
            received_time=now if received_time is not None else None,
            last_trade_time=last_trade_time,
        )
        if result.accepted:
            self._ingested_ticks += 1
            self.health.record_quote(
                result.symbol,
                at=event_time,
                price=price,
                received_at=now,
                last_trade_time=last_trade_time,
            )
        elif result.duplicate or result.out_of_order:
            # The poll succeeded even though the tick carried no new data:
            # feed liveness advances, quote staleness uses exchange time.
            self.health.record_quote(result.symbol, at=event_time, received_at=now)
        return result

    def ingest_quote(self, symbol: str, raw: Dict[str, Any], received_time: Optional[datetime] = None) -> Optional[BarIngestResult]:
        """Normalize a provider quote dict and ingest one observation."""
        now = received_time or self.clock()
        self._require_lease(now)
        price = raw.get("last_price", raw.get("price", raw.get("ltp")))
        if price is None:
            self.health.record_incident("missing_price", "quote had no usable price", at=now)
            self.store.record_incident("missing_price", "quote had no usable price", symbol=_clean_symbol(symbol), at=now)
            return None
        try:
            price_f = float(price)
        except (TypeError, ValueError):
            self.health.record_incident("invalid_price", "quote price was not numeric", at=now)
            self.store.record_incident("invalid_price", "quote price was not numeric", symbol=_clean_symbol(symbol), at=now)
            return None
        volume = raw.get("volume", raw.get("last_volume", 0)) or 0
        try:
            volume_f = float(volume)
        except (TypeError, ValueError):
            volume_f = 0.0
        event_time = _parse_time(raw.get("timestamp") or raw.get("last_trade_time"), now)
        raw_trade = raw.get("last_trade_time")
        trade_time = _parse_time(raw_trade, now) if raw_trade else None
        if raw.get("duplicate_poll"):
            # Provider re-sent the identical quote payload: the feed is alive
            # (receipt time advances) but there is no new tick to aggregate.
            clean = _clean_symbol(symbol)
            self.health.record_quote(
                clean, at=event_time, received_at=now, last_trade_time=trade_time
            )
            return BarIngestResult(False, "duplicate", clean, duplicate=True)
        return self.ingest_tick(
            symbol, price_f, volume_f, event_time,
            received_time=now, last_trade_time=trade_time,
        )

    # ------------------------------------------------------------------
    # Periodic maintenance
    # ------------------------------------------------------------------
    def _ensure_plan(self, now: datetime) -> SessionPlan:
        current = _to_ist(now)
        ist_day: date = current.date()
        if self._plan is None or self._plan.trading_date != ist_day:
            self._plan = self._plan_for(current)
        return self._plan

    def _plan_for(self, when: datetime) -> SessionPlan:
        current = _to_ist(when)
        day = current.date()
        plan = self._day_plans.get(day)
        if plan is None:
            plan = build_session_plan(current, self.calendar)
            self._day_plans[day] = plan
        return plan

    def _write_heartbeat(self, now: datetime, initial: bool = False) -> WorkerStatus:
        lease = self._require_lease(now)
        plan = self._ensure_plan(now)
        self.aggregator.complete_due(now)
        snapshot = self.health.snapshot(self.symbols, now=now)
        if initial:
            status_label = "starting"
        elif not plan.is_trading_day:
            status_label = "closed"
        elif snapshot.state == HealthState.OK:
            status_label = "running"
        else:
            status_label = snapshot.state.value
        self.store.record_heartbeat(
            lease.owner_id,
            lease.fencing_token,
            status_label,
            detail="; ".join(snapshot.reasons) or plan.reason,
            now=now,
        )
        self._persist_health_transitions(snapshot, now)
        self.health.record_heartbeat(now)
        self._last_heartbeat_at = now
        return WorkerStatus(
            owner_id=lease.owner_id,
            fencing_token=lease.fencing_token,
            running=self._running,
            session=plan,
            health=snapshot,
            heartbeat=True,
            ingested_ticks=self._ingested_ticks,
            completed_bars=self.aggregator.stats["bars_completed"],
        )

    def _persist_health_transitions(self, snapshot: HealthSnapshot, now: datetime) -> None:
        current = set(snapshot.reasons)
        for reason in sorted(current - self._active_reasons):
            kind = (
                "feed_silence" if reason == "feed silent"
                else "stale_quotes" if "stale" in reason
                else "missing_quotes" if "without quotes" in reason
                else "heartbeat" if "heartbeat" in reason
                else "health"
            )
            self.health.record_incident(kind, reason, at=now)
            self.store.record_incident(kind, reason, at=now)
        for reason in sorted(self._active_reasons - current):
            self.store.record_incident("health_recovered", reason, at=now)
        self._active_reasons = current

    def heartbeat(self, now: Optional[datetime] = None) -> WorkerStatus:
        return self._write_heartbeat(now or self.clock())

    # ------------------------------------------------------------------
    # Provider integration: warm-up and post-close reconciliation
    # ------------------------------------------------------------------
    async def warmup(
        self,
        client: Any,
        *,
        now: Optional[datetime] = None,
        required_bars: int = 200,
        lookback_days: int = 10,
    ) -> Dict[str, Dict[str, Any]]:
        """Load completed provider history into this worker's aggregator."""
        from .upstox_adapter import warmup_experiment

        current = now or self.clock()
        report = await warmup_experiment(
            client,
            self.symbols,
            now=current,
            required_bars=required_bars,
            lookback_days=lookback_days,
            aggregator=self.aggregator,
        )
        for symbol, info in report.items():
            if info.get("error"):
                self.store.record_incident("warmup_error", "%s: %s" % (symbol, info["error"]), symbol=symbol, at=current)
            elif not info.get("warmed_up"):
                self.store.record_incident(
                    "warmup_incomplete",
                    "%s loaded %d/%d bars" % (symbol, info.get("loaded", 0), info.get("required", required_bars)),
                    symbol=symbol,
                    at=current,
                )
        return report

    async def reconcile(
        self,
        client: Any,
        session_date: Optional[date] = None,
        *,
        now: Optional[datetime] = None,
        price_tolerance: float = 0.0,
        volume_tolerance: float = 0.0,
    ):
        """Fetch provider history for a session, reconcile bars and persist it."""
        from .reconcile import reconcile_session
        from .upstox_adapter import clean_symbol

        current = now or self.clock()
        day = session_date or self._ensure_plan(current).trading_date
        provider: Dict[str, List[Dict[str, Any]]] = {}
        for symbol in self.symbols:
            try:
                candles = await client.get_candles(
                    symbol,
                    interval="5minute",
                    from_date=day.isoformat(),
                    to_date=day.isoformat(),
                )
                provider[clean_symbol(symbol)] = list(candles or [])
            except Exception as exc:
                provider[clean_symbol(symbol)] = []
                self.store.record_incident(
                    "reconcile_error", "%s: %s" % (symbol, exc), symbol=symbol, at=current
                )
        report = reconcile_session(
            self.aggregator,
            provider,
            day,
            price_tolerance=price_tolerance,
            volume_tolerance=volume_tolerance,
        )
        if not report.ok:
            self.store.record_incident(
                "reconciliation_mismatch",
                "%d mismatch(es), %d missing, %d extra"
                % (len(report.mismatches), len(report.missing_from_ours), len(report.extra_in_ours)),
                at=current,
            )
        self.store.record_reconciliation(report, at=current)
        return report

    # ------------------------------------------------------------------
    # Run loop
    # ------------------------------------------------------------------
    async def run(
        self,
        quote_source: QuoteSource,
        *,
        poll_interval_seconds: float = 1.0,
        max_iterations: Optional[int] = None,
        stop_at: Optional[datetime] = None,
        release_on_exit: bool = True,
        sleep: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        """Poll quotes, ingest ticks and heartbeat until stopped/cancelled.

        ``stop_at`` ends the loop cleanly at the session close; the lease is
        released in ``finally`` so the next session can acquire it.
        """
        self._stop_event = asyncio.Event()
        if self._lease is None:
            self.start()
        iterations = 0
        boundary = _to_ist(stop_at) if stop_at is not None else None
        try:
            while not self._stop_event.is_set():
                now = self.clock()
                if boundary is not None and _to_ist(now) >= boundary:
                    # Close any bar that ends at the boundary (e.g. 15:25-15:30).
                    self.aggregator.complete_due(now)
                    break
                lease = self._lease
                if lease is None:
                    raise LeaseLostError("worker lease missing")
                if not self.store.renew_lease(lease.owner_id, lease.fencing_token, self.lease_ttl_seconds, now=now):
                    self._running = False
                    raise LeaseLostError("worker lease could not be renewed")
                quotes = await quote_source(self.symbols)
                now = self.clock()
                self._require_lease(now)
                if boundary is not None and _to_ist(now) >= boundary:
                    self.aggregator.complete_due(boundary)
                    break
                for symbol, raw in (quotes or {}).items():
                    if isinstance(raw, dict):
                        self.ingest_quote(symbol, raw, received_time=now)
                self.aggregator.complete_due(now)
                if self.quote_hook is not None:
                    self.quote_hook(quotes or {}, now)
                if self.cycle_hook is not None:
                    self.cycle_hook(now)
                self._write_heartbeat(now)
                iterations += 1
                if max_iterations is not None and iterations >= max_iterations:
                    break
                await (sleep or asyncio.sleep)(max(0.0, poll_interval_seconds))
        finally:
            self._running = False
            if release_on_exit and self._lease is not None:
                self.store.release_lease(self._lease.owner_id, self._lease.fencing_token)
                self._lease = None
