"""Tests for watchdog, preflight checks and unattended day orchestration."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime, time, timedelta

from core.experiment import (
    Alert,
    BarAggregator,
    CompositeAlertSink,
    DayReport,
    ExperimentConfig,
    ExperimentService,
    ExperimentStore,
    ExperimentWatchdog,
    FileAlertSink,
    PreflightReport,
    read_alerts,
    run_preflight,
)
from core.experiment.health import HealthState
from core.experiment.service import load_universe_file
from core.experiment.session import build_session_plan
from core.experiment.worker import ExperimentWorker
from core.trader_core.calendar import IST


def ist(y, m, d, hh=0, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=IST)


def make_candles(day, count=75):
    start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST)
    rows = []
    for i in range(count):
        ts = start + timedelta(minutes=5 * i)
        rows.append({
            "timestamp": ts.isoformat(),
            "open": 100.0 + i, "high": 101.0 + i,
            "low": 99.0 + i, "close": 100.5 + i,
            "volume": 1000 + i,
        })
    return rows


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
def test_file_alert_sink_appends_json_lines(tmp_path):
    path = str(tmp_path / "nested" / "alerts.jsonl")
    sink = FileAlertSink(path)
    first = Alert(at=ist(2026, 12, 16, 9, 0), kind="test", detail="one")
    second = Alert(at=ist(2026, 12, 16, 9, 1), kind="test", detail="two", severity="critical")
    sink(first)
    sink(second)
    saved = read_alerts(path)
    assert [a["detail"] for a in saved] == ["one", "two"]
    assert saved[1]["severity"] == "critical"


def test_composite_sink_survives_one_failing_sink():
    received = []

    def broken(alert):
        raise RuntimeError("sink down")

    sink = CompositeAlertSink(broken, received.append)
    sink(Alert(at=ist(2026, 12, 16, 9, 0), kind="test", detail="still delivered"))
    assert len(received) == 1


# ---------------------------------------------------------------------------
# Watchdog
# ---------------------------------------------------------------------------
def test_watchdog_alerts_missing_worker_once_and_recovers(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    t0 = ist(2026, 12, 16, 9, 30)
    watchdog = ExperimentWatchdog(
        store,
        alert_sink=alerts.append,
        max_heartbeat_age_seconds=15,
        monitor_window=None,
        clock=lambda: t0,
    )
    first = watchdog.check(t0)
    assert first.in_window is True and first.healthy is False
    kinds = {a.kind for a in first.alerts}
    assert {"lease_missing", "heartbeat_missing"} <= kinds
    assert len(alerts) == len(first.alerts)

    # Repeat check with same problems does not spam alerts.
    second = watchdog.check(t0 + timedelta(seconds=1))
    assert second.alerts == [] and second.healthy is False

    # Worker takes over and heartbeats: watchdog reports recovery.
    store.acquire_lease("worker-a", 60, now=t0)
    store.record_heartbeat("worker-a", 1, "running", now=t0 + timedelta(seconds=2))
    third = watchdog.check(t0 + timedelta(seconds=3))
    assert third.healthy is True
    assert set(third.recovered) == {"lease_missing", "heartbeat_missing"}
    assert any(a.kind == "watchdog_recovered" for a in third.alerts)
    assert len([a for a in alerts if a.kind == "watchdog_recovered"]) == 2
    fourth = watchdog.check(t0 + timedelta(seconds=4))
    assert fourth.alerts == [] and fourth.healthy is True
    store.close()


def test_watchdog_detects_stale_heartbeat_expired_lease_and_degraded(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    t0 = ist(2026, 12, 16, 10, 0)
    watchdog = ExperimentWatchdog(
        store,
        alert_sink=alerts.append,
        max_heartbeat_age_seconds=15,
        monitor_window=None,
        clock=lambda: t0,
    )
    store.acquire_lease("worker-a", 60, now=t0)
    store.record_heartbeat("worker-a", 1, "running", now=t0)
    assert watchdog.check(t0 + timedelta(seconds=5)).healthy is True

    stale = watchdog.check(t0 + timedelta(seconds=20))
    assert stale.healthy is False
    assert {a.kind for a in stale.alerts} == {"heartbeat_stale"}

    # Expired lease with a fresh heartbeat from another owner is flagged.
    store2 = ExperimentStore(str(tmp_path / "k2.db"))
    store2.acquire_lease("worker-b", 10, now=t0)
    store2.record_heartbeat("worker-b", 1, "running", now=t0)
    wd2 = ExperimentWatchdog(
        store2, alert_sink=alerts.append, max_heartbeat_age_seconds=15, monitor_window=None
    )
    expired = wd2.check(t0 + timedelta(seconds=20))
    assert "lease_expired" in {a.kind for a in expired.alerts}

    # Degraded heartbeat alert carries status detail.
    store.record_heartbeat("worker-a", 1, "degraded", detail="feed silent", now=t0 + timedelta(seconds=21))
    degraded = watchdog.check(t0 + timedelta(seconds=22))
    assert any(a.kind == "worker_degraded" and "feed silent" in a.detail for a in degraded.alerts)
    store.close()
    store2.close()


def test_watchdog_window_respects_calendar_and_time(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    watchdog = ExperimentWatchdog(
        store,
        alert_sink=alerts.append,
        monitor_window=(time(9, 15), time(15, 30)),
        monitor_trading_days_only=True,
    )
    after_close = watchdog.check(ist(2026, 12, 16, 15, 31))
    assert after_close.in_window is False and after_close.healthy is True
    weekend = watchdog.check(ist(2026, 12, 19, 10, 0))
    assert weekend.in_window is False
    holiday = watchdog.check(ist(2026, 12, 25, 10, 0))
    assert holiday.in_window is False
    assert alerts == []
    store.close()


def test_watchdog_store_error_is_alerted(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    store.close()
    alerts = []
    watchdog = ExperimentWatchdog(store, alert_sink=alerts.append, monitor_window=None)
    report = watchdog.check(ist(2026, 12, 16, 10, 0))
    assert report.healthy is False
    assert any(a.kind == "store_error" for a in report.alerts)


def test_watchdog_async_loop(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    calls = []
    watchdog = ExperimentWatchdog(
        store,
        alert_sink=calls.append,
        monitor_window=None,
        clock=lambda: ist(2026, 12, 16, 10, 0),
    )
    asyncio.run(watchdog.run(interval_seconds=0, max_iterations=2))
    assert len(calls) >= 2  # two iterations, deduped warnings
    assert watchdog.last_report is not None and watchdog.last_report.in_window
    store.close()


# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------
class PreflightClient:
    def __init__(self, history_map=None, authenticated=True):
        self.is_authenticated = authenticated
        self.history_map = history_map or {}
        self.candle_calls = []

    def resolve_instrument_key(self, symbol):
        mapping = {
            "RELIANCE": "NSE_EQ|INE002A01018",
            "TCS": "NSE_EQ|INE467B01029",
            "BADSYM": "NSE_EQ|NOT_AN_ISIN",
        }
        return mapping.get(symbol, "NSE_EQ|INE002A01018")

    async def get_candles(self, symbol, interval="5minute", to_date=None, from_date=None):
        self.candle_calls.append((symbol, interval, to_date, from_date))
        if symbol in self.history_map:
            value = self.history_map[symbol]
            if isinstance(value, Exception):
                raise value
            return value
        return (
            make_candles(date(2026, 12, 11))
            + make_candles(date(2026, 12, 14))
            + make_candles(date(2026, 12, 15))
        )


def test_preflight_passes_and_loads_warmup(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    agg = BarAggregator()
    now = ist(2026, 12, 16, 8, 55)
    report = asyncio.run(
        run_preflight(
            PreflightClient(),
            ["RELIANCE", "TCS.NS"],
            store,
            now=now,
            alert_sink=alerts.append,
            aggregator=agg,
        )
    )
    assert isinstance(report, PreflightReport)
    assert report.ready is True and report.trading_day is True
    checked = {c.name: c.ok for c in report.checks}
    assert checked == {
        "clock": True, "session": True, "credentials": True, "universe": True,
        "instruments": True, "alerts": True, "warmup": True, "database": True,
    }
    assert report.warmup["RELIANCE"]["loaded"] == 225
    assert agg.is_warmed_up("RELIANCE", required=200)
    assert alerts == []
    reasons = [i["kind"] for i in store.list_incidents()]
    assert "preflight_ok" in reasons
    store.close()


def test_preflight_blocks_on_bad_credentials_instrument_and_warmup(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    now = ist(2026, 12, 16, 8, 55)
    bad_auth = asyncio.run(
        run_preflight(
            PreflightClient(authenticated=False),
            ["RELIANCE"],
            store,
            now=now,
            alert_sink=alerts.append,
        )
    )
    assert bad_auth.ready is False
    assert bad_auth.check("credentials").ok is False
    assert any(kind == "preflight_failed" for kind in [i["kind"] for i in store.list_incidents()])
    assert [a.kind for a in alerts] == ["preflight_failed"]

    bad_instrument = asyncio.run(
        run_preflight(
            PreflightClient(),
            ["RELIANCE", "BADSYM"],
            store,
            now=now,
            alert_sink=alerts.append,
        )
    )
    assert bad_instrument.ready is False
    assert bad_instrument.check("instruments").ok is False

    short_history = asyncio.run(
        run_preflight(
            PreflightClient(history_map={"TCS": make_candles(date(2026, 12, 15), count=10)}),
            ["TCS"],
            store,
            now=now,
            alert_sink=alerts.append,
        )
    )
    assert short_history.ready is False
    assert short_history.check("warmup").ok is False
    assert "10/200" in short_history.check("warmup").detail

    provider_error = asyncio.run(
        run_preflight(
            PreflightClient(history_map={"TCS": RuntimeError("upstox timeout")}),
            ["TCS"],
            store,
            now=now,
            alert_sink=alerts.append,
        )
    )
    assert provider_error.ready is False
    assert "upstox timeout" in provider_error.check("warmup").detail
    store.close()


def test_preflight_closed_day_and_special_session(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    weekend = asyncio.run(
        run_preflight(
            PreflightClient(),
            ["RELIANCE"],
            store,
            now=ist(2026, 12, 19, 8, 55),
            alert_sink=alerts.append,
        )
    )
    assert weekend.ready is False and weekend.trading_day is False
    assert weekend.check("session").ok is False
    assert alerts == []
    assert "preflight_closed" in [i["kind"] for i in store.list_incidents()]

    special = asyncio.run(
        run_preflight(
            PreflightClient(),
            ["RELIANCE"],
            store,
            now=ist(2026, 11, 8, 8, 55),
            alert_sink=alerts.append,
        )
    )
    assert special.trading_day is True and special.entries_allowed is False
    assert special.ready is False
    assert "validated schedule" in special.check("session").detail
    assert alerts == []
    store.close()


# ---------------------------------------------------------------------------
# Worker session-window gating and stop boundary
# ---------------------------------------------------------------------------
def test_worker_rejects_ticks_outside_regular_session(tmp_path):
    clock_now = [ist(2026, 12, 16, 9, 15)]
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    worker = ExperimentWorker(
        ["RELIANCE"], store=store, owner_id="worker-a", clock=lambda: clock_now[0],
        lease_ttl_seconds=36000.0,
    )
    worker.start(now=ist(2026, 12, 16, 9, 15))
    before_open = worker.ingest_tick(
        "RELIANCE", 100.0, 1, ist(2026, 12, 16, 9, 14, 59),
        received_time=ist(2026, 12, 16, 9, 15),
    )
    assert before_open.accepted is False and before_open.reason == "outside session"
    accepted = worker.ingest_tick(
        "RELIANCE", 100.0, 1, ist(2026, 12, 16, 9, 15),
        received_time=ist(2026, 12, 16, 9, 15),
    )
    assert accepted.accepted is True
    after_close = worker.ingest_tick(
        "RELIANCE", 100.0, 1, ist(2026, 12, 16, 15, 30, 1),
        received_time=ist(2026, 12, 16, 15, 30, 2),
    )
    assert after_close.accepted is False
    assert worker.ingested_ticks == 1
    worker.stop()
    store.close()


# ---------------------------------------------------------------------------
# Full unattended day orchestration with fake clock/provider
# ---------------------------------------------------------------------------
def _minute_index(dt):
    start = dt.replace(hour=9, minute=15, second=0, microsecond=0)
    return int((dt - start).total_seconds() // 60)


def _tick_price(minute_index):
    return 100.0 + (minute_index % 20) * 0.5


def _today_candles(day):
    start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST)
    candles = []
    for bucket in range(75):
        prices = [_tick_price(bucket * 5 + j) for j in range(5)]
        ts = start + timedelta(minutes=5 * bucket)
        candles.append({
            "timestamp": ts.isoformat(),
            "open": prices[0],
            "high": max(prices),
            "low": min(prices),
            "close": prices[-1],
            "volume": 5.0,
        })
    return candles


class DayClient:
    def __init__(self, now_holder):
        self.now_holder = now_holder
        self.is_authenticated = True
        self.quote_calls = 0
        self.candle_calls = []

    def resolve_instrument_key(self, symbol):
        return {
            "RELIANCE": "NSE_EQ|INE002A01018",
            "TCS": "NSE_EQ|INE467B01029",
        }.get(symbol, "NSE_EQ|INE002A01018")

    async def get_quotes(self, symbols):
        self.quote_calls += 1
        now = self.now_holder[0]
        minute = _minute_index(now)
        price = _tick_price(minute)
        return {
            symbol: {
                "symbol": symbol,
                "last_price": price,
                "volume": minute + 1,  # cumulative: increments by 1 per minute
                "timestamp": now.isoformat(),
                "last_trade_time": now.isoformat(),
            }
            for symbol in symbols
        }

    async def get_candles(self, symbol, interval="5minute", to_date=None, from_date=None):
        self.candle_calls.append((symbol, interval, to_date, from_date))
        if to_date == from_date:
            return _today_candles(date.fromisoformat(to_date))
        return (
            make_candles(date(2026, 12, 11))
            + make_candles(date(2026, 12, 14))
            + make_candles(date(2026, 12, 15))
        )


class FakeClock:
    def __init__(self, start):
        self.now = [start]

    def __call__(self):
        return self.now[0]

    async def sleep(self, seconds):
        self.now[0] = self.now[0] + timedelta(seconds=seconds)


def test_service_runs_full_day_and_reconciles(tmp_path):
    clock = FakeClock(ist(2026, 12, 16, 8, 55))
    client = DayClient(clock.now)
    alerts = []
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    config = ExperimentConfig(
        symbols=["RELIANCE", "TCS"],
        db_path=str(tmp_path / "experiment.db"),
        poll_interval_seconds=60.0,
        lease_ttl_seconds=600.0,
        owner_id="test-worker",
    )
    service = ExperimentService(
        config,
        client=client,
        store=store,
        alert_sink=alerts.append,
        clock=clock,
        sleeper=clock.sleep,
    )
    report = asyncio.run(service.run_day(date(2026, 12, 16)))
    assert isinstance(report, DayReport)
    assert report.skipped_reason is None
    assert report.error is None, report.error
    assert report.preflight is not None and report.preflight.ready is True
    assert report.ticks_ingested == 375 * 2
    assert report.completed_bars == 75 * 2
    assert report.reconciliation is not None and report.reconciliation.ok is True
    assert report.reconciliation.checked_bars == 75 * 2
    assert client.quote_calls == 375
    assert clock.now[0] == ist(2026, 12, 16, 15, 35)
    # Worker lease is released after the session.
    assert store.current_lease() is None
    # Daily summary is emitted even with no trades (Stage 2).
    summaries = [a for a in alerts if a.kind == "daily_summary"]
    assert len(summaries) == 1
    assert "ticks=750" in summaries[0].detail
    assert "reconcile=ok" in summaries[0].detail
    assert report.to_dict()["reconciliation"]["ok"] is True
    store.close()


def test_validation_day_records_depth_without_orders(tmp_path):
    from core.experiment.ledger import ExperimentLedger

    class DepthClient(DayClient):
        async def get_quotes(self, symbols):
            data = await super().get_quotes(symbols)
            data["TCS"]["depth"] = {
                "buy": [{"price": 100, "quantity": 100}],
                "sell": [{"price": 100.05, "quantity": 100}],
            }
            return data

    clock = FakeClock(ist(2026, 12, 16, 8, 55))
    path = str(tmp_path / "validation.db")
    config = ExperimentConfig(symbols=["TCS", "RELIANCE"], db_path=path, validation_only=True,
                              poll_interval_seconds=60, lease_ttl_seconds=600)
    alerts = []
    service = ExperimentService(config, client=DepthClient(clock.now), clock=clock,
                                sleeper=clock.sleep, alert_sink=alerts.append)
    report = asyncio.run(service.run_day())
    assert not report.error
    coverage = report.experiment["depth_coverage"]
    assert len(coverage) == 75
    assert coverage["09:15"] == coverage["12:00"] == coverage["15:25"] == 1
    assert any(a.kind == "depth_coverage" and "75/150" in a.detail for a in alerts)
    db = ExperimentLedger(path, read_only=True)
    assert db.get_account()["mode"] == "validation"
    assert db.review()["recent"][0]["scans"] == 132
    assert not db.list_orders() and not db.list_fills()
    db.close()
    service.store.close()


def test_service_skips_holiday_and_blocks_failed_preflight(tmp_path):
    clock = FakeClock(ist(2026, 12, 19, 8, 55))
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    alerts = []
    config = ExperimentConfig(
        symbols=["RELIANCE"],
        db_path=str(tmp_path / "experiment.db"),
        poll_interval_seconds=60.0,
    )
    service = ExperimentService(
        config,
        client=DayClient(clock.now),
        store=store,
        alert_sink=alerts.append,
        clock=clock,
        sleeper=clock.sleep,
    )
    holiday = asyncio.run(service.run_day(date(2026, 12, 19)))
    assert holiday.skipped_reason == "exchange closed"
    assert holiday.preflight is None and alerts == []

    # Trading day but warm-up incomplete -> no worker session, summary emitted.
    clock2 = FakeClock(ist(2026, 12, 16, 8, 55))

    class ShortHistoryClient(DayClient):
        async def get_candles(self, symbol, interval="5minute", to_date=None, from_date=None):
            if to_date == from_date:
                return _today_candles(date.fromisoformat(to_date))
            return make_candles(date(2026, 12, 15), count=10)

    service2 = ExperimentService(
        config,
        client=ShortHistoryClient(clock2.now),
        store=store,
        alert_sink=alerts.append,
        clock=clock2,
        sleeper=clock2.sleep,
    )
    failed = asyncio.run(service2.run_day(date(2026, 12, 16)))
    assert failed.error == "preflight failed"
    assert failed.ticks_ingested == 0
    assert any(a.kind == "preflight_failed" for a in alerts)
    assert any(a.kind == "daily_summary" and "preflight=failed" in a.detail for a in alerts)
    assert clock2.now[0] == ist(2026, 12, 16, 8, 55)  # never advanced to session
    store.close()


def test_config_loaded_from_dated_universe_file(tmp_path, monkeypatch):
    path = tmp_path / "universe.json"
    path.write_text(json.dumps({"date": "2026-12-16", "symbols": ["RELIANCE.NS", " tcs "]}))

    loaded = load_universe_file(str(path))
    assert loaded == {"date": "2026-12-16", "symbols": ["RELIANCE", "TCS"]}

    monkeypatch.delenv("EXPERIMENT_SYMBOLS", raising=False)
    monkeypatch.setenv("EXPERIMENT_UNIVERSE_FILE", str(path))
    monkeypatch.setenv("EXPERIMENT_DB_PATH", str(tmp_path / "custom.db"))
    config = ExperimentConfig.from_env()
    assert config.symbols == ["RELIANCE", "TCS"]
    assert config.universe_as_of == "2026-12-16"
    assert config.db_path == str(tmp_path / "custom.db")
    assert config.preflight_time == time(8, 55)
    assert config.reconcile_time == time(15, 35)
