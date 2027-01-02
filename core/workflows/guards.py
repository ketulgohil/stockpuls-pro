"""Runtime guards for Inngest workflows: policy, budget, scheduler exclusion & market calendar."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from core.resources.policy import WorkloadClass, enforce_workload
from core.workflows.config import EXCLUDED_WORKLOADS, load_inngest_config

IST = ZoneInfo("Asia/Kolkata")


def is_inngest_owner(workflow: str) -> bool:
    """True iff Inngest exclusively owns `workflow` (prevents duplicate scheduling)."""
    if workflow in EXCLUDED_WORKLOADS:
        return False
    return load_inngest_config().owner_for(workflow) == "inngest"


def is_legacy_owner(workflow: str) -> bool:
    """True iff the legacy in-process scheduler owns `workflow`."""
    return not is_inngest_owner(workflow)


def is_trading_day(now: datetime | None = None) -> bool:
    """Return True iff `now` (IST) is a confirmed NSE trading day.

    Fails conservatively (returns False) if the market calendar is unavailable.
    """
    current = (now or datetime.now(IST)).astimezone(IST)
    if current.weekday() >= 5:
        return False
    try:
        from core.trader_core import get_default_calendar
        cal = get_default_calendar()
        if hasattr(cal, "is_trading_day"):
            return bool(cal.is_trading_day(current.date()))
        return False
    except Exception:
        return False


def check_workflow_allowed(
    workflow: str,
    *,
    workload: WorkloadClass = WorkloadClass.P2_SCHEDULED,
    require_trading_day: bool = False,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Central pre-flight check before any expensive workflow step executes."""
    if workflow in EXCLUDED_WORKLOADS:
        return False, "excluded_safety_critical_workload"

    if not is_inngest_owner(workflow):
        return False, "not_inngest_owner"

    if require_trading_day and not is_trading_day(now):
        return False, "non_trading_day"

    # Resource monitoring must remain able to refresh quota state during degraded
    # or unknown quota conditions; it is a lightweight metadata refresh, not a heavy scan.
    if workflow == "resource_monitoring":
        return True, "allowed_quota_refresh"

    for resource in ("neon_transfer", "inngest"):
        decision = enforce_workload(resource, workload)
        if not decision.allowed:
            return False, f"quota_deferred:{resource}:{decision.reason}"

    return True, "allowed"
