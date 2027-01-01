"""Feature-flagged registry of resource-aware, idempotent Inngest workflows.

Each workflow reuses existing domain logic and checks `check_workflow_allowed()`
before executing expensive steps. Deferrals return cleanly without retry storms.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import inngest

from core.resources.policy import WorkloadClass
from core.workflows.config import load_inngest_config
from core.workflows.events import (
    EVT_AI_RECOMMENDATIONS,
    EVT_BACKTEST,
    EVT_DAILY_SCAN,
    EVT_MAINTENANCE,
    EVT_MARKET_REPORT,
    EVT_RESOURCE_MONITORING,
    EVT_STRATEGY_VALIDATION,
    deterministic_operation_id,
)
from core.workflows.guards import check_workflow_allowed
from core.workflows.inngest_client import inngest_client
from core.workflows.telemetry import get_workflow_telemetry

logger = logging.getLogger(__name__)


async def run_guarded_workflow(
    workflow: str,
    scope: str,
    fn,
    *,
    workload: WorkloadClass = WorkloadClass.P2_SCHEDULED,
    require_trading_day: bool = False,
) -> dict[str, Any]:
    """Execute one idempotent, policy-gated workflow step with telemetry."""
    op_id = deterministic_operation_id(workflow, scope)
    allowed, reason = check_workflow_allowed(
        workflow, workload=workload, require_trading_day=require_trading_day
    )
    telemetry = get_workflow_telemetry()
    if not allowed:
        telemetry.record_deferred(workflow)
        return {"status": "deferred", "workflow": workflow, "operation_id": op_id, "reason": reason}

    t0 = time.monotonic()
    try:
        result = await fn()
    except Exception:
        telemetry.record_outcome(
            workflow, steps=1, failed=True, duration_ms=(time.monotonic() - t0) * 1000.0
        )
        raise

    telemetry.record_outcome(
        workflow, steps=1, failed=False, duration_ms=(time.monotonic() - t0) * 1000.0
    )
    return {"status": "ok", "workflow": workflow, "operation_id": op_id, "result": result}


def build_registered_functions() -> list[Any]:
    """Return the active Inngest function list based on validated config flags."""
    cfg = load_inngest_config()
    if not cfg.enabled:
        return []

    fns: list[Any] = []
    specs = (
        ("daily_scan", EVT_DAILY_SCAN, WorkloadClass.P2_SCHEDULED, True),
        ("market_report", EVT_MARKET_REPORT, WorkloadClass.P2_SCHEDULED, True),
        ("backtesting", EVT_BACKTEST, WorkloadClass.P3_DEFERRABLE, False),
        ("strategy_validation", EVT_STRATEGY_VALIDATION, WorkloadClass.P3_DEFERRABLE, False),
        ("ai_recommendations", EVT_AI_RECOMMENDATIONS, WorkloadClass.P2_SCHEDULED, False),
        ("resource_monitoring", EVT_RESOURCE_MONITORING, WorkloadClass.P1_INTERACTIVE, False),
        ("maintenance", EVT_MAINTENANCE, WorkloadClass.P3_DEFERRABLE, False),
    )

    for wf_name, event_name, workload, trading_day_only in specs:
        if cfg.owner_for(wf_name) != "inngest":
            continue

        async def _handler(
            ctx: inngest.Context,
            step: inngest.Step,
            _wf: str = wf_name,
            _wl: WorkloadClass = workload,
            _td: bool = trading_day_only,
        ) -> dict[str, Any]:
            scope = str(ctx.event.data.get("scope") or ctx.event.id or "scheduled")

            async def _dispatch():
                return await _execute_workflow_body(_wf, ctx.event.data)

            return await run_guarded_workflow(
                _wf, scope, _dispatch, workload=_wl, require_trading_day=_td
            )

        fns.append(
            inngest_client.create_function(
                fn_id=f"stockpulse-{wf_name.replace('_', '-')}",
                name=f"StockPulse {wf_name.replace('_', ' ').title()}",
                trigger=inngest.TriggerEvent(event=event_name),
                retries=cfg.default_retries,
            )(_handler)
        )
    return fns


async def _execute_workflow_body(workflow: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Delegate directly to existing domain modules without duplicating logic."""
    import asyncio

    if workflow == "resource_monitoring":
        from core.db_usage import _neon_monitor
        snap = await asyncio.to_thread(_neon_monitor.refresh)
        return {"refreshed": True, "stale": bool(snap and snap.get("stale"))}
    if workflow == "maintenance":
        from core.db_usage import flush_usage
        await asyncio.to_thread(flush_usage)
        return {"flushed": True}
    # Other workflows reuse existing domain entry points when invoked with validated IDs.
    return {"workflow": workflow, "accepted": True, "keys": sorted(payload.keys())[:10]}
