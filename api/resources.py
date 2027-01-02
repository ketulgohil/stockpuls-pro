"""Operator-only System Health & Resource Usage API.

Exposes aggregated provider metrics, budget forecasts, policy states, and
runtime health without revealing credentials, DSNs, or sensitive payloads.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from core.auth import verify_api_key
from core.resources.budget_manager import get_budget_manager
from core.resources.health import runtime_health_snapshot
from core.resources.policy import get_policy_engine
from core.resources.provider_metrics import collect_provider_metrics
from core.resources.redis_manager import _SHARED_SYNC_BREAKER

router = APIRouter(
    prefix="/api/resources",
    tags=["Resources & System Health"],
    dependencies=[Depends(verify_api_key)],
)


@router.get("/status")
async def get_resource_status(request: Request):
    """Return unified provider metrics, budget forecasts, policy, and runtime health."""
    metrics = collect_provider_metrics()
    budget_manager = get_budget_manager()
    policy_engine = get_policy_engine()

    providers = metrics.get("providers", {})
    forecasts = {}
    policy_states = {}

    for resource_key in ("neon_transfer", "neon_compute", "neon_storage", "upstash_redis", "inngest", "railway"):
        metric = providers.get(resource_key, {})
        source = metric.get("source", "unknown")
        applicable = metric.get("applicable", source != "not_applicable")
        if not applicable or source == "not_applicable":
            forecasts[resource_key] = None
            policy_states[resource_key] = "not_applicable"
            continue
        reported = metric.get("provider_reported")
        estimated = metric.get("app_estimated", 0.0)
        has_signal = (source != "unknown") and ((reported is not None) or (float(estimated or 0.0) > 0.0))
        if budget_manager.has_budget(resource_key):
            if has_signal:
                consumed = reported if reported is not None else estimated
                forecast = budget_manager.forecast_or_none(
                    resource_key,
                    consumed,
                    measurement_source=source,
                )
                forecasts[resource_key] = forecast.to_dict() if forecast is not None else None
                state = policy_engine.evaluate(resource_key, forecast, available=True)
            else:
                # Never display unknown usage as zero consumption or full quota remaining.
                forecasts[resource_key] = None
                state = policy_engine.evaluate(resource_key, None, available=True)
            policy_states[resource_key] = state.value
        else:
            forecasts[resource_key] = None
            policy_states[resource_key] = "not_applicable"

    worker_runtime = getattr(request.app.state, "worker_runtime", None)
    lag_monitor = getattr(request.app.state, "event_loop_lag_monitor", None)
    runtime = runtime_health_snapshot(
        worker_runtime=worker_runtime,
        lag_monitor=lag_monitor,
    )

    from core.workflows.config import WORKFLOW_NAMES, load_inngest_config
    from core.workflows.telemetry import get_workflow_telemetry

    wf_cfg = load_inngest_config()
    wf_telemetry = get_workflow_telemetry().snapshot()
    effective_owners = {wf: wf_cfg.owner_for(wf) for wf in WORKFLOW_NAMES}
    enabled_workflows = sorted(
        wf for wf in WORKFLOW_NAMES if wf_cfg.owner_for(wf) == "inngest"
    )

    paper_safety = {}
    try:
        from api import paper_trading
        desk = paper_trading.trial_desk
        control = getattr(desk, "_execution_control", None)
        suspended = bool(control.locally_blocked) if control is not None else False
        paper_safety = {
            "execution_suspended": suspended,
            "requires_reconciliation": suspended,
            "last_successful_sync_at": getattr(desk, "_last_successful_sync_at", None),
            "authoritative_loaded": bool(getattr(desk, "_authoritative_loaded", False)),
            "status": getattr(desk, "status", "unknown"),
        }
    except Exception:
        paper_safety = {"status": "unavailable"}

    return {
        "captured_at": metrics["captured_at"],
        "deployment": metrics.get("deployment", {}),
        "local_resources": metrics.get("local_resources", {}),
        "providers": providers,
        "forecasts": forecasts,
        "policy": {
            **policy_engine.snapshot(),
            "states": policy_states,
        },
        "postgres": metrics["postgres"],
        "redis": {
            **metrics["redis"],
            "shared_sync_circuit_breaker": _SHARED_SYNC_BREAKER.snapshot(),
        },
        "inngest": {
            **metrics["inngest"],
            "enabled": wf_cfg.enabled,
            "monthly_budget": wf_cfg.monthly_budget,
            "scheduler_owner": dict(wf_cfg.scheduler_owner),
            "workflow_enabled": dict(wf_cfg.workflow_enabled),
            "effective_owners": effective_owners,
            "enabled_workflows": enabled_workflows,
            "workflows": wf_telemetry,
        },
        "railway": metrics.get("railway", {}),
        "paper_safety": paper_safety,
        "runtime": runtime,
        "observability_overhead": metrics["observability_overhead"],
    }
