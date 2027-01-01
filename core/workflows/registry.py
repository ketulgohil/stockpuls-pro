"""Feature-flagged registry of resource-aware, idempotent Inngest workflows.

Each workflow reuses existing domain logic and checks `check_workflow_allowed()`
before executing expensive steps. Deferrals return cleanly without retry storms.
"""

from __future__ import annotations

from collections import OrderedDict
import logging
import threading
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

_COMPLETED_OPS_LOCK = threading.Lock()
_COMPLETED_OPS: OrderedDict[str, dict[str, Any]] = OrderedDict()
_MAX_COMPLETED_OPS = 2000


def _get_completed_op(op_id: str) -> dict[str, Any] | None:
    with _COMPLETED_OPS_LOCK:
        cached = _COMPLETED_OPS.get(op_id)
        if cached is not None:
            _COMPLETED_OPS.move_to_end(op_id)
            return dict(cached)
    return None


def _record_completed_op(op_id: str, payload: dict[str, Any]) -> None:
    with _COMPLETED_OPS_LOCK:
        _COMPLETED_OPS[op_id] = dict(payload)
        _COMPLETED_OPS.move_to_end(op_id)
        while len(_COMPLETED_OPS) > _MAX_COMPLETED_OPS:
            _COMPLETED_OPS.popitem(last=False)


async def run_guarded_workflow(
    workflow: str,
    scope: str,
    fn,
    *,
    workload: WorkloadClass = WorkloadClass.P2_SCHEDULED,
    require_trading_day: bool = False,
    bucket: str | None = None,
) -> dict[str, Any]:
    """Execute one idempotent, policy-gated workflow step with telemetry."""
    op_id = deterministic_operation_id(workflow, scope, bucket=bucket)
    existing = _get_completed_op(op_id)
    if existing is not None:
        return {**existing, "deduplicated": True}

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
    outcome = {"status": "ok", "workflow": workflow, "operation_id": op_id, "result": result}
    _record_completed_op(op_id, outcome)
    return outcome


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
    from datetime import datetime
    from core.trader_core import IST

    if workflow == "resource_monitoring":
        from core.db_usage import _neon_monitor
        snap = await asyncio.to_thread(_neon_monitor.refresh)
        return {"refreshed": True, "stale": bool(snap and snap.get("stale"))}
    if workflow == "maintenance":
        from core.db_usage import flush_usage
        await asyncio.to_thread(flush_usage)
        return {"flushed": True}
    if workflow == "daily_scan":
        from api import paper_trading
        result = await asyncio.to_thread(paper_trading.trial_desk.run_discovery, datetime.now(IST))
        return {"workflow": workflow, "ran": True, "has_result": result is not None}
    if workflow == "market_report":
        from core.telegram_digest import send_daily_digest
        sent = await asyncio.to_thread(send_daily_digest)
        return {"workflow": workflow, "sent": bool(sent)}
    if workflow == "ai_recommendations":
        from core.portfolio_recommendations import run_daily_portfolio_recommendations
        result = await asyncio.to_thread(run_daily_portfolio_recommendations)
        return {"workflow": workflow, "ran": True, "has_result": result is not None}
    if workflow == "backtesting":
        from core.backtest import run_backtest
        symbol = str(payload.get("symbol") or "").strip().upper()
        if not symbol:
            return {"workflow": workflow, "skipped": True, "reason": "missing_symbol"}
        res = await asyncio.to_thread(
            run_backtest,
            symbol,
            str(payload.get("strategy") or "sma_crossover"),
            period=str(payload.get("period") or "6mo"),
        )
        return {"workflow": workflow, "symbol": symbol, "completed": res is not None}
    if workflow == "strategy_validation":
        from core.strategy_lab.validation import validate_strategy_by_id
        strategy_id = payload.get("strategy_id")
        if not strategy_id:
            return {"workflow": workflow, "skipped": True, "reason": "missing_strategy_id"}
        res = await asyncio.to_thread(validate_strategy_by_id, str(strategy_id))
        return {"workflow": workflow, "strategy_id": str(strategy_id), "completed": res is not None}
    return {"workflow": workflow, "accepted": False, "reason": "unknown_workflow"}
