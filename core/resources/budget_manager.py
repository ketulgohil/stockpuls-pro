"""Configurable resource budgets and burn-rate exhaustion forecasting.

Uses decimal GB (1,000,000,000 bytes) consistently for Neon network transfer.
Provider allowances are read from environment variables with safe defaults and
are never hard-coded as guaranteed provider limits.
"""

from __future__ import annotations

import calendar
import os
import threading
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from typing import Any

DECIMAL_GB = 1_000_000_000


@dataclass(frozen=True)
class ResourceBudget:
    resource: str
    unit: str
    monthly_allowance: float
    operating_target: float
    source: str = "configured_default"


@dataclass(frozen=True)
class BudgetForecast:
    resource: str
    unit: str
    consumed: float
    monthly_allowance: float
    operating_target: float
    remaining: float
    utilization_ratio: float
    daily_burn_rate: float
    projected_month_end: float
    projected_month_end_ratio: float
    projected_exhaustion_date: str | None
    days_until_exhaustion: float | None
    measurement_source: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = float(raw)
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


def load_default_budgets() -> dict[str, ResourceBudget]:
    """Load configurable monthly budgets using decimal GB for transfer."""
    neon_transfer_allowance = _float_env("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", 5 * DECIMAL_GB)
    neon_transfer_target = _float_env("NEON_TARGET_TRANSFER_BYTES", 3 * DECIMAL_GB)
    neon_compute_allowance = _float_env("NEON_MONTHLY_COMPUTE_CU_HOURS", 100.0)
    neon_compute_target = _float_env("NEON_TARGET_COMPUTE_CU_HOURS", 75.0)
    redis_allowance = _float_env("UPSTASH_MONTHLY_COMMANDS_LIMIT", 500_000.0)
    redis_target = _float_env("UPSTASH_TARGET_COMMANDS_LIMIT", 250_000.0)
    inngest_allowance = _float_env("INNGEST_MONTHLY_EXECUTIONS_LIMIT", 50_000.0)
    inngest_target = _float_env("INNGEST_TARGET_EXECUTIONS_LIMIT", 25_000.0)

    return {
        "neon_transfer": ResourceBudget(
            resource="neon_transfer",
            unit="bytes",
            monthly_allowance=neon_transfer_allowance,
            operating_target=min(neon_transfer_target, neon_transfer_allowance),
        ),
        "neon_compute": ResourceBudget(
            resource="neon_compute",
            unit="cu_hours",
            monthly_allowance=neon_compute_allowance,
            operating_target=min(neon_compute_target, neon_compute_allowance),
        ),
        "upstash_redis": ResourceBudget(
            resource="upstash_redis",
            unit="commands",
            monthly_allowance=redis_allowance,
            operating_target=min(redis_target, redis_allowance),
        ),
        "inngest": ResourceBudget(
            resource="inngest",
            unit="executions",
            monthly_allowance=inngest_allowance,
            operating_target=min(inngest_target, inngest_allowance),
        ),
    }


class ResourceBudgetManager:
    """Compute consumption rates, month-end projections, and exhaustion dates."""

    def __init__(self, budgets: dict[str, ResourceBudget] | None = None) -> None:
        self._lock = threading.Lock()
        self._budgets = dict(budgets) if budgets is not None else load_default_budgets()

    def get_budget(self, resource: str) -> ResourceBudget | None:
        with self._lock:
            return self._budgets.get(resource)

    def set_budget(self, budget: ResourceBudget) -> None:
        with self._lock:
            self._budgets[budget.resource] = budget

    def all_budgets(self) -> dict[str, ResourceBudget]:
        with self._lock:
            return dict(self._budgets)

    def forecast(
        self,
        resource: str,
        consumed: float,
        *,
        now: datetime | None = None,
        recent_daily_rate: float | None = None,
        measurement_source: str = "app_estimated",
    ) -> BudgetForecast:
        budget = self.get_budget(resource)
        if budget is None:
            raise KeyError(f"Unknown resource budget: {resource}")

        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        days_in_month = calendar.monthrange(current.year, current.month)[1]
        elapsed_days = max(
            1 / 24.0,  # Avoid division spikes in the first minute of the month.
            (current.day - 1) + (current.hour / 24.0) + (current.minute / 1440.0),
        )
        used = max(0.0, float(consumed or 0.0))
        allowance = budget.monthly_allowance
        remaining = max(0.0, allowance - used)
        utilization = used / allowance if allowance > 0 else 1.0

        month_avg_rate = used / elapsed_days
        if recent_daily_rate is not None and recent_daily_rate >= 0:
            # Blend recent rate with month average so sudden spikes surface early.
            daily_rate = max(month_avg_rate, float(recent_daily_rate))
        else:
            daily_rate = month_avg_rate

        remaining_days = max(0.0, days_in_month - elapsed_days)
        projected_month_end = used + (daily_rate * remaining_days)
        projected_ratio = projected_month_end / allowance if allowance > 0 else 1.0

        if used >= allowance:
            days_until_exhaustion = 0.0
            exhaustion_date = current.date().isoformat()
        elif daily_rate > 0:
            days_until_exhaustion = remaining / daily_rate
            if days_until_exhaustion > 3650:
                exhaustion_date = None
            else:
                exhaustion_dt = current + timedelta(days=days_until_exhaustion)
                exhaustion_date = exhaustion_dt.date().isoformat()
        else:
            days_until_exhaustion = None
            exhaustion_date = None

        return BudgetForecast(
            resource=resource,
            unit=budget.unit,
            consumed=round(used, 2),
            monthly_allowance=allowance,
            operating_target=budget.operating_target,
            remaining=round(remaining, 2),
            utilization_ratio=round(utilization, 6),
            daily_burn_rate=round(daily_rate, 2),
            projected_month_end=round(projected_month_end, 2),
            projected_month_end_ratio=round(projected_ratio, 6),
            projected_exhaustion_date=exhaustion_date,
            days_until_exhaustion=(
                round(days_until_exhaustion, 2) if days_until_exhaustion is not None else None
            ),
            measurement_source=measurement_source,
        )


_DEFAULT_BUDGET_MANAGER: ResourceBudgetManager | None = None
_DEFAULT_BUDGET_LOCK = threading.Lock()


def get_budget_manager() -> ResourceBudgetManager:
    global _DEFAULT_BUDGET_MANAGER
    with _DEFAULT_BUDGET_LOCK:
        if _DEFAULT_BUDGET_MANAGER is None:
            _DEFAULT_BUDGET_MANAGER = ResourceBudgetManager()
        return _DEFAULT_BUDGET_MANAGER
