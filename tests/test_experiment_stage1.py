"""Stage 1 foundation tests for the paper-trading experiment."""

from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest

from core.experiment.bars import BarAggregator, VolumeMode, detect_volume_mode
from core.experiment.health import HealthMonitor, HealthState
from core.experiment.session import (
    SessionPlan,
    build_session_plan,
    can_enter,
    can_square_off,
)
from core.experiment.state import ExperimentStore, LeaseLostError
from core.trader_core.calendar import IST


def ist(y, m, d, hh=0, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=IST)


# ---------------------------------------------------------------------------
# Session gating
# ---------------------------------------------------------------------------
def test_regular_session_entry_window():
    plan = build_session_plan(ist(2026, 12, 16, 10, 0))
    assert isinstance(plan, SessionPlan)
    assert plan.is_trading_day and plan.entries_allowed
    assert plan.reason == "regular session"
    assert can_enter(plan, ist(2026, 12, 16, 9, 29, 59))[0] is False
    assert can_enter(plan, ist(2026, 12, 16, 9, 30, 0))[0] is True
    assert can_enter(plan, ist(2026, 12, 16, 14, 55, 0))[0] is True
    assert can_enter(plan, ist(2026, 12, 16, 14, 55, 1))[0] is False
    assert can_enter(plan, ist(2026, 12, 16, 15, 0, 0))[0] is False


def test_entry_requires_warmup():
    plan = build_session_plan(ist(2026, 12, 16, 10, 0))
    ok, reason = can_enter(plan, ist(2026, 12, 16, 10, 0), warmed_up=False)
    assert ok is False and "warm-up" in reason


def test_weekend_holiday_and_expired_calendar_block_entries():
    weekend = build_session_plan(ist(2026, 12, 19, 10, 0))
    assert weekend.is_trading_day is False
    assert weekend.entries_allowed is False
    assert can_enter(weekend, ist(2026, 12, 19, 10, 0))[0] is False

    holiday = build_session_plan(ist(2026, 12, 25, 10, 0))
    assert holiday.is_trading_day is False
    assert holiday.entries_allowed is False

    expired = build_session_plan(ist(2027, 1, 5, 10, 0))
    assert expired.is_trading_day is False
    assert expired.entries_allowed is False
    assert "calendar invalid" in expired.reason


def test_special_session_disables_entries():
    # Bundled calendar: 2026-11-08 Diwali Muhurat special session
    plan = build_session_plan(ist(2026, 11, 8, 10, 0))
    assert plan.is_special_session is True
    assert plan.entries_allowed is False
    assert "validated schedule" in plan.reason
    assert can_enter(plan, ist(2026, 11, 8, 10, 0))[0] is False


def test_square_off_window():
    plan = build_session_plan(ist(2026, 12, 16, 10, 0))
    assert can_square_off(plan, ist(2026, 12, 16, 15, 14, 59))[0] is False
    assert can_square_off(plan, ist(2026, 12, 16, 15, 15, 0))[0] is True
    assert can_square_off(plan, ist(2026, 12, 16, 15, 30, 1))[0] is False


# ---------------------------------------------------------------------------
# Bar aggregation
# ---------------------------------------------------------------------------
def _bar_ticks(symbol, start, rows):
    return [(symbol, price, vol, start + timedelta(seconds=sec)) for price, vol, sec in rows]


def test_bar_aggregation_and_completion():
    agg = BarAggregator(interval_minutes=5)
    base = ist(2026, 12, 16, 9, 15)
    for symbol, price, vol, ts in _bar_ticks("RELIANCE.NS", base, [
        (100.0, 10, 1),
        (102.0, 5, 60),
        (99.0, 7, 120),
    ]):
        result = agg.ingest(symbol, price, vol, ts)
        assert result.accepted
    forming = agg.forming_bar("RELIANCE")
    assert forming is not None and not forming.is_complete
    assert (forming.open, forming.high, forming.low, forming.close, forming.volume) == (100.0, 102.0, 99.0, 99.0, 22.0)
    assert agg.completed_bars("RELIANCE") == []

    # First tick of the next bucket completes the previous bar.
    result = agg.ingest("RELIANCE", 103.0, 4, base + timedelta(minutes=5, seconds=2))
    completed = result.completed_bar
    assert completed is not None
    assert completed.is_complete
    assert completed.start == base
    assert completed.end == base + timedelta(minutes=5)
    assert completed.close == 99.0  # not retroactively changed by the next bucket
    assert agg.forming_bar("RELIANCE").open == 103.0
    assert agg.latest_completed_bar("RELIANCE").close == 99.0


