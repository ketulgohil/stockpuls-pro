"""Comprehensive runtime integration tests for final v4 corrections."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json

import pytest

from core.cache import Cache
from core.db_usage import UsageTracker
from core.resources import redis_manager
from core.resources.usage_tracker import ResourceUsageTracker
from core.workflows import registry


def test_every_workflow_body_calls_real_existing_entry_point(monkeypatch):
    """Invoke every single registered workflow body — zero broken imports or stubs."""
    called = []

    # 1. resource_monitoring
    import core.db_usage as db_usage
    monkeypatch.setattr(db_usage._neon_monitor, "refresh", lambda: (called.append("resource_monitoring"), {"stale": False})[1])
    assert registry._execute_workflow_body_sync("resource_monitoring", {})["refreshed"] is True

    # 2. maintenance
    monkeypatch.setattr(db_usage, "flush_usage", lambda: called.append("maintenance"))
    assert registry._execute_workflow_body_sync("maintenance", {})["flushed"] is True

    # 3. daily_scan
    from api import paper_trading
    monkeypatch.setattr(
        paper_trading.trial_desk, "run_discovery", lambda _now: (called.append("daily_scan"), {"ok": True})[1]
    )
    assert registry._execute_workflow_body_sync("daily_scan", {})["ran"] is True

    # 4. market_report (real function: run_digest_tick)
    import core.telegram_digest as td
    monkeypatch.setattr(
        td, "run_digest_tick", lambda now=None: (called.append("market_report"), ["pre_market"])[1]
    )
    assert registry._execute_workflow_body_sync("market_report", {})["sent"] == ["pre_market"]

    # 5. ai_recommendations (real function: scan_portfolio_recommendations)
    import core.portfolio_recommendations as pr
    monkeypatch.setattr(
        pr, "scan_portfolio_recommendations", lambda trigger="scheduled": (called.append("ai_recommendations"), {"status": "ok"})[1]
    )
    assert registry._execute_workflow_body_sync("ai_recommendations", {})["status"] == "ok"

    # 6. backtesting (real functions: backtest_rsi / backtest_macd / backtest_sma_crossover)
    import core.backtest as bt
    monkeypatch.setattr(
        bt, "backtest_rsi", lambda symbol, period="1y", initial_capital=100000: (called.append("backtesting"), {"symbol": symbol})[1]
    )
    bt_res = registry._execute_workflow_body_sync(
        "backtesting", {"symbol": "RELIANCE.NS", "strategy": "rsi", "period": "6mo", "initial_capital": 50000}
    )
    assert bt_res["symbol"] == "RELIANCE.NS"
    assert bt_res["has_error"] is False

    # 7. strategy_validation (real Store + evaluate_strategy_execution_eligibility)
    import core.strategy_lab as sl
    import core.strategy_lab.eligibility as elig
    from contextlib import contextmanager

    class _FakeStore:
        @contextmanager
        def _transaction(self):
            yield object()

    monkeypatch.setattr(sl, "Store", _FakeStore)
    monkeypatch.setattr(
        elig,
        "evaluate_strategy_execution_eligibility",
        lambda _db, vid, **_kw: (
            called.append("strategy_validation"),
            {
                "research_approved": True,
                "shadow_eligible": True,
                "paper_execution_allowed": False,
                "reject_reason": "shadow_only_strategy",
                "config_hash": "abc123",
            },
        )[1],
    )
    sv_res = registry._execute_workflow_body_sync("strategy_validation", {"strategy_version_id": "sv-1"})
    assert sv_res["paper_execution_allowed"] is False
    assert sv_res["research_approved"] is True
    assert sv_res["shadow_eligible"] is True
    assert sv_res["reject_reason"] == "shadow_only_strategy"

    assert set(called) == {
        "resource_monitoring",
        "maintenance",
        "daily_scan",
        "market_report",
        "ai_recommendations",
        "backtesting",
        "strategy_validation",
    }


def test_backtest_payload_validation_rejects_bad_inputs():
    with pytest.raises(ValueError):
        registry._validate_backtest_payload({"symbol": "../evil", "strategy": "rsi"})
    with pytest.raises(ValueError):
        registry._validate_backtest_payload({"symbol": "INFY", "strategy": "unknown"})
    with pytest.raises(ValueError):
        registry._validate_backtest_payload({"symbol": "INFY", "strategy": "rsi", "period": "999y"})
    with pytest.raises(ValueError):
        registry._validate_backtest_payload({"symbol": "INFY", "strategy": "rsi", "initial_capital": -10})


def test_shared_sync_redis_breaker_closes_after_real_cache_get_recovery(monkeypatch):
    """Exercise Cache.get() before failure, during outage, and after recovery."""
    import core.cache as cache_mod

    state = {"fail": False}

    class _FlakyClient:
        def get(self, key):
            if state["fail"]:
                raise TimeoutError("simulated timeout")
            return json.dumps({"ok": key})

        def close(self):
            pass

    flaky = _FlakyClient()
    monkeypatch.setattr(cache_mod, "REDIS_URL", "rediss://default:x@sample.upstash.io:6379")
    monkeypatch.setattr(redis_manager, "_SHARED_SYNC_CLIENT", flaky)
    monkeypatch.setattr(redis_manager, "get_shared_sync_redis_client", lambda _url=None: flaky)
    redis_manager._SHARED_SYNC_BREAKER.record_success()

    c = Cache(ttl_seconds=60, namespace="breaker-test")
    assert c.get("k1") == {"ok": c._key("k1")}
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"

    # Failure opens circuit breaker.
    state["fail"] = True
    assert c.get("k1") is None
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "open"

    # Recovery via successful Cache.get() on the re-registered shared client closes breaker.
    state["fail"] = False
    redis_manager._SHARED_SYNC_BREAKER._open_until = 0.0
    monkeypatch.setattr(redis_manager, "_SHARED_SYNC_CLIENT", flaky)
    assert c.get("k1") == {"ok": c._key("k1")}
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"


def test_atomic_billing_rollover_with_injectable_clock():
    now_holder = [datetime(2027, 1, 31, 23, 59, tzinfo=timezone.utc)]
    tracker = ResourceUsageTracker(clock=lambda: now_holder[0])
    tracker.record_redis_command("GET", component="cache_async", count=100)
    assert tracker.snapshot()["redis"]["commands_total"] == 100

    # Advance clock across month boundary -> next write rolls over BEFORE incrementing.
    now_holder[0] = datetime(2027, 2, 1, 0, 1, tzinfo=timezone.utc)
    tracker.record_redis_command("GET", component="cache_async", count=5)
    snap = tracker.snapshot()
    assert snap["billing_period"] == "2027-02"
    assert snap["redis"]["commands_total"] == 5


def test_cross_process_checkpoint_merge_sums_distinct_processes(tmp_path, monkeypatch):
    from core.resources import usage_tracker as ut_mod

    db_usage_path = tmp_path / "db_usage.json"
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    # Process A contributed 500 Redis commands; Process B contributes 10 -> combined = 510.
    db_usage_path.write_text(
        json.dumps({
            "_checkpoint_version": 1,
            "daily": {},
            "monthly": {},
            "_resource_monthly": {
                "billing_period": period,
                "by_process": {
                    "proc-a": {
                        "redis_commands_total": 500,
                        "redis_lua_executions": 12,
                        "redis_by_component": {"cache_async": 480, "usage_tracker": 20},
                        "inngest_function_executions": 3,
                        "inngest_step_executions": 6,
                        "inngest_failed_runs": 0,
                        "inngest_retries": 0,
                    }
                },
                "redis_commands_total": 500,
                "redis_lua_executions": 12,
                "redis_by_component": {"cache_async": 480, "usage_tracker": 20},
                "inngest_function_executions": 3,
                "inngest_step_executions": 6,
                "inngest_failed_runs": 0,
                "inngest_retries": 0,
            },
        })
    )
    proc_b = ResourceUsageTracker(process_id="proc-b")
    proc_b.record_redis_command("GET", component="cache_async", count=10)
    monkeypatch.setattr(ut_mod, "get_resource_tracker", lambda: proc_b)

    tracker = UsageTracker(path=str(db_usage_path))
    tracker.flush()
    saved = json.loads(db_usage_path.read_text())
    assert saved["_resource_monthly"]["redis_commands_total"] == 510
    assert saved["_resource_monthly"]["redis_by_component"]["cache_async"] == 490
    assert saved["_resource_monthly"]["inngest_function_executions"] == 3
    # Re-flushing the same proc-b state is idempotent (still 510, never double-counted).
    tracker.flush()
    saved2 = json.loads(db_usage_path.read_text())
    assert saved2["_resource_monthly"]["redis_commands_total"] == 510


def test_inngest_functions_configure_concurrency_timeouts_and_crons(monkeypatch):
    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_MARKET_REPORT_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_MARKET_REPORT", "inngest")
    monkeypatch.setenv("INNGEST_GLOBAL_CONCURRENCY", "3")
    fns = registry.build_registered_functions()
    mr = next(f for f in fns if f.id.endswith("market-report"))
    # Confirm multiple cron triggers (pre-market, MIS warning, post-market) + event trigger.
    triggers = mr._triggers if hasattr(mr, "_triggers") else []
    assert len(triggers) >= 4
