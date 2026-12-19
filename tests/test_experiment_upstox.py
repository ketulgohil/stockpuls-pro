"""Tests for the Upstox adapters, warm-up, reconciliation and store migration."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from core.experiment import (
    BarAggregator,
    ExperimentStore,
    ExperimentWorker,
    ReconcileReport,
    UpstoxQuoteSource,
    infer_volume_mode,
    reconcile_session,
    warmup_experiment,
)
from core.experiment.bars import VolumeMode
from core.experiment.health import HealthState
from core.trader_core.calendar import IST


def ist(y, m, d, hh=0, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=IST)


class FakeClient:
    def __init__(self, quotes=None, candles=None, quote_error=None, candle_errors=None, quotes_factory=None):
        self.quotes = quotes or {}
        self.candles = candles or {}
        self.quote_error = quote_error
        self.candle_errors = candle_errors or {}
        self.quotes_factory = quotes_factory
        self.quote_calls = 0
        self.candle_calls = []

    async def get_quotes(self, symbols):
        self.quote_calls += 1
        if self.quote_error is not None:
            raise self.quote_error
        if self.quotes_factory is not None:
            return self.quotes_factory(self.quote_calls, symbols)
        return self.quotes

    async def get_candles(self, symbol, interval="5minute", to_date=None, from_date=None):
        self.candle_calls.append((symbol, interval, to_date, from_date))
        if symbol in self.candle_errors:
            raise self.candle_errors[symbol]
        return self.candles.get(symbol, [])


def make_candles(day, count=75):
    start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST)
    rows = []
    for i in range(count):
        ts = start + timedelta(minutes=5 * i)
        rows.append({
            "timestamp": ts.isoformat(),
            "open": 100.0 + i,
            "high": 101.0 + i,
            "low": 99.0 + i,
            "close": 100.5 + i,
            "volume": 1000 + i,
        })
    return rows


# ---------------------------------------------------------------------------
# Quote source
# ---------------------------------------------------------------------------
def test_quote_source_normalizes_symbols_and_timestamps():
    ts = ist(2026, 12, 16, 10, 0, 1)
    client = FakeClient(quotes={
        "RELIANCE": {"symbol": "RELIANCE", "last_price": 1300.0, "volume": 5000, "timestamp": ts.isoformat()},
        "TCS.NS": {"last_price": "3500.5", "volume": 900, "timestamp": ts.isoformat()},
        "INFY": {"last_price": 1500.0, "volume": 0, "last_trade_time": ts.isoformat()},
    })
    source = UpstoxQuoteSource(client)
    result = asyncio.run(source(["RELIANCE", "TCS", "INFY"]))
    assert set(result) == {"RELIANCE", "TCS", "INFY"}
    assert result["RELIANCE"]["last_price"] == 1300.0
    assert result["TCS"]["last_price"] == "3500.5"
    assert result["RELIANCE"]["timestamp"] == ts
    assert source.successful_polls == 1 and source.failed_polls == 0


def test_quote_source_fails_closed_on_provider_error():
    errors = []
    client = FakeClient(quote_error=RuntimeError("upstox down"))
    source = UpstoxQuoteSource(client, on_error=errors.append)
    result = asyncio.run(source(["RELIANCE"]))
    assert result == {}
    assert source.failed_polls == 1
    assert "upstox down" in source.last_error
    assert len(errors) == 1


def test_quote_source_converts_cumulative_volume_and_preserves_trade_time():
    t0 = ist(2026, 12, 16, 10, 0, 0)
    call = {"n": 0}

    def factory(calls, symbols):
        ts = t0 + timedelta(seconds=calls - 1)
        volume = 5000 + (calls - 1) * 200
        return {
            "RELIANCE": {
                "symbol": "RELIANCE", "last_price": 1300.0 + calls, "volume": volume,
                "timestamp": ts.isoformat(), "last_trade_time": (ts - timedelta(seconds=1)).isoformat(),
            },
        }

    source = UpstoxQuoteSource(FakeClient(quotes_factory=factory))
    first = asyncio.run(source(["RELIANCE"]))["RELIANCE"]
    second = asyncio.run(source(["RELIANCE"]))["RELIANCE"]
    third = asyncio.run(source(["RELIANCE"]))["RELIANCE"]
    assert first["volume"] == 5000.0  # first poll carries all of today's volume
    assert second["volume"] == 200.0
    assert third["volume"] == 200.0
    assert third["raw_volume"] == 5400
    assert first["last_trade_time"] == t0 - timedelta(seconds=1)
    assert source.observed_mode("RELIANCE") == VolumeMode.CUMULATIVE
    assert source.volume_samples("RELIANCE") == [5000.0, 5200.0, 5400.0]


def test_quote_source_incremental_passthrough_and_missing_timestamp():
    t0 = ist(2026, 12, 16, 10, 0, 0)
    client = FakeClient(quotes={"TCS": {"last_price": 3500.0, "volume": 40}})
    source = UpstoxQuoteSource(client, provider_volume_mode=VolumeMode.INCREMENTAL)
    result = asyncio.run(source(["TCS"]))["TCS"]
    assert result["volume"] == 40.0
    assert result["timestamp"] is None  # worker falls back to local receipt time


def test_worker_runs_with_upstox_quote_source(tmp_path):
    now = [ist(2026, 12, 16, 9, 33, 0)]

    def clock():
        value = now[0]
        now[0] = value + timedelta(seconds=1)
        return value

    base = now[0]

    def factory(calls, symbols):
        ts = base + timedelta(seconds=calls - 1)
        return {
            "RELIANCE": {
                "symbol": "RELIANCE", "last_price": 1300.0 + calls,
                "volume": 5000 + calls * 100, "timestamp": ts.isoformat(),
            },
            "TCS": {
                "symbol": "TCS", "last_price": 3500.0 + calls,
                "volume": 900 + calls * 50, "timestamp": ts.isoformat(),
            },
        }

    client = FakeClient(quotes_factory=factory)
    source = UpstoxQuoteSource(client)
    worker = ExperimentWorker(
        ["RELIANCE", "TCS"],
        store=ExperimentStore(str(tmp_path / "experiment.db")),
        owner_id="worker-a",
        clock=clock,
    )
    asyncio.run(worker.run(source, poll_interval_seconds=0, max_iterations=3))
    assert client.quote_calls == 3
    assert worker._ingested_ticks == 6
    heartbeat = worker.store.latest_heartbeat()
    assert heartbeat["status"] == "running"
    # Live volume was converted to increments: first poll day-total, then 100/poll.
    rel = worker.aggregator.forming_bar("RELIANCE")
    assert rel is not None and rel.volume == 5100 + 100 + 100
    assert rel.last_received_at is not None


def test_worker_repeated_quote_is_live_feed_but_stale_quote(tmp_path):
    now = [ist(2026, 12, 16, 9, 34, 0)]
    ts = now[0]
    client = FakeClient(quotes={
        "RELIANCE": {"last_price": 1300.0, "volume": 5000, "timestamp": ts.isoformat()},
    })
    source = UpstoxQuoteSource(client)
    worker = ExperimentWorker(
        ["RELIANCE"],
        store=ExperimentStore(str(tmp_path / "experiment.db")),
        owner_id="worker-a",
        clock=lambda: now[0],
    )
    worker.start(now=now[0])
    first_quotes = asyncio.run(source(["RELIANCE"]))
    first = worker.ingest_quote("RELIANCE", first_quotes["RELIANCE"], received_time=now[0])
    assert first is not None and first.accepted is True
    for i in range(1, 7):
        now[0] = ts + timedelta(seconds=i)
        quotes = asyncio.run(source(["RELIANCE"]))
        # A repeated poll with the same event time/price is deduplicated as a tick.
        result = worker.ingest_quote("RELIANCE", quotes["RELIANCE"], received_time=now[0])
        assert result is not None and result.duplicate is True
        worker.heartbeat()
    status = worker.heartbeat()
    assert status.health.feed_silent is False
    assert status.health.state == HealthState.DEGRADED
    assert "RELIANCE" in status.health.stale_symbols
    assert worker._ingested_ticks == 1
    worker.stop()


# ---------------------------------------------------------------------------
# Warm-up
# ---------------------------------------------------------------------------
def test_warmup_loads_completed_regular_session_bars():
    # 08:55 on 2026-12-16: three prior sessions (Dec 11, 14, 15) are complete.
    now = ist(2026, 12, 16, 8, 55)
    history = make_candles(datetime(2026, 12, 11).date()) + make_candles(datetime(2026, 12, 14).date()) + make_candles(datetime(2026, 12, 15).date())
    duplicate = history[:3]
    invalid = [{
        "timestamp": ist(2026, 12, 15, 12, 0).isoformat(),
        "open": 100.0, "high": 90.0, "low": 110.0, "close": 95.0, "volume": 1,
    }]
    today_forming = [{
        "timestamp": ist(2026, 12, 16, 9, 15).isoformat(),
        "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1,
    }]
    outside_session = [{
        "timestamp": ist(2026, 12, 15, 9, 5).isoformat(),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1,
    }]
    client = FakeClient(candles={
        "RELIANCE": history + duplicate + invalid + today_forming + outside_session,
        "TCS": make_candles(datetime(2026, 12, 15).date())[:10],
    })
    agg = BarAggregator()
    report = asyncio.run(warmup_experiment(client, ["RELIANCE.NS", "TCS", "MISSING"], now=now, aggregator=agg, required_bars=200))

    assert report["RELIANCE"]["loaded"] == 225
    assert report["RELIANCE"]["warmed_up"] is True
    assert report["TCS"]["loaded"] == 10
    assert report["TCS"]["warmed_up"] is False
    assert report["MISSING"]["loaded"] == 0
    assert report["MISSING"]["warmed_up"] is False
    assert agg.is_warmed_up("RELIANCE", required=200)
    assert len(agg.completed_bars("RELIANCE")) == 225
    # Today's still-forming candle and out-of-session rows were excluded.
    assert all(bar.start.date().isoformat() == "2026-12-15" or bar.start.date() < datetime(2026, 12, 16).date() for bar in agg.completed_bars("RELIANCE"))
    assert all(bar.start.time().isoformat() != "09:05:00" for bar in agg.completed_bars("RELIANCE"))
    # Candle requests used the 5-minute interval and a date range.
    assert client.candle_calls[0][1] == "5minute"
    assert client.candle_calls[0][3] == "2026-12-06"


def test_warmup_error_on_one_symbol_does_not_block_others():
    now = ist(2026, 12, 16, 8, 55)
    client = FakeClient(
        candles={"RELIANCE": make_candles(datetime(2026, 12, 15).date())},
        candle_errors={"BADSYM": RuntimeError("not found")},
    )
    report = asyncio.run(warmup_experiment(client, ["RELIANCE", "BADSYM"], now=now, aggregator=BarAggregator()))
    assert report["RELIANCE"]["loaded"] == 75
    assert "not found" in report["BADSYM"]["error"]


def test_warmup_excludes_forming_bar_during_session():
    now = ist(2026, 12, 16, 10, 2)
    candles = make_candles(datetime(2026, 12, 16).date(), count=10)  # 09:15..10:00 starts
    client = FakeClient(candles={"RELIANCE": candles})
    agg = BarAggregator()
    report = asyncio.run(warmup_experiment(client, ["RELIANCE"], now=now, aggregator=agg))
    # 09:15..09:55 bars end by 10:00 and are complete; 10:00 ends 10:05 -> excluded.
    assert report["RELIANCE"]["loaded"] == 9
    assert agg.completed_bars("RELIANCE")[-1].start.strftime("%H:%M") == "09:55"


def test_infer_volume_mode_live_samples():
    assert infer_volume_mode([100, 150, 220]) == VolumeMode.CUMULATIVE
    assert infer_volume_mode([100, 40, 25]) == VolumeMode.INCREMENTAL


# ---------------------------------------------------------------------------
# Reconciliation
# ---------------------------------------------------------------------------
def test_reconcile_session_detects_mismatches_gaps_and_extras(tmp_path):
    day = datetime(2026, 12, 16).date()
    base = ist(2026, 12, 16, 9, 15)
    agg = BarAggregator()
    # Ours: 09:15 bar o100 h101 l99 c99 v20; 09:20 bar o102 h102 l102 c102 v7;
    # 09:25 bar o103 h103 l103 c103 v3.
    agg.ingest("RELIANCE", 100.0, 10, base + timedelta(seconds=1))
    agg.ingest("RELIANCE", 101.0, 5, base + timedelta(seconds=30))
    agg.ingest("RELIANCE", 99.0, 5, base + timedelta(seconds=60))
    agg.ingest("RELIANCE", 102.0, 7, base + timedelta(minutes=5, seconds=1))
    agg.ingest("RELIANCE", 103.0, 3, base + timedelta(minutes=10, seconds=1))
    agg.complete_due(base + timedelta(minutes=15, seconds=1))

    # Provider: 09:15 matches; 09:20 high differs (104 vs 102); 09:25 absent;
    # 09:30 present only in provider.
    provider = {
        "RELIANCE": [
            {"timestamp": ist(2026, 12, 16, 9, 15).isoformat(), "open": 100.0, "high": 101.0, "low": 99.0, "close": 99.0, "volume": 20},
            {"timestamp": ist(2026, 12, 16, 9, 20).isoformat(), "open": 102.0, "high": 104.0, "low": 102.0, "close": 102.0, "volume": 7},
            {"timestamp": ist(2026, 12, 16, 9, 30).isoformat(), "open": 105.0, "high": 105.0, "low": 105.0, "close": 105.0, "volume": 5},
        ]
    }
    report = reconcile_session(agg, provider, day)
    assert isinstance(report, ReconcileReport)
    assert report.ok is False
    assert report.checked_bars == 2
    assert len(report.mismatches) == 1
    assert report.mismatches[0].field == "high"
    assert (report.mismatches[0].ours, report.mismatches[0].provider) == (102.0, 104.0)
    assert [m.split("T")[1][:5] for m in report.extra_in_ours] == ["09:25"]
    assert [m.split("T")[1][:5] for m in report.missing_from_ours] == ["09:30"]

    store = ExperimentStore(str(tmp_path / "experiment.db"))
    row_id = store.record_reconciliation(report, at=ist(2026, 12, 16, 15, 31))
    assert row_id == 1
    saved = store.list_reconciliations()
    assert saved[0]["ok"] is False
    assert saved[0]["session_date"] == "2026-12-16"
    assert len(saved[0]["report"]["mismatches"]) == 1


def test_reconcile_session_clean_and_volume_mismatch(tmp_path):
    day = datetime(2026, 12, 16).date()
    base = ist(2026, 12, 16, 9, 15)
    agg = BarAggregator()
    agg.ingest("TCS", 200.0, 10, base + timedelta(seconds=1))
    agg.complete_due(base + timedelta(minutes=5))
    provider = {"TCS": [{"timestamp": base.isoformat(), "open": 200.0, "high": 200.0, "low": 200.0, "close": 200.0, "volume": 10}]}
    clean = reconcile_session(agg, provider, day)
    assert clean.ok is True and clean.checked_bars == 1

    provider_bad_vol = {"TCS": [{"timestamp": base.isoformat(), "open": 200.0, "high": 200.0, "low": 200.0, "close": 200.0, "volume": 99}]}
    bad = reconcile_session(agg, provider_bad_vol, day)
    assert bad.ok is False
    assert bad.mismatches[0].field == "volume"


def test_store_migrates_v1_database_to_reconciliation_table(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE experiment_schema_version (version INTEGER PRIMARY KEY, applied_at REAL NOT NULL)")
    conn.execute("INSERT INTO experiment_schema_version VALUES (1, 0)")
    conn.commit()
    conn.close()

    store = ExperimentStore(path)
    report = ReconcileReport(session_date="2026-12-16").to_dict()
    store.record_reconciliation(report, at=ist(2026, 12, 16, 15, 31))
    assert store.list_reconciliations()[0]["report"]["session_date"] == "2026-12-16"
    conn = sqlite3.connect(path)
    versions = [row[0] for row in conn.execute("SELECT version FROM experiment_schema_version ORDER BY version")]
    conn.close()
    assert versions == [1, 2]
    store.close()


def test_worker_warmup_uses_provider_and_records_incomplete(tmp_path):
    now = ist(2026, 12, 16, 8, 55)
    client = FakeClient(candles={
        "RELIANCE": (
            make_candles(datetime(2026, 12, 11).date())
            + make_candles(datetime(2026, 12, 14).date())
            + make_candles(datetime(2026, 12, 15).date())
        ),
        "TCS": make_candles(datetime(2026, 12, 15).date(), count=20),
        "BADSYM": [],
    })
    client.candle_errors = {"BADSYM": RuntimeError("bad key")}
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    worker = ExperimentWorker(["RELIANCE", "TCS", "BADSYM"], store=store, owner_id="worker-a", clock=lambda: now)
    report = asyncio.run(worker.warmup(client, now=now))
    assert report["RELIANCE"]["warmed_up"] is True
    assert report["RELIANCE"]["loaded"] == 225
    assert worker.aggregator.is_warmed_up("RELIANCE", required=200)
    assert report["TCS"]["warmed_up"] is False
    assert report["BADSYM"]["error"] == "bad key"
    incidents = store.list_incidents()
    assert any(i["kind"] == "warmup_incomplete" and i["symbol"] == "TCS" for i in incidents)
    assert any(i["kind"] == "warmup_error" and i["symbol"] == "BADSYM" for i in incidents)
    store.close()


def test_worker_reconcile_fetches_persists_and_incidents(tmp_path):
    day = datetime(2026, 12, 16).date()
    base = ist(2026, 12, 16, 9, 15)
    close_time = ist(2026, 12, 16, 15, 31)
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    worker = ExperimentWorker(
        ["RELIANCE", "TCS"], store=store, owner_id="worker-a", clock=lambda: close_time, lease_ttl_seconds=3600,
    )
    worker.start(now=ist(2026, 12, 16, 9, 15))
    worker.ingest_tick("RELIANCE", 100.0, 10, base + timedelta(seconds=1), received_time=base + timedelta(seconds=1))
    worker.ingest_tick("TCS", 200.0, 5, base + timedelta(seconds=1), received_time=base + timedelta(seconds=1))
    worker.heartbeat(now=base + timedelta(minutes=1))
    worker.aggregator.complete_due(close_time)
    worker.stop()

    def candle(symbol, price):
        return [{
            "timestamp": base.isoformat(), "open": price, "high": price,
            "low": price, "close": price, "volume": 10 if symbol == "RELIANCE" else 5,
        }]

    client = FakeClient(candles={"RELIANCE": candle("RELIANCE", 100.0), "TCS": candle("TCS", 250.0)})
    report = asyncio.run(worker.reconcile(client, day, now=close_time))
    assert report.ok is False
    assert report.session_date == "2026-12-16"
    assert any(d.symbol == "TCS" and d.field == "open" for d in report.mismatches)
    saved = store.list_reconciliations()
    assert len(saved) == 1 and saved[0]["ok"] is False
    assert any(i["kind"] == "reconciliation_mismatch" for i in store.list_incidents())
    # Each symbol fetched once with the session date as both bounds.
    assert len(client.candle_calls) == 2
    assert all(call[2] == "2026-12-16" and call[3] == "2026-12-16" for call in client.candle_calls)
    store.close()
