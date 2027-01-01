"""Runtime integration tests for Production Foundation v4 fixes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import time

from api import upstox_trading
import main
from core.resources.policy import WorkloadClass
from core.resources.redis_manager import CircuitBreaker
from core.resources.usage_tracker import ResourceUsageTracker
from core.workflows import guards, registry


def test_manual_paper_risk_task_registered_in_worker_names():
    assert "manual_paper_risk_task" in main._WORKER_TASK_NAMES


def test_monitor_manual_paper_risk_closes_without_get_and_isolates_failures(monkeypatch):
    closed_ids = []
    now_iso = datetime.now(timezone.utc).isoformat()
    sample_account = {
        "initial_capital": 100_000.0,
        "capital": 100_000.0,
        "cash": 80_000.0,
        "realized_pnl": 0.0,
        "version": 1,
        "reset_generation": 0,
        "positions": [
            {
                "id": "bad-pos",
                "symbol": "FAIL",
                "side": "BUY",
                "quantity": 1,
                "entry_price": 100.0,
                "current_price": 100.0,
                "stop_loss": 95.0,
                "target": 120.0,
                "status": "OPEN",
                "unrealized_pnl": 0.0,
                "entry_time": now_iso,
            },
            {
                "id": "sl-pos",
                "symbol": "RELIANCE",
                "side": "BUY",
                "quantity": 5,
                "entry_price": 1000.0,
                "current_price": 1000.0,
                "stop_loss": 950.0,
                "target": 1100.0,
                "status": "OPEN",
                "unrealized_pnl": 0.0,
                "entry_time": now_iso,
            },
        ],
        "trades": [],
    }

    async def fake_load(*, for_execution=True):
        assert for_execution is True
        return sample_account

    async def fake_close(pos_id, req):
        if pos_id == "bad-pos":
            raise RuntimeError("transient single position error")
        closed_ids.append((pos_id, req.reason))

    class _ActiveControl:
        locally_blocked = False

    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION", None)
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION_KEY", (-1, -1))
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_LAST_DB_SYNC", 0.0)
    monkeypatch.setattr(upstox_trading.paper_repo, "_execution_control", lambda _acct: _ActiveControl())
    monkeypatch.setattr(upstox_trading.paper_repo, "load_manual_account", fake_load)
    monkeypatch.setattr(upstox_trading, "close_paper_position", fake_close)
    monkeypatch.setattr(
        upstox_trading.PaperTradingDesk,
        "_validated_quote",
        lambda _self, _sym, _q: {"last_price": 900.0},
    )
    monkeypatch.setattr(
        upstox_trading.upstox_engine,
        "get_latest_quotes",
        lambda: {
            "FAIL": {"last_price": 90.0, "timestamp": now_iso},
            "RELIANCE": {"last_price": 900.0, "timestamp": now_iso},
        },
    )

    count = asyncio.run(upstox_trading.monitor_manual_paper_risk())
    assert count == 1
    assert closed_ids == [("sl-pos", "STOP_LOSS_HIT")]


def test_is_trading_day_fails_conservatively_on_calendar_error(monkeypatch):
    import core.trader_core as trader_core

    def broken_calendar():
        raise RuntimeError("calendar unavailable")

    monkeypatch.setattr(trader_core, "get_default_calendar", broken_calendar)
    # Wednesday, but calendar failed -> must return False conservatively.
    wednesday = datetime(2027, 1, 6, 10, 0, tzinfo=guards.IST)
    assert guards.is_trading_day(wednesday) is False


def test_inngest_registry_enables_and_deduplicates(monkeypatch):
    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_MAINTENANCE_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_MAINTENANCE", "inngest")
    fns = registry.build_registered_functions()
    assert any(getattr(fn, "id", "").endswith("maintenance") for fn in fns)
    assert guards.is_legacy_owner("maintenance") is False
    assert guards.is_inngest_owner("maintenance") is True

    calls = 0

    async def body():
        nonlocal calls
        calls += 1
        return {"ran": True}

    bucket = f"test-{time.time_ns()}"
    r1 = asyncio.run(
        registry.run_guarded_workflow(
            "maintenance", "dedup-check", body, workload=WorkloadClass.P1_INTERACTIVE, bucket=bucket
        )
    )
    r2 = asyncio.run(
        registry.run_guarded_workflow(
            "maintenance", "dedup-check", body, workload=WorkloadClass.P1_INTERACTIVE, bucket=bucket
        )
    )
    assert r1["status"] == "ok"
    assert r2["deduplicated"] is True
    assert calls == 1


def test_circuit_breaker_probe_release_and_timeout_recovery():
    breaker = CircuitBreaker(
        "probe", base_delay=0.05, max_delay=0.1, half_open_timeout_seconds=1.0, log_interval_seconds=60.0
    )
    breaker.record_failure(TimeoutError("down"))
    time.sleep(0.15)
    assert breaker.allow_request() is True
    assert breaker.allow_request() is False
    breaker.release_probe()
    # Released probe allows immediate retry without waiting forever.
    assert breaker.allow_request() is True
    breaker.record_success()
    assert breaker.snapshot()["state"] == "closed"


def test_monthly_usage_export_restore_and_period_guard():
    t1 = ResourceUsageTracker()
    t1.record_redis_command("GET", component="cache_async", count=42)
    t1.record_inngest_execution(steps=3, failed=False, retried=True)
    exported = t1.export_monthly_state()

    t2 = ResourceUsageTracker()
    assert t2.restore_monthly_state(exported) is True
    snap = t2.snapshot()
    assert snap["redis"]["commands_total"] == 42
    assert snap["inngest"]["function_executions"] == 1
    assert snap["inngest"]["step_executions"] == 3

    # Old billing period must be rejected.
    stale = {**exported, "billing_period": "2020-01", "redis_commands_total": 999999}
    assert t2.restore_monthly_state(stale) is False
    assert t2.snapshot()["redis"]["commands_total"] == 42
