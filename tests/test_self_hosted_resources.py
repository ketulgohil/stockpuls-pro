"""Tests for provider-aware cloud, self-hosted, and hybrid resource management."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from core import cache as cache_mod
from core import db_usage
from core.resources.budget_manager import ResourceBudgetManager, load_default_budgets
from core.resources.local_monitor import LocalResourceMonitor, LocalThresholds
from core.resources.policy import ProviderState, WorkloadClass, enforce_workload
from core.resources.provider_metrics import collect_provider_metrics
from core.resources.providers import ProviderConfigError, load_provider_config
from core.resources.usage_tracker import get_resource_tracker
from main import app


def _clear_provider_env(monkeypatch):
    for var in (
        "HOSTING_PROVIDER",
        "DATABASE_PROVIDER",
        "REDIS_PROVIDER",
        "INNGEST_ENABLED",
        "NEON_MONTHLY_TRANSFER_QUOTA_BYTES",
        "DB_DAILY_RESULT_BYTES_QUOTA",
    ):
        monkeypatch.delenv(var, raising=False)


def test_default_cloud_provider_config_preserves_railway_behavior(monkeypatch):
    _clear_provider_env(monkeypatch)
    cfg = load_provider_config()
    assert cfg.mode == "cloud"
    assert cfg.is_railway is True
    assert cfg.uses_neon is True
    assert cfg.uses_upstash is True
    budgets = load_default_budgets(cfg)
    assert {"neon_transfer", "neon_compute", "neon_storage", "upstash_redis", "inngest", "railway"} <= budgets.keys()


def test_self_hosted_config_disables_cloud_budgets_without_fake_quotas(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("REDIS_PROVIDER", "local")
    monkeypatch.setenv("INNGEST_ENABLED", "true")

    cfg = load_provider_config()
    assert cfg.mode == "self_hosted"
    assert cfg.uses_local_db is True
    assert cfg.uses_local_redis is True
    assert cfg.uses_neon is False
    assert cfg.uses_upstash is False
    assert cfg.is_railway is False

    budgets = load_default_budgets(cfg)
    assert "neon_transfer" not in budgets
    assert "neon_compute" not in budgets
    assert "neon_storage" not in budgets
    assert "upstash_redis" not in budgets
    assert "railway" not in budgets
    assert "inngest" in budgets  # Kept when Inngest is enabled!

    mgr = ResourceBudgetManager(budgets)
    assert mgr.has_budget("neon_transfer") is False
    assert mgr.forecast_or_none("neon_transfer", 123.0) is None


def test_hybrid_provider_config_independent_selection(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "neon")
    monkeypatch.setenv("REDIS_PROVIDER", "local")

    cfg = load_provider_config()
    assert cfg.mode == "hybrid"
    assert cfg.uses_neon is True
    assert cfg.uses_local_redis is True
    budgets = load_default_budgets(cfg)
    assert "neon_transfer" in budgets
    assert "upstash_redis" not in budgets
    assert "railway" not in budgets


def test_invalid_provider_config_rejected(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "heroku")
    with pytest.raises(ProviderConfigError):
        load_provider_config()

    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "sqlite_magic")
    with pytest.raises(ProviderConfigError):
        load_provider_config()

    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("REDIS_PROVIDER", "memcached")
    with pytest.raises(ProviderConfigError):
        load_provider_config()


def test_local_mode_marks_cloud_providers_not_applicable_and_skips_neon_poll(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("REDIS_PROVIDER", "local")

    metrics = collect_provider_metrics()
    assert metrics["deployment"]["mode"] == "self_hosted"
    for key in ("neon_transfer", "neon_compute", "neon_storage", "upstash_redis", "railway"):
        assert metrics["providers"][key]["source"] == "not_applicable"
        assert metrics["providers"][key]["applicable"] is False

    # NeonQuotaMonitor.refresh() must skip HTTP calls for local PostgreSQL.
    monitor = db_usage.NeonQuotaMonitor(fetcher=lambda **kw: (_ for _ in ()).throw(AssertionError("should not fetch")))
    res = monitor.refresh()
    assert res["source"] == "not_applicable"
    assert res["applicable"] is False


def test_local_redis_not_restricted_by_upstash_command_quota(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("REDIS_PROVIDER", "local")

    cache_mod._reset_redis_budget_gate_cache_for_tests()
    tracker = get_resource_tracker()
    tracker.reset()
    tracker.record_redis_command("GET", component="cache_async", count=900_000)

    decision = enforce_workload("upstash_redis", WorkloadClass.P3_DEFERRABLE)
    assert decision.allowed is True
    assert decision.state == ProviderState.NOT_APPLICABLE

    with patch("core.resources.local_monitor.get_local_resource_monitor") as mock_mon:
        mock_mon.return_value.snapshot.return_value = {"overall_status": "healthy", "component_states": {"redis_memory": "healthy"}}
        assert cache_mod._redis_optional_writes_allowed() is True

    tracker.reset()
    cache_mod._reset_redis_budget_gate_cache_for_tests()


def test_local_monitor_thresholds_hysteresis_and_missing_values():
    mon = LocalResourceMonitor(LocalThresholds(
        ram_warning_pct=75.0,
        ram_critical_pct=90.0,
        hysteresis_pct=5.0,
    ))
    overall, comps = mon.evaluate_metrics(
        cpu_pct=None, ram_pct=92.0, disk_pct=None, temp_c=None, redis_mem_pct=None, pg_conn_pct=None,
    )
    assert overall == "critical"
    assert comps["ram"] == "critical"
    assert comps["cpu"] == "unavailable"
    assert comps["temperature"] == "unavailable"

    # Hysteresis: 87% (> 90 - 5) remains critical.
    overall2, comps2 = mon.evaluate_metrics(
        cpu_pct=None, ram_pct=87.0, disk_pct=None, temp_c=None, redis_mem_pct=None, pg_conn_pct=None,
    )
    assert overall2 == "critical"
    assert comps2["ram"] == "critical"

    # Drops to 84% (<= 85) -> steps down to warning.
    overall3, comps3 = mon.evaluate_metrics(
        cpu_pct=None, ram_pct=84.0, disk_pct=None, temp_c=None, redis_mem_pct=None, pg_conn_pct=None,
    )
    assert overall3 == "warning"
    assert comps3["ram"] == "warning"

    # Drops to 69% (<= 70) -> recovers to healthy.
    overall4, comps4 = mon.evaluate_metrics(
        cpu_pct=None, ram_pct=69.0, disk_pct=None, temp_c=None, redis_mem_pct=None, pg_conn_pct=None,
    )
    assert overall4 == "healthy"
    assert comps4["ram"] == "healthy"


def test_local_critical_pressure_defers_p3_but_preserves_p0(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("REDIS_PROVIDER", "local")

    with patch("core.resources.local_monitor.get_local_resource_monitor") as mock_mon:
        mock_mon.return_value.snapshot.return_value = {"overall_status": "critical", "component_states": {"ram": "critical"}}
        p3 = enforce_workload("neon_transfer", WorkloadClass.P3_DEFERRABLE)
        assert p3.allowed is False
        assert p3.reason == "local_resource_critical_deferred"

        p0 = enforce_workload("neon_transfer", WorkloadClass.P0_SAFETY_CRITICAL)
        assert p0.allowed is True

        policy = db_usage.conservation_policy()
        assert policy["level"] == "suspend_optional"


def test_resources_status_endpoint_self_hosted_response(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("HOSTING_PROVIDER", "self_hosted")
    monkeypatch.setenv("DATABASE_PROVIDER", "local")
    monkeypatch.setenv("REDIS_PROVIDER", "local")
    monkeypatch.setattr("core.auth.get_api_key", lambda: "test-key")

    client = TestClient(app)
    resp = client.get("/api/resources/status", headers={"X-API-Key": "test-key"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["deployment"]["mode"] == "self_hosted"
    assert body["policy"]["states"]["neon_transfer"] == "not_applicable"
    assert body["policy"]["states"]["upstash_redis"] == "not_applicable"
    assert body["policy"]["states"]["railway"] == "not_applicable"
    assert body["forecasts"]["neon_transfer"] is None
    assert "local_resources" in body
