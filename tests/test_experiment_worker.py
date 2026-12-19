"""Tests for the Stage 1 experiment worker shell."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from core.experiment import (
    BarAggregator,
    ExperimentStore,
    ExperimentWorker,
    HealthMonitor,
    LeaseLostError,
)
from core.experiment.health import HealthState
from core.trader_core.calendar import IST


def ist(y, m, d, hh=0, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=IST)


def make_worker(tmp_path, clock, symbols=("RELIANCE", "TCS"), owner="worker-a"):
    return ExperimentWorker(
        list(symbols),
        store=ExperimentStore(str(tmp_path / "experiment.db")),
        owner_id=owner,
        clock=clock,
        aggregator=BarAggregator(),
        health=HealthMonitor(clock=clock, stale_after_seconds=5, feed_silence_seconds=10, heartbeat_seconds=15),
        lease_ttl_seconds=30,
    )


def test_worker_lease_ingestion_and_heartbeat(tmp_path):
    now = [ist(2026, 12, 16, 9, 30, 0)]
    worker = make_worker(tmp_path, lambda: now[0])
    lease = worker.start()
    assert lease.fencing_token == 1

    # A second worker cannot start while the lease is held.
    other = make_worker(tmp_path, lambda: now[0], owner="worker-b")
    with pytest.raises(RuntimeError):
        other.start()

    result = worker.ingest_tick("RELIANCE.NS", 100.0, 10, now[0])
    assert result.accepted
    now[0] += timedelta(seconds=1)
    worker.ingest_quote("TCS", {"last_price": "3500.5", "volume": 5, "timestamp": now[0].isoformat()})
    assert worker._ingested_ticks == 2

    now[0] += timedelta(seconds=2)
    status = worker.heartbeat()
    assert status.health.state == HealthState.OK
    assert status.heartbeat is True
    assert status.session.entries_allowed is True
    assert worker.store.latest_heartbeat()["status"] == "running"

    worker.stop()
    assert worker.store.current_lease() is None


def test_worker_records_health_incident_once_and_recovers(tmp_path):
    now = [ist(2026, 12, 16, 9, 31, 0)]
    worker = make_worker(tmp_path, lambda: now[0])
    worker.start()
    # No quotes at all: heartbeat + missing symbols should be recorded.
    now[0] += timedelta(seconds=12)
    status = worker.heartbeat()
    assert status.health.state == HealthState.DEGRADED
    incidents = worker.store.list_incidents()
    kinds = {item["kind"] for item in incidents}
    assert "feed_silence" in kinds
    assert "missing_quotes" in kinds

    # Repeating the same degraded state does not duplicate incident rows.
    before = len(worker.store.list_incidents())
    now[0] += timedelta(seconds=1)
    worker.heartbeat()
    assert len(worker.store.list_incidents()) == before

    # Fresh quotes and heartbeat recover, logging a recovery incident.
    worker.ingest_tick("RELIANCE", 100.0, 1, now[0])
    worker.ingest_tick("TCS", 200.0, 1, now[0])
    now[0] += timedelta(seconds=1)
    status = worker.heartbeat()
    assert status.health.state == HealthState.OK
    recovered = [item for item in worker.store.list_incidents() if item["kind"] == "health_recovered"]
    assert recovered
    worker.stop()


def test_worker_stale_lease_blocks_writes(tmp_path):
    now = [ist(2026, 12, 16, 9, 32, 0)]
    worker = make_worker(tmp_path, lambda: now[0])
    worker.start()
    other = make_worker(tmp_path, lambda: now[0], owner="worker-b")

    # Let worker-a's lease expire and worker-b take over.
    now[0] += timedelta(seconds=31)
    takeover = other.start()
    assert takeover.fencing_token == 2

    with pytest.raises(LeaseLostError):
        worker.ingest_tick("RELIANCE", 100.0, 1, now[0])
    with pytest.raises(LeaseLostError):
        worker.heartbeat()
    other.stop()


def test_worker_run_loop_with_fake_quotes(tmp_path):
    now = [ist(2026, 12, 16, 9, 33, 0)]

    class AdvancingClock:
        def __call__(self):
            value = now[0]
            now[0] = value + timedelta(seconds=1)
            return value

    worker = make_worker(tmp_path, AdvancingClock())
    calls = {"n": 0}

    async def quote_source(symbols):
        calls["n"] += 1
        ts = now[0].isoformat()
        return {
            "RELIANCE": {"last_price": 100.0 + calls["n"], "volume": 2, "timestamp": ts},
            "TCS": {"last_price": 200.0 + calls["n"], "volume": 3, "timestamp": ts},
        }

    asyncio.run(worker.run(quote_source, poll_interval_seconds=0, max_iterations=3))
    assert calls["n"] == 3
    assert worker._ingested_ticks == 6
    assert worker.store.current_lease() is None  # released on exit
    heartbeat = worker.store.latest_heartbeat()
    assert heartbeat is not None and heartbeat["owner_id"] == "worker-a"
