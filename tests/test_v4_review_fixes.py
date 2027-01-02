"""Regression tests for Production Resource Stability v4 review fixes."""

from __future__ import annotations

import datetime as dt
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import pytest

from api import alerts, paper_trading
from core.resources.budget_manager import DECIMAL_GB, ResourceBudgetManager, load_default_budgets
from core.resources.policy import ProviderState, ResourcePolicyEngine, WorkloadClass
from core.resources.provider_metrics import collect_provider_metrics
from core.trader_core import IST
from core.workflows.config import WORKFLOW_NAMES
from core.workflows.registry import _event_reference_datetime, _make_workflow_handler, _clear_completed_ops_for_tests
from core.workflows.telemetry import get_workflow_telemetry
from main import app


def test_resources_status_requires_auth_and_returns_effective_owners(monkeypatch):
    monkeypatch.setenv("HOSTING_PROVIDER", "railway")
    monkeypatch.setenv("DATABASE_PROVIDER", "neon")
    monkeypatch.setenv("REDIS_PROVIDER", "upstash")
    import core.resources.budget_manager as bm
    monkeypatch.setattr(bm, "_DEFAULT_BUDGET_MANAGER", bm.ResourceBudgetManager(bm.load_default_budgets()))
    monkeypatch.setenv("APP_API_KEY", "test-secret-key")
    monkeypatch.setattr("core.auth.get_api_key", lambda: "test-secret-key")
    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_RESOURCE_MONITORING_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_RESOURCE_MONITORING", "inngest")
    monkeypatch.setenv("INNGEST_WORKFLOW_MAINTENANCE_ENABLED", "false")
    monkeypatch.setenv("SCHEDULER_OWNER_MAINTENANCE", "inngest")
    monkeypatch.delenv("NEON_REPORTED_COMPUTE_CU_HOURS", raising=False)
    monkeypatch.delenv("NEON_REPORTED_STORAGE_BYTES", raising=False)
    monkeypatch.delenv("RAILWAY_REPORTED_SPEND_USD", raising=False)

    client = TestClient(app)
    assert client.get("/api/resources/status").status_code in {401, 403}

    resp = client.get("/api/resources/status", headers={"X-API-Key": "test-secret-key"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["inngest"]["effective_owners"]["resource_monitoring"] == "inngest"
    assert body["inngest"]["effective_owners"]["maintenance"] == "legacy"
    assert set(body["inngest"]["effective_owners"].keys()) == set(WORKFLOW_NAMES)
    assert body["inngest"]["enabled_workflows"] == ["resource_monitoring"]
    # Unknown metrics must NEVER be reported as zero consumed / full quota remaining.
    assert body["forecasts"]["neon_compute"] is None
    assert body["policy"]["states"]["neon_compute"] == "unknown"


def test_neon_storage_default_allowance_is_1gb(monkeypatch):
    monkeypatch.delenv("NEON_MONTHLY_STORAGE_BYTES", raising=False)
    budgets = load_default_budgets()
    assert budgets["neon_storage"].monthly_allowance == 1 * DECIMAL_GB


def test_env_configured_metrics_are_marked_stale_without_fake_timestamp(monkeypatch):
    monkeypatch.setenv("NEON_REPORTED_COMPUTE_CU_HOURS", "12.5")
    metrics = collect_provider_metrics()
    nc = metrics["providers"]["neon_compute"]
    assert nc["source"] == "env_configured"
    assert nc["stale"] is True
    assert nc["observed_at"] is None


def test_alert_loop_preserves_non_session_only_rules_off_hours(monkeypatch):
    off_hours_dt = dt.datetime(2027, 1, 6, 3, 0, tzinfo=IST)
    monkeypatch.setattr(alerts, "_MONITOR_DOCUMENT_CACHE", {
        alerts.ALERTS_FILE: (("stamp",), {"rules": [{"symbol": "RELIANCE", "session_only": False}]}),
    })
    with (
        patch("core.db_usage.optional_background_interval", side_effect=lambda s: float(s)),
        patch.object(alerts, "is_trading_day", side_effect=lambda d: d.weekday() < 5),
    ):
        assert alerts._has_active_off_hours_rules(off_hours_dt) is True
        assert alerts._alert_loop_interval(15, off_hours_dt) == 60.0


def test_target_critical_conservation_defers_p3_workload():
    mgr = ResourceBudgetManager(load_default_budgets())
    engine = ResourcePolicyEngine()
    now = dt.datetime(2027, 1, 28, 12, 0, tzinfo=dt.timezone.utc)
    # 330k / 350k target = 94% -> critical_conservation (66% of 500k hard quota, projected <80%)
    forecast = mgr.forecast("upstash_redis", 330_000, now=now)
    assert forecast.conservation_mode == "critical_conservation"
    decision = engine.decide("upstash_redis", WorkloadClass.P3_DEFERRABLE, forecast)
    assert decision.allowed is False
    assert decision.reason == "target_critical_conservation_deferred"
    # P0 remains protected.
    p0 = engine.decide("upstash_redis", WorkloadClass.P0_SAFETY_CRITICAL, forecast)
    assert p0.allowed is True


def test_inngest_operation_id_uses_event_ts_not_wall_clock():
    # 2027-01-02T03:00:00Z -> 2027-01-02T08:30:00+05:30 IST
    ts_ms = int(dt.datetime(2027, 1, 2, 3, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
    ev = SimpleNamespace(ts=ts_ms, id="evt-123", name="inngest/scheduled.timer", data={})
    ref = _event_reference_datetime(ev)
    assert ref.hour == 8 and ref.minute == 30 and ref.day == 2


@pytest.mark.asyncio
async def test_inngest_handler_records_failure_and_retry_telemetry(monkeypatch):
    _clear_completed_ops_for_tests()
    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_MAINTENANCE_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_MAINTENANCE", "inngest")

    handler = _make_workflow_handler("maintenance", WorkloadClass.P2_SCHEDULED, False)
    before = get_workflow_telemetry().snapshot()["by_workflow"].get("maintenance", {"failed": 0, "retried": 0})

    class FailingStep:
        async def run(self, step_id, fn):
            raise RuntimeError("transient failure")

    ctx = SimpleNamespace(
        event=SimpleNamespace(id="evt-fail-1", ts=1798858800000, name="inngest/scheduled.timer", data={}),
        attempt=1,
        step=FailingStep(),
    )
    with pytest.raises(RuntimeError, match="transient failure"):
        await handler(ctx)

    after = get_workflow_telemetry().snapshot()["by_workflow"]["maintenance"]
    assert after["failed"] == before.get("failed", 0) + 1
    assert after["retried"] == before.get("retried", 0) + 1


def test_reporting_cache_bypassed_when_manual_control_blocked():
    from api import upstox_trading
    fake_control = SimpleNamespace(locally_blocked=True)
    orig = dict(getattr(upstox_trading.paper_repo, "_controls", {}))
    try:
        upstox_trading.paper_repo._controls = {"manual_desk": fake_control}
        assert paper_trading._reporting_cache_is_bypassed() is True
    finally:
        upstox_trading.paper_repo._controls = orig
