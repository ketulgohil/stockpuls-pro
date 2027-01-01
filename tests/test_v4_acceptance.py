"""Final acceptance tests for combined resource metrics, restart safety, legacy migration, and post-commit risk projection."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json

import pytest

from api import upstox_trading
from core.db_usage import UsageTracker
from core.resources import provider_metrics, usage_tracker as ut_mod
from core.resources.usage_tracker import ResourceUsageTracker, merge_monthly_states


def test_two_workers_combined_live_snapshot_and_restart_retention(tmp_path, monkeypatch):
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    checkpoint_path = tmp_path / "db_usage.json"

    worker_a = ResourceUsageTracker(process_id="worker-a")
    worker_a.record_redis_command("GET", component="cache_async", count=500)
    monkeypatch.setattr(ut_mod, "get_resource_tracker", lambda: worker_a)
    UsageTracker(path=str(checkpoint_path)).flush()

    worker_b = ResourceUsageTracker(process_id="worker-b")
    worker_b.record_redis_command("GET", component="cache_async", count=50)
    monkeypatch.setattr(ut_mod, "get_resource_tracker", lambda: worker_b)
    ut_b = UsageTracker(path=str(checkpoint_path))
    ut_b.flush()

    # Worker B live snapshot AND collect_provider_metrics() both see combined 550!
    assert worker_b.snapshot()["redis"]["commands_total"] == 550
    assert worker_b.snapshot()["redis"]["local_commands_total"] == 50
    monkeypatch.setattr(provider_metrics, "get_resource_tracker", lambda: worker_b)
    pm = provider_metrics.collect_provider_metrics()
    assert pm["providers"]["upstash_redis"]["app_estimated"] == 550

    # Exporting Worker B still exports ONLY Worker B's 50 (no double-counting!).
    assert worker_b.export_monthly_state()["by_process"]["worker-b"]["redis_commands_total"] == 50

    # Restart with a brand new process identity -> retains combined 550 immediately!
    restarted = ResourceUsageTracker()
    assert restarted._process_id not in {"worker-a", "worker-b"}
    monkeypatch.setattr(ut_mod, "get_resource_tracker", lambda: restarted)
    UsageTracker(path=str(checkpoint_path))
    assert restarted.snapshot()["redis"]["commands_total"] == 550
    assert restarted.snapshot()["redis"]["local_commands_total"] == 0
    assert restarted.snapshot()["billing_period"] == period


def test_legacy_checkpoint_migrates_once_and_stays_idempotent():
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    legacy = {
        "billing_period": period,
        "redis_commands_total": 300,
        "redis_lua_executions": 5,
        "redis_by_component": {"cache_async": 295, "usage_tracker": 5},
        "inngest_function_executions": 2,
        "inngest_step_executions": 4,
        "inngest_failed_runs": 0,
        "inngest_retries": 0,
    }
    worker = ResourceUsageTracker(process_id="worker-new")
    worker.record_redis_command("GET", component="cache_async", count=25)

    merged_1 = merge_monthly_states(worker.export_monthly_state(), legacy)
    assert merged_1["redis_commands_total"] == 325
    assert merged_1["by_process"]["__legacy__"]["redis_commands_total"] == 300

    # Repeated merges stay idempotent (never double-count legacy 300!).
    merged_2 = merge_monthly_states(worker.export_monthly_state(), merged_1)
    assert merged_2["redis_commands_total"] == 325


def test_post_commit_projection_updates_on_success_and_skips_on_failure(monkeypatch):
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION", None)
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION_KEY", (-1, -1))
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_LAST_DB_SYNC", 0.0)

    committed_account = {
        "initial_capital": 100_000.0,
        "capital": 100_000.0,
        "cash": 90_000.0,
        "realized_pnl": 0.0,
        "version": 7,
        "reset_generation": 1,
        "positions": [
            {
                "id": "new-pos-1",
                "symbol": "INFY",
                "side": "BUY",
                "quantity": 10,
                "entry_price": 1500.0,
                "current_price": 1500.0,
                "stop_loss": 1450.0,
                "target": 1600.0,
                "status": "OPEN",
                "unrealized_pnl": 0.0,
                "entry_time": datetime.now(timezone.utc).isoformat(),
            }
        ],
        "trades": [],
    }
    monkeypatch.setattr(upstox_trading.paper_desk, "project_account", lambda _acct: None)
    upstox_trading._project_manual_account(committed_account)
    assert upstox_trading._MANUAL_RISK_PROJECTION_KEY == (1, 7)
    assert upstox_trading._MANUAL_RISK_PROJECTION["positions"][0]["id"] == "new-pos-1"

    # Simulated failed DB commit must never invoke _project_manual_account / update projection.
    async def failing_apply(**_kwargs):
        raise RuntimeError("db commit failed")

    monkeypatch.setattr(upstox_trading.paper_repo, "apply_trade_cash_movement", failing_apply)
    monkeypatch.setattr(upstox_trading, "_initial_cash", lambda: (90_000.0, 100_000.0))
    with pytest.raises(RuntimeError, match="db commit failed"):
        asyncio.run(
            upstox_trading._commit_manual_trade(
                "ord-fail", "fp", "TCS", "BUY", 1, 3500.0, lambda d, f: None
            )
        )
    # Projection remains untouched at (1, 7).
    assert upstox_trading._MANUAL_RISK_PROJECTION_KEY == (1, 7)
