"""Central quota policy engine with burn-rate projection and hysteresis.

Provider states:
- healthy: normal operation (<60% utilization and healthy projection)
- conservation: reduce non-essential polling (60-80% or projected >100%)
- restricted: defer scheduled/background work (80-95% or projected >125%)
- critical: reserve headroom for P0 safety-critical ops (>=95%)
- unavailable: provider unreachable (fail closed for P0 writes)
- unknown: usage unknown (conservative behavior, never treated as 0)
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from core.resources.budget_manager import BudgetForecast


class ProviderState(str, Enum):
    HEALTHY = "healthy"
    CONSERVATION = "conservation"
    RESTRICTED = "restricted"
    CRITICAL = "critical"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class WorkloadClass(str, Enum):
    P0_SAFETY_CRITICAL = "P0"
    P1_INTERACTIVE = "P1"
    P2_SCHEDULED = "P2"
    P3_DEFERRABLE = "P3"


@dataclass(frozen=True)
class PolicyDecision:
    resource: str
    state: ProviderState
    workload: WorkloadClass
    allowed: bool
    reason: str
    utilization_ratio: float | None = None
    projected_month_end_ratio: float | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["state"] = self.state.value
        data["workload"] = self.workload.value
        return data


@dataclass(frozen=True)
class PolicyThresholds:
    conservation: float = 0.60
    restricted: float = 0.80
    critical: float = 0.95
    hysteresis: float = 0.03
    projected_conservation_ratio: float = 1.00
    projected_restricted_ratio: float = 1.25


_SEVERITY_ORDER = {
    ProviderState.NOT_APPLICABLE: -1,
    ProviderState.HEALTHY: 0,
    ProviderState.UNKNOWN: 1,
    ProviderState.CONSERVATION: 2,
    ProviderState.RESTRICTED: 3,
    ProviderState.CRITICAL: 4,
    ProviderState.UNAVAILABLE: 5,
}


class ResourcePolicyEngine:
    """Deterministic, thread-safe resource policy engine with hysteresis."""

    def __init__(self, thresholds: PolicyThresholds | None = None) -> None:
        self.thresholds = thresholds or PolicyThresholds()
        self._lock = threading.Lock()
        self._states: dict[str, ProviderState] = {}
        self._overrides: dict[str, tuple[ProviderState, str, str]] = {}
        self._audit_log: list[dict[str, Any]] = []

    def evaluate(
        self,
        resource: str,
        forecast: BudgetForecast | None,
        *,
        available: bool = True,
    ) -> ProviderState:
        """Compute provider state with hysteresis and burn-rate early warnings."""
        with self._lock:
            if not available:
                state = ProviderState.UNAVAILABLE
                self._states[resource] = state
                return state

            if resource in self._overrides:
                override_state, _, _ = self._overrides[resource]
                self._states[resource] = override_state
                return override_state

            if forecast is None:
                state = ProviderState.UNKNOWN
                self._states[resource] = state
                return state

            ratio = forecast.utilization_ratio
            proj = forecast.projected_month_end_ratio
            t = self.thresholds

            # Determine raw target state from both current utilization and projection.
            if ratio >= t.critical:
                raw = ProviderState.CRITICAL
            elif ratio >= t.restricted or proj >= t.projected_restricted_ratio:
                raw = ProviderState.RESTRICTED
            elif ratio >= t.conservation or proj >= t.projected_conservation_ratio:
                raw = ProviderState.CONSERVATION
            else:
                raw = ProviderState.HEALTHY

            prev = self._states.get(resource, ProviderState.HEALTHY)
            # Apply hysteresis only when stepping DOWN from a stricter state.
            if _SEVERITY_ORDER[raw] < _SEVERITY_ORDER[prev] and prev not in {
                ProviderState.UNKNOWN, ProviderState.UNAVAILABLE,
            }:
                if prev == ProviderState.CRITICAL and ratio > (t.critical - t.hysteresis):
                    raw = prev
                elif prev == ProviderState.RESTRICTED and (
                    ratio > (t.restricted - t.hysteresis)
                    or proj > (t.projected_restricted_ratio - t.hysteresis)
                ):
                    raw = prev
                elif prev == ProviderState.CONSERVATION and (
                    ratio > (t.conservation - t.hysteresis)
                    or proj > (t.projected_conservation_ratio - t.hysteresis)
                ):
                    raw = prev

            self._states[resource] = raw
            return raw

    def decide(
        self,
        resource: str,
        workload: WorkloadClass,
        forecast: BudgetForecast | None,
        *,
        available: bool = True,
    ) -> PolicyDecision:
        state = self.evaluate(resource, forecast, available=available)
        util = forecast.utilization_ratio if forecast else None
        proj = forecast.projected_month_end_ratio if forecast else None

        # P0 safety-critical: reserve headroom when reachable; fail closed when unavailable.
        if workload == WorkloadClass.P0_SAFETY_CRITICAL:
            if state == ProviderState.UNAVAILABLE:
                return PolicyDecision(
                    resource, state, workload, False, "provider_unavailable_fail_closed", util, proj,
                )
            return PolicyDecision(
                resource, state, workload, True, "p0_reserved_headroom", util, proj,
            )

        if state == ProviderState.UNAVAILABLE:
            return PolicyDecision(resource, state, workload, False, "provider_unavailable", util, proj)
        if state == ProviderState.CRITICAL:
            allowed = workload == WorkloadClass.P1_INTERACTIVE
            reason = "critical_cache_preferred" if allowed else "critical_headroom_reserved_for_p0"
            return PolicyDecision(resource, state, workload, allowed, reason, util, proj)
        if state == ProviderState.RESTRICTED:
            allowed = workload in {WorkloadClass.P1_INTERACTIVE, WorkloadClass.P2_SCHEDULED}
            reason = "restricted_reduced_frequency" if allowed else "restricted_deferrable_paused"
            return PolicyDecision(resource, state, workload, allowed, reason, util, proj)
        if state == ProviderState.UNKNOWN:
            # Never treat unknown consumption as zero; defer P3 workloads conservatively.
            allowed = workload != WorkloadClass.P3_DEFERRABLE
            reason = "unknown_usage_conservative" if not allowed else "unknown_usage_allowed"
            return PolicyDecision(resource, state, workload, allowed, reason, util, proj)
        if state == ProviderState.CONSERVATION:
            # Target-based conservation mode defers optional P3 work when the
            # internal operating target is critically consumed (>=90%).
            if workload == WorkloadClass.P3_DEFERRABLE and forecast is not None and (
                getattr(forecast, "conservation_mode", "normal") == "critical_conservation"
            ):
                return PolicyDecision(
                    resource, state, workload, False, "target_critical_conservation_deferred", util, proj,
                )
            return PolicyDecision(resource, state, workload, True, "conservation_throttle", util, proj)
        if workload == WorkloadClass.P3_DEFERRABLE and forecast is not None and (
            getattr(forecast, "conservation_mode", "normal") == "critical_conservation"
        ):
            return PolicyDecision(
                resource, state, workload, False, "target_critical_conservation_deferred", util, proj,
            )
        return PolicyDecision(resource, state, workload, True, "healthy", util, proj)

    def set_override(self, resource: str, state: ProviderState, *, operator: str, reason: str) -> None:
        """Record an audited operator override (cannot bypass P0 safety controls)."""
        with self._lock:
            self._overrides[resource] = (state, operator, reason)
            self._audit_log.append({
                "at": datetime.now(timezone.utc).isoformat(),
                "action": "set_override",
                "resource": resource,
                "state": state.value,
                "operator": operator,
                "reason": reason,
            })
            # Bound audit history in memory.
            if len(self._audit_log) > 200:
                self._audit_log = self._audit_log[-200:]

    def clear_override(self, resource: str, *, operator: str) -> None:
        with self._lock:
            if self._overrides.pop(resource, None) is not None:
                self._audit_log.append({
                    "at": datetime.now(timezone.utc).isoformat(),
                    "action": "clear_override",
                    "resource": resource,
                    "operator": operator,
                })
                if len(self._audit_log) > 200:
                    self._audit_log = self._audit_log[-200:]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "states": {k: v.value for k, v in self._states.items()},
                "overrides": {
                    k: {"state": v[0].value, "operator": v[1], "reason": v[2]}
                    for k, v in self._overrides.items()
                },
                "recent_audit": list(self._audit_log[-20:]),
            }


_DEFAULT_POLICY_ENGINE: ResourcePolicyEngine | None = None
_DEFAULT_POLICY_LOCK = threading.Lock()


def get_policy_engine() -> ResourcePolicyEngine:
    global _DEFAULT_POLICY_ENGINE
    with _DEFAULT_POLICY_LOCK:
        if _DEFAULT_POLICY_ENGINE is None:
            _DEFAULT_POLICY_ENGINE = ResourcePolicyEngine()
        return _DEFAULT_POLICY_ENGINE


def enforce_workload(
    resource: str,
    workload: WorkloadClass,
    *,
    available: bool = True,
) -> PolicyDecision:
    """Evaluate and return a live runtime policy decision from current metrics.

    - Inactive cloud providers return ``NOT_APPLICABLE`` (never block workloads).
    - Local hardware pressure protects self-hosted/hybrid deployments while
      keeping ``P0_SAFETY_CRITICAL`` operations running when reachable.
    """
    from core.resources.budget_manager import get_budget_manager
    from core.resources.local_monitor import get_local_resource_monitor
    from core.resources.provider_metrics import collect_provider_metrics
    from core.resources.providers import load_provider_config

    engine = get_policy_engine()
    if not available:
        return engine.decide(resource, workload, None, available=False)

    cfg = load_provider_config()

    # Enforce local hardware pressure on self-hosted / hybrid deployments.
    if (cfg.is_self_hosted or cfg.uses_local_db or cfg.uses_local_redis) and workload != WorkloadClass.P0_SAFETY_CRITICAL:
        local_snap = get_local_resource_monitor().snapshot()
        local_status = local_snap.get("overall_status", "unavailable")
        if local_status == "critical" and workload in {WorkloadClass.P2_SCHEDULED, WorkloadClass.P3_DEFERRABLE}:
            return PolicyDecision(
                resource, ProviderState.CRITICAL, workload, False,
                "local_resource_critical_deferred", None, None,
            )
        if local_status == "warning" and not cfg.is_resource_applicable(resource):
            return PolicyDecision(
                resource, ProviderState.CONSERVATION, workload, True,
                "local_resource_warning_throttle", None, None,
            )

    if not cfg.is_resource_applicable(resource):
        return PolicyDecision(
            resource, ProviderState.NOT_APPLICABLE, workload, True,
            "provider_not_applicable", None, None,
        )

    manager = get_budget_manager()
    budget = manager.get_budget(resource)
    if budget is None:
        return PolicyDecision(
            resource, ProviderState.NOT_APPLICABLE, workload, True,
            "budget_not_configured", None, None,
        )

    metrics = collect_provider_metrics()
    provider_metric = metrics.get("providers", {}).get(resource, {})
    reported = provider_metric.get("provider_reported")
    estimated = provider_metric.get("app_estimated", 0.0)
    source = provider_metric.get("source", "unknown")
    consumed = reported if reported is not None else estimated
    has_signal = (source != "unknown") and ((reported is not None) or (float(estimated or 0.0) > 0.0))
    forecast = manager.forecast_or_none(resource, consumed, measurement_source=source) if has_signal else None
    return engine.decide(resource, workload, forecast, available=True)
