"""Unattended daily orchestration for the paper-trading experiment.

One service process runs the experiment independently of the web app and any
browser:

* 08:55 IST preflight (clock, calendar, credentials, instruments, database,
  alerts) and 200-bar warm-up,
* 09:15-15:30 IST worker lease + streaming quote ingestion + heartbeat,
* post-close bar reconciliation persisted to the durable store,
* daily summary alert (also on zero-trade / failed days).

The independent watchdog lives in ``watchdog.py`` and runs as its own process.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional

from core.trader_core.calendar import IST, ExchangeCalendar, get_default_calendar

from .alerts import Alert, AlertSink, configured_sink
from .bars import BarAggregator
from .engine import ExperimentEngine
from .execution import quote_from_raw
from .ledger import ExperimentLedger
from .preflight import PreflightReport, run_preflight
from .reconcile import ReconcileReport
from .session import SessionPlan, build_session_plan
from .state import ExperimentStore, LeaseLostError
from .upstox_adapter import UpstoxQuoteSource, clean_symbol
from .worker import ExperimentWorker

logger = logging.getLogger(__name__)

Sleeper = Callable[[float], Awaitable[None]]


def _to_ist(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


def default_nifty50_symbols() -> List[str]:
    """Current NIFTY 50 cash-equity universe bundled with the app."""
    from core.data_fetcher import NIFTY50_SYMBOLS

    return [clean_symbol(s) for s in NIFTY50_SYMBOLS]


def load_universe_file(path: str) -> Dict[str, Any]:
    """Load a dated universe file: {"date": "YYYY-MM-DD", "symbols": [...]}."""
    import json

    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("universe file must contain a JSON object")
    raw_symbols = payload.get("symbols") or payload.get("universe")
    if not isinstance(raw_symbols, list) or not raw_symbols:
        raise ValueError("universe file has no non-empty 'symbols' list")
    symbols = [clean_symbol(s) for s in raw_symbols if str(s).strip()]
    if not symbols:
        raise ValueError("universe file symbols are all empty")
    return {"date": payload.get("date") or payload.get("as_of"), "symbols": symbols}


def _parse_time(value: str, fallback: time) -> time:
    try:
        hour, minute = str(value).strip().split(":")[:2]
        return time(int(hour), int(minute))
    except Exception:
        return fallback


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class ExperimentConfig:
    symbols: List[str] = field(default_factory=list)
    db_path: str = "data/experiment/experiment.db"
    alert_log_path: str = "data/experiment/alerts.jsonl"
    poll_interval_seconds: float = 1.0
    lease_ttl_seconds: float = 30.0
    heartbeat_interval_seconds: float = 5.0
    warmup_required_bars: int = 200
    warmup_lookback_days: int = 10
    preflight_time: time = time(8, 55)
    reconcile_time: time = time(15, 35)
    watchdog_interval_seconds: float = 5.0
    watchdog_max_heartbeat_age_seconds: float = 20.0
    owner_id: Optional[str] = None
    universe_as_of: Optional[str] = None
    validation_only: bool = False

    def __post_init__(self) -> None:
        cleaned: List[str] = []
        seen = set()
        for raw in self.symbols:
            sym = clean_symbol(raw)
            if sym and sym not in seen:
                seen.add(sym)
                cleaned.append(sym)
        self.symbols = cleaned

    @classmethod
    def from_env(cls) -> "ExperimentConfig":
        env_symbols = os.getenv("EXPERIMENT_SYMBOLS", "").strip()
        universe_as_of: Optional[str] = None
        if env_symbols:
            symbols = [clean_symbol(s) for s in env_symbols.split(",") if s.strip()]
        else:
            universe_file = os.getenv("EXPERIMENT_UNIVERSE_FILE", "data/experiment/universe.json")
            if universe_file and os.path.exists(universe_file):
                loaded = load_universe_file(universe_file)
                symbols = loaded["symbols"]
                universe_as_of = loaded.get("date")
            else:
                symbols = default_nifty50_symbols()
        return cls(
            symbols=symbols,
            db_path=os.getenv("EXPERIMENT_DB_PATH", "data/experiment/experiment.db"),
            alert_log_path=os.getenv("EXPERIMENT_ALERT_LOG", "data/experiment/alerts.jsonl"),
            poll_interval_seconds=_env_float("EXPERIMENT_POLL_INTERVAL", 1.0),
            lease_ttl_seconds=_env_float("EXPERIMENT_LEASE_TTL", 30.0),
            heartbeat_interval_seconds=_env_float("EXPERIMENT_HEARTBEAT", 5.0),
            warmup_required_bars=_env_int("EXPERIMENT_WARMUP_BARS", 200),
            warmup_lookback_days=_env_int("EXPERIMENT_WARMUP_LOOKBACK_DAYS", 10),
            preflight_time=_parse_time(os.getenv("EXPERIMENT_PREFLIGHT_TIME", "08:55"), time(8, 55)),
            reconcile_time=_parse_time(os.getenv("EXPERIMENT_RECONCILE_TIME", "15:35"), time(15, 35)),
            watchdog_interval_seconds=_env_float("EXPERIMENT_WATCHDOG_INTERVAL", 5.0),
            watchdog_max_heartbeat_age_seconds=_env_float(
                "EXPERIMENT_WATCHDOG_MAX_HEARTBEAT_AGE", 20.0
            ),
            owner_id=os.getenv("EXPERIMENT_OWNER_ID") or None,
            universe_as_of=universe_as_of,
            validation_only=os.getenv("EXPERIMENT_VALIDATION_ONLY") == "1",
        )


@dataclass
class DayReport:
    trading_date: date
    skipped_reason: Optional[str] = None
    preflight: Optional[PreflightReport] = None
    ticks_ingested: int = 0
    completed_bars: int = 0
    reconciliation: Optional[ReconcileReport] = None
    error: Optional[str] = None
    experiment: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trading_date": self.trading_date.isoformat(),
            "skipped_reason": self.skipped_reason,
            "preflight": self.preflight.to_dict() if self.preflight else None,
            "ticks_ingested": self.ticks_ingested,
            "completed_bars": self.completed_bars,
            "reconciliation": self.reconciliation.to_dict() if self.reconciliation else None,
            "experiment": self.experiment,
            "error": self.error,
        }


class ExperimentService:
    """Day scheduler + supervision loop for the single paper worker."""

    def __init__(
        self,
        config: ExperimentConfig,
        *,
        client: Any = None,
        client_factory: Optional[Callable[[], Any]] = None,
        store: Optional[ExperimentStore] = None,
        calendar: Optional[ExchangeCalendar] = None,
        alert_sink: Optional[AlertSink] = None,
        clock: Optional[Callable[[], datetime]] = None,
        sleeper: Optional[Sleeper] = None,
    ) -> None:
        if not config.symbols:
            raise ValueError("experiment config has no symbols")
        self.config = config
        self._client = client
        self._client_factory = client_factory
        self.store = store or ExperimentStore(config.db_path)
        self.calendar = calendar or get_default_calendar()
        self.clock = clock or (lambda: datetime.now(IST))
        self.sleeper: Sleeper = sleeper or asyncio.sleep
        self.alert_sink: AlertSink = alert_sink or configured_sink(config.alert_log_path)
        self.owner_id = config.owner_id or "experiment-worker-%d" % os.getpid()

    def _now(self) -> datetime:
        return _to_ist(self.clock())

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if self._client_factory is not None:
            self._client = self._client_factory()
        else:
            from .market import MarketData

            self._client = MarketData()
        return self._client

    async def _wait_until(self, target: datetime) -> None:
        goal = _to_ist(target)
        while True:
            remaining = (goal - self._now()).total_seconds()
            if remaining <= 0:
                return
            await self.sleeper(remaining)

    def _emit(self, kind: str, detail: str, severity: str = "warning") -> None:
        alert = Alert(at=self._now(), kind=kind, detail=detail, severity=severity)
        try:
            self.alert_sink(alert)
        except Exception:  # pragma: no cover - never crash the session on alerts
            logger.exception("failed to deliver alert %s", kind)

    def _plan_for_day(self, day: date) -> SessionPlan:
        noon = datetime(day.year, day.month, day.day, 12, 0, 0, tzinfo=IST)
        return build_session_plan(noon, self.calendar)

    def _emit_summary(self, report: DayReport) -> None:
        pieces = ["date=%s" % report.trading_date.isoformat()]
        if report.skipped_reason:
            pieces.append("skipped=%s" % report.skipped_reason)
        if report.preflight is not None:
            pieces.append("preflight=%s" % ("ok" if report.preflight.ready else "failed"))
        pieces.append("ticks=%d" % report.ticks_ingested)
        pieces.append("bars=%d" % report.completed_bars)
        if report.reconciliation is not None:
            pieces.append(
                "reconcile=%s checked=%d mismatches=%d missing=%d extra=%d"
                % (
                    "ok" if report.reconciliation.ok else "failed",
                    report.reconciliation.checked_bars,
                    len(report.reconciliation.mismatches),
                    len(report.reconciliation.missing_from_ours),
                    len(report.reconciliation.extra_in_ours),
                )
            )
        if report.experiment:
            exp = report.experiment
            pieces.append(
                "buys=%d sells=%d open=%d fees=%.2f pnl=%.2f skipped=%d"
                % (
                    int(exp.get("buys", 0)),
                    int(exp.get("sells", 0)),
                    int(exp.get("open_positions", 0)),
                    float(exp.get("fees_paid", 0.0)),
                    float(exp.get("daily_pnl", 0.0)),
                    int(exp.get("signals_rejected", 0)),
                )
            )
            if exp.get("unresolved"):
                pieces.append("UNRESOLVED_POSITIONS")
        if report.error:
            pieces.append("error=%s" % report.error)
        severity = "info"
        if report.error or (report.reconciliation is not None and not report.reconciliation.ok):
            severity = "warning"
        self._emit("daily_summary", "; ".join(pieces), severity)

    # ------------------------------------------------------------------
    # One session day
    # ------------------------------------------------------------------
    async def run_day(
        self,
        day: Optional[date] = None,
        *,
        client: Any = None,
    ) -> DayReport:
        current = self._now()
        trading_date = day or current.date()
        plan = self._plan_for_day(trading_date)
        report = DayReport(trading_date=trading_date)
        if not plan.is_trading_day or plan.session_start is None or plan.session_end is None:
            report.skipped_reason = plan.reason
            if "calendar invalid" in plan.reason:
                self._emit("calendar_invalid", plan.reason, "critical")
            return report

        preflight_dt = datetime.combine(trading_date, self.config.preflight_time, tzinfo=IST)
        await self._wait_until(preflight_dt)
        active_client = client or self._get_client()
        from .market import MarketData, benchmark, constituents, NSE_LIST
        sectors = None
        source_name = "configured universe"
        if isinstance(active_client, MarketData):
            try:
                as_of, keys, sectors = await constituents(active_client, trading_date)
                self.config.symbols = sorted(keys)
                self.config.universe_as_of = as_of
                source_name = NSE_LIST
                received = await active_client.get_quotes(self.config.symbols)
                missing = set(self.config.symbols) - set(received)
                if missing:
                    raise ValueError(f"Upstox quote access failed for {len(missing)} symbols; check token and permissions")
            except Exception as exc:
                report.error = f"market preflight failed: {exc}"
                self._emit("preflight_failed", report.error, "critical")
                self._emit_summary(report)
                return report
        aggregator = BarAggregator()
        preflight = await run_preflight(
            active_client,
            self.config.symbols,
            self.store,
            calendar=self.calendar,
            now=self._now(),
            alert_sink=self.alert_sink,
            aggregator=aggregator,
            required_bars=self.config.warmup_required_bars,
            lookback_days=self.config.warmup_lookback_days,
        )
        report.preflight = preflight
        if not preflight.ready:
            report.error = "preflight failed"
            self._emit_summary(report)
            return report

        await self._wait_until(plan.session_start)
        ledger = None

        bucket = None
        counts = {}
        missing_since = None
        warned = False

        def _on_quotes(quotes: Dict[str, Any], when: datetime) -> None:
            nonlocal bucket, counts, missing_since, warned
            engine.on_quotes(quotes, now=when)
            current_bucket = when.replace(minute=when.minute // 5 * 5).strftime("%H:%M")
            if bucket != current_bucket:
                if bucket is not None:
                    ledger.record_coverage(trading_date.isoformat(), bucket, counts, mappings)
                bucket, counts = current_bucket, {}
            fresh = 0
            for symbol, raw in quotes.items():
                q = quote_from_raw(symbol, raw, when)
                if q.two_sided and q.is_fresh(when) and not raw.get("duplicate_poll"):
                    counts[symbol] = counts.get(symbol, 0) + 1
                    fresh += 1
            if fresh:
                if warned:
                    self._emit("depth_recovered", f"Fresh depth for {fresh} symbols", "info")
                missing_since, warned = None, False
            else:
                missing_since = missing_since or when
                if not warned and (when - missing_since).total_seconds() >= 10:
                    self._emit("depth_missing", "No fresh two-sided depth for 10 seconds", "critical")
                    warned = True

        def _on_cycle(when: datetime) -> None:
            engine.on_cycle(when, aggregator=aggregator)

        worker = ExperimentWorker(
            self.config.symbols,
            store=self.store,
            calendar=self.calendar,
            aggregator=aggregator,
            owner_id=self.owner_id,
            lease_ttl_seconds=self.config.lease_ttl_seconds,
            heartbeat_interval_seconds=self.config.heartbeat_interval_seconds,
            clock=self.clock,
            quote_hook=_on_quotes,
            cycle_hook=_on_cycle,
        )
        source = UpstoxQuoteSource(active_client)
        try:
            lease = worker.start()
            ledger = ExperimentLedger(self.config.db_path)
            ledger.writer_allowed = lambda: self.store.verify_lease(
                lease.owner_id, lease.fencing_token, now=self._now()
            )
            mappings = {s: active_client.resolve_instrument_key(s) for s in self.config.symbols}
            engine = ExperimentEngine(
                ledger, self.config.symbols, store=self.store, calendar=self.calendar,
                instrument_keys=mappings,
                clock=self.clock, alert_sink=self.alert_sink, sector_map=sectors,
                mode="validation" if self.config.validation_only else "forward",
            )
            engine.prime_history(aggregator)
            engine.start_session(trading_date, now=self._now(), plan=plan)
            ledger.record_universe(
                self.config.symbols, as_of=self.config.universe_as_of,
                source=source_name, now=self._now(),
            )
            await worker.run(
                source,
                release_on_exit=False,
                poll_interval_seconds=self.config.poll_interval_seconds,
                stop_at=plan.session_end,
                sleep=self.sleeper,
            )
        except LeaseLostError as exc:
            report.error = "lease lost: %s" % exc
            self.store.record_incident("lease_lost", str(exc), at=self._now())
            self._emit("lease_lost", str(exc), "critical")
        except Exception as exc:
            report.error = "worker failed: %s" % exc
            self.store.record_incident("worker_failed", str(exc), at=self._now())
            self._emit("worker_failed", str(exc), "critical")
        finally:
            report.ticks_ingested = worker.ingested_ticks
            report.completed_bars = int(aggregator.stats.get("bars_completed", 0))
            try:
                if report.error:
                    self._emit_summary(report)
                    return report
                if bucket is not None:
                    ledger.record_coverage(trading_date.isoformat(), bucket, counts, mappings)
                summary = engine.end_session(now=self._now())
                coverage = ledger.coverage(trading_date.isoformat())
                if self.config.validation_only:
                    expected = 75 * len(self.config.symbols)
                    covered = sum(coverage.values())
                    self._emit("depth_coverage", f"{covered}/{expected} symbol-bars with fresh two-sided depth",
                               "info" if covered == expected else "warning")
                report.experiment = {
                    "depth_coverage": coverage,
                    "strategy_version": engine.strategy_version,
                    "open_positions": int(summary.get("open_positions", 0)),
                    "unresolved": bool(summary.get("unresolved")),
                    "metrics": summary.get("metrics", {}),
                    "counters": summary.get("counters", {}),
                    "buys": int(summary.get("counters", {}).get("buy_fills", 0)),
                    "sells": int(summary.get("counters", {}).get("sell_fills", 0)),
                    "fees_paid": float(summary.get("metrics", {}).get("fees_paid", 0.0)),
                    "daily_pnl": float(summary.get("metrics", {}).get("daily_pnl", 0.0)),
                    "signals_rejected": int(summary.get("counters", {}).get("signals_rejected", 0)),
                }
            except Exception as exc:
                logger.exception("experiment end-of-session failed")
                report.error = f"session close failed: {exc}"
                self.store.record_incident("session_close_failed", str(exc), at=self._now())
                self._emit("session_close_failed", str(exc), "critical")
            finally:
                worker.stop()
                if ledger is not None:
                    ledger.close()

        if report.error is None:
            reconcile_dt = datetime.combine(trading_date, self.config.reconcile_time, tzinfo=IST)
            await self._wait_until(reconcile_dt)
            if isinstance(active_client, MarketData):
                try:
                    prices = await benchmark(active_client, trading_date)
                    index_db = ExperimentLedger(self.config.db_path)
                    try:
                        index_db.record_benchmark(trading_date.isoformat(), *prices)
                    finally:
                        index_db.close()
                except Exception as exc:
                    self._emit("benchmark_unavailable", str(exc), "warning")
            try:
                report.reconciliation = await worker.reconcile(
                    active_client, trading_date, now=self._now()
                )
            except Exception as exc:
                report.error = "reconcile failed: %s" % exc
                self.store.record_incident("reconcile_failed", str(exc), at=self._now())
                self._emit("reconcile_failed", str(exc), "critical")
        self._emit_summary(report)
        return report

    # ------------------------------------------------------------------
    # Long-running supervisor loop
    # ------------------------------------------------------------------
    async def run_forever(
        self,
        *,
        max_days: Optional[int] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> List[DayReport]:
        reports: List[DayReport] = []
        attempts = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            now = self._now()
            today = now.date()
            cutoff = datetime.combine(today, self.config.reconcile_time, tzinfo=IST)
            candidate = today if now <= cutoff else today + timedelta(days=1)
            report = await self.run_day(candidate)
            reports.append(report)
            attempts += 1
            if max_days is not None and attempts >= max_days:
                break
            next_preflight = datetime.combine(
                candidate + timedelta(days=1), self.config.preflight_time, tzinfo=IST
            )
            await self._wait_until(next_preflight)
        return reports
