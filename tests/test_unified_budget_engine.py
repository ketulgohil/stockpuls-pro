"""Unit tests for Stage 4 unified resource budget engine."""

from __future__ import annotations

from datetime import datetime, timezone

from core.resources.budget_manager import (
    DECIMAL_GB,
    DECIMAL_MB,
    ResourceBudgetManager,
    load_default_budgets,
)


def test_v4_default_operating_targets(monkeypatch):
    for var in (
        "NEON_TARGET_TRANSFER_BYTES",
        "NEON_TARGET_COMPUTE_CU_HOURS",
        "NEON_TARGET_STORAGE_BYTES",
        "UPSTASH_TARGET_COMMANDS_LIMIT",
        "INNGEST_TARGET_EXECUTIONS_LIMIT",
    ):
        monkeypatch.delenv(var, raising=False)
    budgets = load_default_budgets()
    assert budgets["neon_transfer"].operating_target == 3.5 * DECIMAL_GB
    assert budgets["neon_transfer"].monthly_allowance == 5.0 * DECIMAL_GB
    assert budgets["neon_compute"].operating_target == 70.0
    assert budgets["neon_storage"].operating_target == 500 * DECIMAL_MB
    assert budgets["upstash_redis"].operating_target == 350_000.0
    assert budgets["inngest"].operating_target == 10_000.0
    assert "railway" in budgets


def test_dynamic_daily_budget_and_conservation_modes():
    mgr = ResourceBudgetManager(load_default_budgets())
    now = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)

    f_normal = mgr.forecast("upstash_redis", 100_000, now=now, is_trading_day_today=True)
    f_weekend = mgr.forecast("upstash_redis", 100_000, now=now, is_trading_day_today=False)
    assert f_normal.conservation_mode == "normal"
    assert f_normal.dynamic_daily_budget > f_weekend.dynamic_daily_budget
    assert f_normal.billing_period_reset_at == "2027-02-01T00:00:00+00:00"

    assert mgr.forecast("upstash_redis", 220_000, now=now).conservation_mode == "warning"
    assert mgr.forecast("upstash_redis", 280_000, now=now).conservation_mode == "conservation"
    assert mgr.forecast("upstash_redis", 330_000, now=now).conservation_mode == "critical_conservation"