def test_duplicate_and_out_of_order_ticks_are_rejected():
    agg = BarAggregator()
    base = ist(2026, 12, 16, 9, 15)
    assert agg.ingest("TCS", 100.0, 10, base + timedelta(seconds=1)).accepted
    dup = agg.ingest("TCS", 100.0, 10, base + timedelta(seconds=1))
    assert dup.accepted is False and dup.duplicate is True

    # Move to next bucket and complete the first.
    agg.ingest("TCS", 101.0, 10, base + timedelta(minutes=5, seconds=1))
    late = agg.ingest("TCS", 100.5, 10, base + timedelta(seconds=30))
    assert late.accepted is False and late.out_of_order is True
    assert agg.stats["duplicates"] == 1
    assert agg.stats["out_of_order"] == 1
    assert agg.completed_bars("TCS")[0].close == 100.0


def test_complete_due_uses_clock():
    agg = BarAggregator()
    base = ist(2026, 12, 16, 9, 15)
    agg.ingest("INFY", 150.0, 10, base + timedelta(seconds=1))
    assert agg.complete_due(base + timedelta(minutes=4, seconds=59)) == []
    completed = agg.complete_due(base + timedelta(minutes=5))
    assert len(completed) == 1 and completed[0].is_complete
    assert agg.forming_bar("INFY") is None
    assert len(agg.completed_bars("INFY")) == 1


def test_cumulative_volume_and_daily_roll():
    agg = BarAggregator(volume_mode=VolumeMode.CUMULATIVE)
    base = ist(2026, 12, 16, 9, 15)
    agg.ingest("SBIN", 800.0, 100, base + timedelta(seconds=1))
    agg.ingest("SBIN", 801.0, 150, base + timedelta(seconds=30))
    agg.ingest("SBIN", 802.0, 180, base + timedelta(seconds=60))
    assert agg.forming_bar("SBIN").volume == 180.0
    agg.ingest("SBIN", 803.0, 200, base + timedelta(minutes=5, seconds=1))
    agg.ingest("SBIN", 804.0, 230, base + timedelta(minutes=5, seconds=30))
    assert agg.completed_bars("SBIN")[0].volume == 180.0
    assert agg.forming_bar("SBIN").volume == 50.0

    # Next day: forming resets, cumulative volume restarts, history stays.
    next_day = base + timedelta(days=1)
    agg.ingest("SBIN", 805.0, 40, next_day + timedelta(seconds=1))
    forming = agg.forming_bar("SBIN")
    assert forming.start.date() == next_day.date()
    assert forming.volume == 40.0
    assert forming.open == 805.0
    assert len(agg.completed_bars("SBIN")) == 1  # prior day history kept


def test_detect_volume_mode():
    assert detect_volume_mode([100, 150, 180]) == VolumeMode.CUMULATIVE
    assert detect_volume_mode([100, 50, 30]) == VolumeMode.INCREMENTAL
    assert detect_volume_mode([100, 100, 100]) == VolumeMode.INCREMENTAL
    assert detect_volume_mode([100, 150, 120]) == VolumeMode.INCREMENTAL


