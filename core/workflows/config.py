"""Validated, feature-flagged configuration for Inngest workflows.

Inngest is DISABLED by default (`INNGEST_ENABLED=false`) until credentials,
actual plan allowances, and scheduler ownership are explicitly approved.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int, *, min_value: int = 1, max_value: int = 1_000_000) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return max(min_value, min(max_value, value))
    except (TypeError, ValueError):
        return default


WORKFLOW_NAMES = (
    "daily_scan",
    "market_report",
    "backtesting",
    "strategy_validation",
    "ai_recommendations",
    "resource_monitoring",
    "maintenance",
)

# Workloads that MUST NEVER run inside Inngest.
EXCLUDED_WORKLOADS = frozenset({
    "websocket_feed",
    "tick_processing",
    "realtime_stop_loss",
    "paper_order_execution",
    "db_transactions",
    "execution_suspension",
    "worker_fencing",
})


@dataclass(frozen=True)
class InngestConfig:
    enabled: bool = False
    environment: str = "development"
    app_id: str = "stockpulse-pro"
    timezone: str = "Asia/Kolkata"
    monthly_budget: int = 25_000
    global_concurrency: int = 2
    default_retries: int = 2
    default_timeout_seconds: int = 120
    has_event_key: bool = False
    has_signing_key: bool = False
    # Map workflow name -> "legacy" | "inngest" (strict mutual exclusion).
    scheduler_owner: dict[str, str] = field(default_factory=dict)
    workflow_enabled: dict[str, bool] = field(default_factory=dict)

    def owner_for(self, workflow: str) -> str:
        """Return 'inngest' only when globally enabled, workflow enabled, and explicitly owned."""
        if not self.enabled or not self.workflow_enabled.get(workflow, False):
            return "legacy"
        return self.scheduler_owner.get(workflow, "legacy")


def load_inngest_config() -> InngestConfig:
    enabled = _bool_env("INNGEST_ENABLED", False)
    env = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
    owners: dict[str, str] = {}
    wf_enabled: dict[str, bool] = {}

    for wf in WORKFLOW_NAMES:
        upper = wf.upper()
        wf_enabled[wf] = _bool_env(f"INNGEST_WORKFLOW_{upper}_ENABLED", False)
        raw_owner = os.getenv(f"SCHEDULER_OWNER_{upper}", "legacy").strip().lower()
        owners[wf] = "inngest" if raw_owner == "inngest" else "legacy"

    return InngestConfig(
        enabled=enabled,
        environment=env,
        app_id=os.getenv("INNGEST_APP_ID", "stockpulse-pro").strip() or "stockpulse-pro",
        timezone="Asia/Kolkata",
        monthly_budget=_int_env("INNGEST_TARGET_EXECUTIONS_LIMIT", 25_000),
        global_concurrency=_int_env("INNGEST_GLOBAL_CONCURRENCY", 2, min_value=1, max_value=20),
        default_retries=_int_env("INNGEST_DEFAULT_RETRIES", 2, min_value=0, max_value=5),
        default_timeout_seconds=_int_env("INNGEST_DEFAULT_TIMEOUT_SECONDS", 120, min_value=5, max_value=900),
        has_event_key=bool(os.getenv("INNGEST_EVENT_KEY", "").strip()),
        has_signing_key=bool(os.getenv("INNGEST_SIGNING_KEY", "").strip()),
        scheduler_owner=owners,
        workflow_enabled=wf_enabled,
    )
