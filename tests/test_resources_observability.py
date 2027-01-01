"""Unit tests for Phase 1 & Phase 3 centralized observability, budgets, and policy."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from core.resources.budget_manager import (
    DECIMAL_GB,
    ResourceBudget,
    ResourceBudgetManager,
)
from core.resources.health import (
    EventLoopLagMonitor,
    record_startup_duration_ms,
    runtime_health_snapshot,
)
from core.resources.policy import (
    PolicyThresholds,
    ProviderState,
    ResourcePolicyEngine,
    WorkloadClass,
)
from core.resources.provider_metrics import collect_provider_metrics
from core.resources.usage_tracker import ResourceUsageTracker


def test_usage_tracker_bounds_labels_and_tracks_metrics():
    tracker = ResourceUsageTracker()
    tracker.record_pg_query(duration_ms=12.5, estimated_bytes=1024, rows=5, failed=False)
    tracker.record_pg_query(duration_ms=3.0, estimated_bytes=0, rows=0, failed=True)

    # Unknown component and command labels must collapse into bounded buckets.
    tracker.record_redis_command("CUSTOM_CMD", component="user-12345")
    tracker.record_redis_command("EVAL", component="usage_tracker", failed=True)
    tracker.record_redis_connection(failed=True)
    tracker.record_redis_cache_event("hit")
    tracker.record_redis_cache_event("miss")
    tracker.record_redis_cache_event("fallback")
    tracker.record_inngest_execution(steps=2, failed=False, retried=True)
    tracker.set_inngest_queue_depth(4)
    tracker.record_flush(1.8)

    snap = tracker.snapshot()
    assert snap["postgres"]["queries_executed"] == 2
    assert snap["postgres"]["failed_queries"] == 1
    assert snap["postgres"]["estimated_result_bytes"] == 1024
    assert snap["postgres"]["measurement_source"] == "app_estimated"

    assert snap["redis"]["commands_total"] == 2
    assert snap["redis"]["lua_executions"] == 1
    assert snap["redis"]["command_failures"] == 1
    assert snap["redis"]["connection_failures"] == 1
    assert "user-12345" not in snap["redis"]["commands_by_component"]
    assert snap["redis"]["commands_by_component"]["other"] == 1
    assert "CUSTOM_CMD" not in snap["redis"]["commands_by_type"]
    assert snap["redis"]["commands_by_type"]["OTHER"] == 1

    assert snap["inngest"]["function_executions"] == 1
    assert snap["inngest"]["step_executions"] == 2
    assert snap["inngest"]["retries"] == 1
    assert snap["inngest"]["queue_depth"] == 4
    assert snap["observability_overhead"]["flush_count"] == 1


def test_budget_manager_uses_decimal_gb_and_projects_exhaustion():
    manager = ResourceBudgetManager(
        budgets={
            "neon_transfer": ResourceBudget(
                resource="neon_transfer",
                unit="bytes",
                monthly_allowance=5 * DECIMAL_GB,
                operating_target=3 * DECIMAL_GB,
            )
        }
    )
    # Day 2 (1 full day elapsed) with 1 GB consumed => 1 GB/day => exhaustion in 4 days.
    now = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc)
    forecast = manager.forecast("neon_transfer", 1 * DECIMAL_GB, now=now)
    assert forecast.utilization_ratio == pytest.approx(0.2, abs=1e-4)
    assert forecast.daily_burn_rate == pytest.approx(1 * DECIMAL_GB, abs=100)
    assert forecast.projected_month_end_ratio > 1.0
    assert forecast.days_until_exhaustion == pytest.approx(4.0, abs=0.05)
    assert forecast.projected_exhaustion_date == "2027-01-06"


def test_policy_engine_burn_rate_hysteresis_and_p0_safety():
    manager = ResourceBudgetManager(
        budgets={
            "neon_transfer": ResourceBudget(
                resource="neon_transfer",
                unit="bytes",
                monthly_allowance=5 * DECIMAL_GB,
                operating_target=3 * DECIMAL_GB,
            )
        }
    )
    engine = ResourcePolicyEngine(PolicyThresholds(hysteresis=0.03))

    # Only 20% consumed on day 2, but projected exhaustion >125% => RESTRICTED early.
    early = manager.forecast(
        "neon_transfer", 1 * DECIMAL_GB,
        now=datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc),
    )
    assert engine.evaluate("neon_transfer", early) == ProviderState.RESTRICTED
    assert engine.decide("neon_transfer", WorkloadClass.P3_DEFERRABLE, early).allowed is False
    assert engine.decide("neon_transfer", WorkloadClass.P0_SAFETY_CRITICAL, early).allowed is True

    # Unknown usage must be conservative (block P3), never treated as 0.
    assert engine.decide("neon_transfer", WorkloadClass.P3_DEFERRABLE, None).allowed is False
    assert engine.decide("neon_transfer", WorkloadClass.P1_INTERACTIVE, None).allowed is True

    # Unavailable must fail closed even for P0.
    p0_down = engine.decide("neon_transfer", WorkloadClass.P0_SAFETY_CRITICAL, early, available=False)
    assert p0_down.allowed is False
    assert p0_down.state == ProviderState.UNAVAILABLE

    # Hysteresis keeps CRITICAL until utilization drops below 0.95 - 0.03 = 0.92.
    hysteresis_engine = ResourcePolicyEngine(PolicyThresholds(hysteresis=0.03))
    now_end = datetime(2027, 1, 31, 12, 0, tzinfo=timezone.utc)
    f_crit = manager.forecast("neon_transfer", 4.8 * DECIMAL_GB, now=now_end)  # 96%
    f_93 = manager.forecast("neon_transfer", 4.65 * DECIMAL_GB, now=now_end)  # 93%
    f_90 = manager.forecast("neon_transfer", 4.5 * DECIMAL_GB, now=now_end)  # 90%
    assert hysteresis_engine.evaluate("neon_transfer", f_crit) == ProviderState.CRITICAL
    assert hysteresis_engine.evaluate("neon_transfer", f_93) == ProviderState.CRITICAL
    assert hysteresis_engine.evaluate("neon_transfer", f_90) == ProviderState.RESTRICTED


def test_policy_engine_audited_override():
    engine = ResourcePolicyEngine()
    engine.set_override("upstash_redis", ProviderState.CONSERVATION, operator="admin", reason="incident")
    assert engine.evaluate("upstash_redis", None) == ProviderState.CONSERVATION
    snap = engine.snapshot()
    assert snap["overrides"]["upstash_redis"]["operator"] == "admin"
    assert snap["recent_audit"][-1]["action"] == "set_override"
    engine.clear_override("upstash_redis", operator="admin")
    assert engine.evaluate("upstash_redis", None) == ProviderState.UNKNOWN


def test_provider_metrics_and_runtime_health_snapshot():
    record_startup_duration_ms(123.4)
    lag = EventLoopLagMonitor()
    lag.record_sample(4.2)
    lag.record_sample(8.8)

    health = runtime_health_snapshot(lag_monitor=lag)
    assert health["startup_duration_ms"] == 123.4
    assert health["event_loop_lag"]["max_lag_ms"] == 8.8
    assert health["event_loop_lag"]["avg_lag_ms"] == pytest.approx(6.5, abs=0.05)

    metrics = collect_provider_metrics()
    assert "neon_transfer" in metrics["providers"]
    assert "upstash_redis" in metrics["providers"]
    assert metrics["providers"]["upstash_redis"]["source"] == "app_estimated"
    assert "pools" in metrics["postgres"]