def test_max_bars_bound_and_gap_detection():
    agg = BarAggregator(max_bars=3)
    base = ist(2026, 12, 16, 9, 15)
    for i in range(6):
        agg.ingest("HDFC", 100.0 + i, 1, base + timedelta(minutes=5 * i, seconds=1))
        agg.complete_due(base + timedelta(minutes=5 * (i + 1)))
    assert len(agg.completed_bars("HDFC")) == 3

    # Gap: session opens 09:15, tick at 09:15 and 09:25 (09:20 missing).
    gappy = BarAggregator()
    t0 = ist(2026, 12, 16, 9, 15)
    gappy.ingest("ITC", 400.0, 5, t0 + timedelta(seconds=1))
    gappy.ingest("ITC", 401.0, 5, t0 + timedelta(minutes=10, seconds=1))
    gappy.complete_due(t0 + timedelta(minutes=11))
    gaps = gappy.detect_gaps("ITC", t0, t0 + timedelta(minutes=11))
    assert [g.strftime("%H:%M") for g in gaps] == ["09:20"]


def test_warmup_history_loading():
    agg = BarAggregator()
    base = ist(2026, 12, 15, 9, 15)
    history = [
        {
            "timestamp": (base + timedelta(minutes=5 * i)).isoformat(),
            "open": 100 + i, "high": 101 + i, "low": 99 + i, "close": 100.5 + i,
            "volume": 1000 + i,
        }
        for i in range(200)
    ]
    assert agg.load_history("LT", history) == 200
    assert agg.is_warmed_up("LT", required=200)
    assert agg.is_warmed_up("LT", required=201) is False
    # Duplicate timestamps in history are de-duplicated.
    again = agg.load_history("LT", history + history[:5])
    assert again == 200


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
def test_health_freshness_silence_and_heartbeat():
    monitor = HealthMonitor(stale_after_seconds=5, feed_silence_seconds=10, heartbeat_seconds=15)
    t0 = ist(2026, 12, 16, 10, 0, 0)
    monitor.record_heartbeat(t0)
    monitor.record_quote("RELIANCE", t0, price=100.0)

    snap = monitor.snapshot(["RELIANCE", "TCS"], now=t0 + timedelta(seconds=3))
    assert snap.state == HealthState.DEGRADED  # TCS has never quoted
    assert "TCS" in snap.missing_symbols
    assert monitor.is_fresh("RELIANCE", t0 + timedelta(seconds=5))
    assert not monitor.is_fresh("RELIANCE", t0 + timedelta(seconds=5, microseconds=1))

    snap_ok = monitor.snapshot(["RELIANCE"], now=t0 + timedelta(seconds=4))
    assert snap_ok.state == HealthState.OK

    # Unchanged price events still count as live feed events.
    for i in range(1, 4):
        monitor.record_quote("RELIANCE", t0 + timedelta(seconds=3 * i), price=100.0)
    assert monitor.unchanged_price_events == 3
    assert monitor.is_fresh("RELIANCE", t0 + timedelta(seconds=11))

    # Feed silence fires even with no change; heartbeat stale is unhealthy.
    snap_silent = monitor.snapshot(["RELIANCE"], now=t0 + timedelta(seconds=25))
    assert snap_silent.feed_silent is True
    assert snap_silent.state == HealthState.DEGRADED
    assert "feed silent" in snap_silent.reasons

    monitor.record_incident("feed_silence", "no quote events", at=t0 + timedelta(seconds=25))
    assert monitor.incidents[-1].kind == "feed_silence"


def test_health_heartbeat_unhealthy_without_feed_issue():
    monitor = HealthMonitor(stale_after_seconds=50, feed_silence_seconds=50, heartbeat_seconds=15)
    t0 = ist(2026, 12, 16, 10, 0, 0)
    monitor.record_quote("RELIANCE", t0, price=100.0)
    monitor.record_heartbeat(t0)
    snap = monitor.snapshot(["RELIANCE"], now=t0 + timedelta(seconds=20))
    assert snap.state == HealthState.UNHEALTHY
    assert "heartbeat stale" in snap.reasons


