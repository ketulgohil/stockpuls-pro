"""Disposable local tests for SP-10 singleton worker lease, lease loss, restart, and readiness."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core.worker_runtime import (
    SingletonWorkerLease,
    WorkerRuntimeManager,
    evaluate_readiness,
)


@pytest.mark.asyncio
async def test_two_instances_only_one_owns_workers(tmp_path):
    db_path = tmp_path / "lease.sqlite"
    started = []
    stopped = []

    async def start_a():
        started.append("a")

    async def stop_a():
        stopped.append("a")

    async def start_b():
        started.append("b")

    async def stop_b():
        stopped.append("b")

    t0 = datetime(2026, 12, 25, 4, 0, tzinfo=timezone.utc)
    mgr_a = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="inst-a",
        ttl_seconds=30,
        heartbeat_interval_seconds=60,
    )
    mgr_b = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="inst-b",
        ttl_seconds=30,
        heartbeat_interval_seconds=60,
    )

    try:
        assert await mgr_a.start(start_a, stop_a, now=t0) is True
        assert await mgr_b.start(start_b, stop_b, now=t0 + timedelta(seconds=1)) is False
        assert mgr_a.status == "active"
        assert mgr_b.status == "standby"
        assert mgr_a.lease_info is not None and mgr_a.lease_info.fencing_token == 1
        assert started == ["a"]
    finally:
        await mgr_a.stop()
        await mgr_b.stop()

    assert stopped == ["a"]
    assert mgr_a.lease.current() is None


@pytest.mark.asyncio
async def test_lease_loss_stops_stale_owner_jobs(tmp_path):
    db_path = tmp_path / "lease.sqlite"
    events = []

    async def make_start(name):
        events.append(f"start:{name}")

    async def make_stop(name):
        events.append(f"stop:{name}")

    t0 = datetime(2026, 12, 25, 4, 0, tzinfo=timezone.utc)
    mgr_a = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="inst-a",
        ttl_seconds=10,
        heartbeat_interval_seconds=60,
    )
    mgr_b = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="inst-b",
        ttl_seconds=10,
        heartbeat_interval_seconds=60,
    )

    try:
        assert await mgr_a.start(lambda: make_start("a"), lambda: make_stop("a"), now=t0) is True
        # Lease expires at t0+10s; instance B takes over with incremented fencing token
        t_after = t0 + timedelta(seconds=15)
        assert await mgr_b.start(lambda: make_start("b"), lambda: make_stop("b"), now=t_after) is True
        assert mgr_b.lease_info is not None and mgr_b.lease_info.fencing_token == 2
        assert mgr_b.reconciliation is not None and mgr_b.reconciliation.took_over_expired_lease is True

        # Instance A attempts heartbeat -> detects lease loss and stops its jobs immediately
        assert await mgr_a.heartbeat_once(now=t_after + timedelta(seconds=1)) is False
        assert mgr_a.status == "lease_lost"
        assert "stop:a" in events

        # Readiness on lease-lost instance must return 503
        code, payload = evaluate_readiness(
            worker_runtime=mgr_a,
            upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=True), is_running=True),
            paper_trial_desk=SimpleNamespace(status="active", kill_switch={"active": False}),
            db_probe=lambda: (True, "ok"),
        )
        assert code == 503
        assert payload["status"] == "not_ready"
        assert "worker_lease_lost" in payload["reasons"]
    finally:
        await mgr_a.stop()
        await mgr_b.stop()


@pytest.mark.asyncio
async def test_clean_restart_releases_and_reacquires_lease(tmp_path):
    db_path = tmp_path / "lease.sqlite"
    t0 = datetime(2026, 12, 25, 4, 0, tzinfo=timezone.utc)

    async def noop():
        return None

    mgr1 = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="inst-1",
        ttl_seconds=30,
        heartbeat_interval_seconds=60,
    )
    assert await mgr1.start(noop, noop, now=t0) is True
    await mgr1.stop()
    assert mgr1.status == "stopped"
    assert SingletonWorkerLease(db_path).current() is None

    mgr2 = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="inst-2",
        ttl_seconds=30,
        heartbeat_interval_seconds=60,
    )
    assert await mgr2.start(noop, noop, now=t0 + timedelta(seconds=2)) is True
    assert mgr2.reconciliation is not None
    assert mgr2.reconciliation.notes
    await mgr2.stop()


def test_readiness_states_db_down_and_feed_unavailable(tmp_path):
    mgr = WorkerRuntimeManager(SingletonWorkerLease(tmp_path / "lease.sqlite"), owner_id="ok-inst")
    mgr.status = "active"

    # Healthy DB + running feed -> 200 ready
    code, payload = evaluate_readiness(
        worker_runtime=mgr,
        upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=True), is_running=True),
        paper_trial_desk=SimpleNamespace(status="active", kill_switch={"active": False}),
        db_probe=lambda: (True, "ok"),
    )
    assert code == 200
    assert payload["status"] == "ready"
    assert payload["reasons"] == []

    # DB unavailable -> 503 not_ready
    code, payload = evaluate_readiness(
        worker_runtime=mgr,
        upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=True), is_running=True),
        paper_trial_desk=SimpleNamespace(status="active", kill_switch={"active": False}),
        db_probe=lambda: (False, "ConnectionRefusedError: down"),
    )
    assert code == 503
    assert payload["status"] == "not_ready"
    assert any(r.startswith("db_unavailable:") for r in payload["reasons"])

    # Market data unavailable with healthy DB -> 200 degraded (never fake "ready")
    code, payload = evaluate_readiness(
        worker_runtime=mgr,
        upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=False), is_running=False),
        paper_trial_desk=SimpleNamespace(status="active", kill_switch={"active": False}),
        db_probe=lambda: (True, "ok"),
    )
    assert code == 200
    assert payload["status"] == "degraded"
    assert "market_data_unavailable" in payload["reasons"]


def test_health_and_ready_endpoints_with_mocked_db_probe():
    import main

    prev_probe = getattr(main.app.state, "readiness_db_probe", None)
    try:
        main.app.state.readiness_db_probe = lambda: (False, "db offline")
        client = TestClient(main.app, raise_server_exceptions=False)

        h = client.get("/health")
        assert h.status_code == 200
        assert "worker_runtime_status" in h.json()
        assert "worker_is_owner" in h.json()

        r = client.get("/ready")
        assert r.status_code == 503
        assert r.json()["status"] == "not_ready"
        assert r.json()["checks"]["database"]["ok"] is False

        main.app.state.readiness_db_probe = lambda: (True, "ok")
        r_ok = client.get("/ready")
        assert r_ok.status_code == 200
        assert r_ok.json()["status"] in {"ready", "degraded"}
    finally:
        if prev_probe is None and hasattr(main.app.state, "readiness_db_probe"):
            delattr(main.app.state, "readiness_db_probe")
        else:
            main.app.state.readiness_db_probe = prev_probe


@pytest.mark.asyncio
async def test_startup_failure_releases_lease_cleanly(tmp_path):
    db_path = tmp_path / "fail_start.sqlite"
    mgr = WorkerRuntimeManager(SingletonWorkerLease(db_path), owner_id="fail-inst")

    async def boom():
        raise RuntimeError("startup crashed")

    async def noop():
        return None

    with pytest.raises(RuntimeError, match="startup crashed"):
        await mgr.start(boom, noop)
    assert mgr.status == "stopped"
    assert mgr.lease_info is None
    assert mgr.lease.current() is None


@pytest.mark.asyncio
async def test_lease_expiring_during_start_does_not_enable_workers(tmp_path):
    db_path = tmp_path / "slow_start.sqlite"
    t0 = datetime(2026, 12, 25, 4, 0, tzinfo=timezone.utc)
    events = []
    lease = SingletonWorkerLease(db_path)
    mgr = WorkerRuntimeManager(
        lease,
        owner_id="slow-inst",
        ttl_seconds=10,
        heartbeat_interval_seconds=60,
    )

    async def slow_start():
        events.append("start")
        # Simulate initialization taking longer than the acquired lease.
        await asyncio.sleep(0)
        assert lease.acquire("takeover", ttl_seconds=30, now=t0 + timedelta(seconds=11))

    async def stop():
        events.append("stop")

    assert await mgr.start(slow_start, stop, now=t0) is False
    assert events == ["start", "stop"]
    assert mgr.status == "lease_lost"
    assert mgr.lease_info is None
    assert mgr.lease.current() is not None
    assert mgr.lease.current().owner_id == "takeover"


@pytest.mark.asyncio
async def test_standby_retries_and_takes_over_after_lease_expiry(tmp_path):
    db_path = tmp_path / "standby_retry.sqlite"
    started = []
    t0 = datetime.now(timezone.utc)

    async def start_a():
        started.append("a")

    async def start_b():
        started.append("b")

    async def noop():
        return None

    mgr_a = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="owner-a",
        ttl_seconds=0.05,
        heartbeat_interval_seconds=60,
    )
    mgr_b = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="owner-b",
        ttl_seconds=0.05,
        heartbeat_interval_seconds=0.01,
    )

    try:
        assert await mgr_a.start(start_a, noop, now=t0) is True
        assert await mgr_b.start(start_b, noop, now=t0) is False
        assert mgr_b.status == "standby"
        await asyncio.sleep(0.08)
        assert mgr_b.status == "active"
        assert started == ["a", "b"]
    finally:
        await mgr_a.stop()
        await mgr_b.stop()


@pytest.mark.asyncio
async def test_lease_loss_recovers_and_restarts_workers(tmp_path):
    db_path = tmp_path / "lease_recover.sqlite"
    events = []

    async def start_fn():
        events.append("start")

    async def stop_fn():
        events.append("stop")

    mgr = WorkerRuntimeManager(
        SingletonWorkerLease(db_path),
        owner_id="self-heal-inst",
        ttl_seconds=0.05,
        heartbeat_interval_seconds=0.02,
    )

    try:
        assert await mgr.start(start_fn, stop_fn) is True
        assert mgr.status == "active"
        assert events == ["start"]

        # Simulate heartbeat missing the TTL window (e.g., event-loop stall).
        expired_now = datetime.now(timezone.utc) + timedelta(seconds=10)
        assert await mgr.heartbeat_once(now=expired_now) is False
        assert mgr.status == "lease_lost"
        assert events == ["start", "stop"]

        # Recovery loop should automatically re-acquire the lease and restart workers.
        await asyncio.sleep(0.08)
        assert mgr.status == "active"
        assert mgr.is_owner is True
        assert mgr.lease_info is not None and mgr.lease_info.fencing_token >= 1
        assert events == ["start", "stop", "start"]
    finally:
        await mgr.stop()


def test_readiness_distinguishes_market_closed_stale_feed_and_calendar(tmp_path):
    mgr = WorkerRuntimeManager(SingletonWorkerLease(tmp_path / "lease.sqlite"), owner_id="ok-inst")
    mgr.status = "active"

    # Market closed is NOT a feed outage
    code_closed, payload_closed = evaluate_readiness(
        worker_runtime=mgr,
        upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=False), is_running=False),
        paper_trial_desk=SimpleNamespace(status="market_closed", kill_switch={"active": False}),
        db_probe=lambda: (True, "ok"),
        calendar_ok=True,
    )
    assert code_closed == 200
    assert payload_closed["status"] == "ready"
    assert payload_closed["checks"]["market_data"]["market_closed"] is True

    # Running engine with stale quotes reports degraded + market_data_stale
    code_stale, payload_stale = evaluate_readiness(
        worker_runtime=mgr,
        upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=True), is_running=True),
        paper_trial_desk=SimpleNamespace(status="no_fresh_quotes", kill_switch={"active": False}),
        db_probe=lambda: (True, "ok"),
        calendar_ok=True,
    )
    assert code_stale == 200
    assert payload_stale["status"] == "degraded"
    assert payload_stale["checks"]["market_data"]["feed_stale"] is True
    assert "market_data_stale" in payload_stale["reasons"]

    # Expired/unavailable calendar degrades readiness
    code_cal, payload_cal = evaluate_readiness(
        worker_runtime=mgr,
        upstox_engine=SimpleNamespace(client=SimpleNamespace(is_authenticated=True), is_running=True),
        paper_trial_desk=SimpleNamespace(status="active", kill_switch={"active": False}),
        db_probe=lambda: (True, "ok"),
        calendar_ok=False,
    )
    assert code_cal == 200
    assert payload_cal["status"] == "degraded"
    assert payload_cal["checks"]["calendar"]["ok"] is False
    assert "calendar_unavailable" in payload_cal["reasons"]
