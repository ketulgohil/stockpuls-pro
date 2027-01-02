"""Centralized, bounded, low-overhead resource observability for StockPulse Pro.

Integrates with existing ``core.db_usage`` and ``core.cache`` modules rather than
duplicating them. All counters are aggregated in memory with bounded labels and
never perform per-query or per-request database/Redis writes.
"""

from core.resources.usage_tracker import (
    ResourceUsageTracker,
    get_resource_tracker,
)
from core.resources.provider_metrics import (
    ProviderMetricSnapshot,
    collect_provider_metrics,
)
from core.resources.budget_manager import (
    BudgetForecast,
    ResourceBudget,
    ResourceBudgetManager,
    get_budget_manager,
    load_default_budgets,
)
from core.resources.policy import (
    PolicyDecision,
    ProviderState,
    WorkloadClass,
    ResourcePolicyEngine,
    get_policy_engine,
)
from core.resources.health import (
    EventLoopLagMonitor,
    record_startup_duration_ms,
    runtime_health_snapshot,
)
from core.resources.providers import (
    ProviderConfig,
    ProviderConfigError,
    load_provider_config,
)
from core.resources.local_monitor import (
    LocalResourceMonitor,
    LocalThresholds,
    get_local_resource_monitor,
    local_resource_monitor_loop,
)

__all__ = [
    "ResourceUsageTracker",
    "get_resource_tracker",
    "ProviderMetricSnapshot",
    "collect_provider_metrics",
    "BudgetForecast",
    "ResourceBudget",
    "ResourceBudgetManager",
    "get_budget_manager",
    "load_default_budgets",
    "PolicyDecision",
    "ProviderState",
    "WorkloadClass",
    "ResourcePolicyEngine",
    "get_policy_engine",
    "EventLoopLagMonitor",
    "record_startup_duration_ms",
    "runtime_health_snapshot",
    "ProviderConfig",
    "ProviderConfigError",
    "load_provider_config",
    "LocalResourceMonitor",
    "LocalThresholds",
    "get_local_resource_monitor",
    "local_resource_monitor_loop",
]