# ---------------------------------------------------------------------------
# Durable lease, heartbeat and incidents
# ---------------------------------------------------------------------------
def test_lease_fencing_prevents_duplicate_workers(tmp_path):
    store = ExperimentStore(str(tmp_path / "experiment.db"))
    t0 = ist(2026, 12, 16, 9, 0, 0)
    lease = store.acquire_lease("worker-a", 30, now=t0)
    assert lease is not None
    assert lease.fencing_token == 1

    # Existing owner renews instead of taking over.
    renewed = store.acquire_lease("worker-a", 30, now=t0 + timedelta(seconds=10))
    assert renewed is not None and renewed.fencing_token == 1

    # Another owner is blocked while the lease is active.
    assert store.acquire_lease("worker-b", 30, now=t0 + timedelta(seconds=20)) is None

    # After expiry, another owner takes over with a new fencing token.
    takeover = store.acquire_lease("worker-b", 30, now=t0 + timedelta(seconds=41))
    assert takeover is not None
    assert takeover.fencing_token == 2

    # Stale owner can no longer renew or heartbeat.
    assert store.renew_lease("worker-a", 1, 30, now=t0 + timedelta(seconds=42)) is False
    with pytest.raises(LeaseLostError):
        store.record_heartbeat("worker-a", 1, "running", now=t0 + timedelta(seconds=43))

    # Current owner records heartbeat and release works.
    store.record_heartbeat("worker-b", 2, "running", detail="ok", now=t0 + timedelta(seconds=44))
    assert store.latest_heartbeat()["status"] == "running"
    assert store.release_lease("worker-b", 2) is True
    assert store.current_lease() is None
    store.close()


def test_store_persists_incidents_and_heartbeat(tmp_path):
    path = str(tmp_path / "experiment.db")
    store = ExperimentStore(path)
    t0 = ist(2026, 12, 16, 9, 0, 0)
    store.acquire_lease("worker-a", 60, now=t0)
    store.record_heartbeat("worker-a", 1, "degraded", detail="feed silent", now=t0 + timedelta(seconds=1))
    store.record_incident("feed_silence", "no ticks for 10s", symbol="RELIANCE", at=t0 + timedelta(seconds=11))
    store.close()

    reopened = ExperimentStore(path)
    heartbeat = reopened.latest_heartbeat()
    assert heartbeat is not None and heartbeat["owner_id"] == "worker-a"
    incidents = reopened.list_incidents()
    assert incidents and incidents[0]["kind"] == "feed_silence"
    assert incidents[0]["symbol"] == "RELIANCE"
    reopened.close()


def test_bar_preserves_event_trade_and_receipt_times():
    agg = BarAggregator()
    base = ist(2026, 12, 16, 9, 15)
    event = base + timedelta(seconds=10)
    trade = base + timedelta(seconds=9)
    received = base + timedelta(seconds=12)
    agg.ingest("RELIANCE", 100.0, 10, event, received_time=received, last_trade_time=trade)
    bar = agg.forming_bar("RELIANCE")
    assert bar.start == base
    assert bar.last_event_time == event
    assert bar.last_trade_time == trade
    assert bar.last_received_at == received
    data = bar.to_dict()
    assert data["last_event_time"] == event.isoformat()
    assert data["last_received_at"] == received.isoformat()
    assert data["last_trade_time"] == trade.isoformat()


def test_health_receipt_liveness_is_separate_from_quote_staleness():
    monitor = HealthMonitor(stale_after_seconds=5, feed_silence_seconds=10)
    t0 = ist(2026, 12, 16, 10, 0, 0)
    monitor.record_quote("RELIANCE", at=t0, price=100.0, received_at=t0)
    # Same quote event re-observed 8 seconds later: feed is alive, quote is stale.
    monitor.record_quote("RELIANCE", at=t0, received_at=t0 + timedelta(seconds=8))
    assert monitor.feed_age(t0 + timedelta(seconds=8)) == 0.0
    assert monitor.quote_age("RELIANCE", t0 + timedelta(seconds=8)) == 8.0
    assert monitor.is_fresh("RELIANCE", t0 + timedelta(seconds=8)) is False
    snap = monitor.snapshot(["RELIANCE"], now=t0 + timedelta(seconds=8))
    assert snap.feed_silent is False
    assert snap.stale_symbols == ["RELIANCE"]
