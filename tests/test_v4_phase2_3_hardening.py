"""Phase 2 & 3 (v4) tests: half-open circuit breaker, billing rollover, Redis accounting, policy enforcement."""

from __future__ import annotations

import time

from core.resources.policy import ProviderState, WorkloadClass, enforce_workload
from core.resources.redis_manager import CircuitBreaker
from core.resources.usage_tracker import ResourceUsageTracker


def test_circuit_breaker_half_open_single_flight():
    breaker = CircuitBreaker("half-open", base_delay=0.1, max_delay=0.2, log_interval_seconds=60.0)
    assert breaker.allow_request() is True
    breaker.record_failure(TimeoutError("timeout"))
    assert breaker.allow_request() is False
    assert breaker.snapshot()["state"] == "open"

    # Wait for cooldown expiry -> exactly one half-open probe allowed.
    time.sleep(0.15)
    assert breaker.allow_request() is True
    assert breaker.snapshot()["state"] == "half_open"
    assert breaker.allow_request() is False

    # Probe succeeds -> circuit closes cleanly.
    breaker.record_success()
    assert breaker.snapshot()["state"] == "closed"
    assert breaker.allow_request() is True


def test_usage_tracker_billing_period_rollover():
    tracker = ResourceUsageTracker()
    tracker.record_pg_query(estimated_bytes=2048)
    tracker.record_redis_command("GET", component="cache_async")
    tracker.record_inngest_execution(steps=1)

    assert tracker.maybe_rollover("2099-02") is True
    snap = tracker.snapshot()
    assert snap["billing_period"] == "2099-02"
    assert snap["postgres"]["queries_executed"] == 0
    assert snap["redis"]["commands_total"] == 0
    assert snap["inngest"]["function_executions"] == 0
    assert tracker.maybe_rollover("2099-02") is False


def test_enforce_workload_fail_closed_when_unavailable():
    decision = enforce_workload("neon_transfer", WorkloadClass.P0_SAFETY_CRITICAL, available=False)
    assert decision.allowed is False
    assert decision.state == ProviderState.UNAVAILABLE
