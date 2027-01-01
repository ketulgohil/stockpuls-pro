"""Phase 4 (v4) tests: feature-flagged Inngest config, guards, mutual exclusion, telemetry."""

from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from core.resources.policy import WorkloadClass
from core.workflows.config import load_inngest_config
from core.workflows.events import deterministic_operation_id
from core.workflows.guards import check_workflow_allowed, is_inngest_owner, is_legacy_owner
from core.workflows.registry import build_registered_functions, run_guarded_workflow
from core.workflows.telemetry import get_workflow_telemetry

IST = ZoneInfo("Asia/Kolkata")


def test_inngest_disabled_by_default(monkeypatch):
    monkeypatch.delenv("INNGEST_ENABLED", raising=False)
    cfg = load_inngest_config()
    assert cfg.enabled is False
    assert build_registered_functions() == []
    assert is_legacy_owner("daily_scan") is True
    assert is_inngest_owner("daily_scan") is False


def test_excluded_workloads_never_allowed_in_inngest(monkeypatch):
    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_REALTIME_STOP_LOSS_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_REALTIME_STOP_LOSS", "inngest")
    allowed, reason = check_workflow_allowed("realtime_stop_loss")
    assert allowed is False
    assert reason == "excluded_safety_critical_workload"
    assert is_inngest_owner("paper_order_execution") is False


def test_scheduler_mutual_exclusion_and_trading_day_guard(monkeypatch):
    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_DAILY_SCAN_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_DAILY_SCAN", "inngest")

    assert is_inngest_owner("daily_scan") is True
    assert is_legacy_owner("daily_scan") is False
    # Other workflows remain legacy-owned unless explicitly flipped.
    assert is_legacy_owner("market_report") is True

    # Saturday in IST => deferred cleanly.
    saturday = datetime(2027, 1, 2, 10, 0, tzinfo=IST)
    allowed, reason = check_workflow_allowed("daily_scan", require_trading_day=True, now=saturday)
    assert allowed is False
    assert reason == "non_trading_day"


def test_run_guarded_workflow_defers_cleanly_and_is_deterministic(monkeypatch):
    monkeypatch.setenv("INNGEST_ENABLED", "false")
    op1 = deterministic_operation_id("backtesting", "RELIANCE", bucket="2027-01-01")
    op2 = deterministic_operation_id("backtesting", "RELIANCE", bucket="2027-01-01")
    assert op1 == op2

    called = False

    async def body():
        nonlocal called
        called = True
        return {"ok": True}

    result = asyncio.run(
        run_guarded_workflow("backtesting", "RELIANCE", body, workload=WorkloadClass.P3_DEFERRABLE)
    )
    assert called is False
    assert result["status"] == "deferred"
    assert get_workflow_telemetry().snapshot()["deferred"] >= 1
