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
DECIMAL_MB = 1_000_000


@dataclass(frozen=True)
class ResourceBudget:
    resource: str
    unit: str
    monthly_allowance: float
    operating_target: float
    source: str = "configured_default"
    plan: str = "free"
    headroom_ratio: float = 0.10
    reset_at_env: str | None = None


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
    target_utilization_ratio: float = 0.0
    dynamic_daily_budget: float = 0.0
    days_remaining: float = 0.0
    billing_period_reset_at: str | None = None
    conservation_mode: str = "normal"
    plan: str = "free"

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


def _str_env(name: str, default: str) -> str:
    raw = os.getenv(name)
    return raw.strip() if raw and raw.strip() else default


def _resolve_billing_reset(current: datetime, reset_at_env: str | None) -> tuple[datetime, str]:
    """Return provider billing reset datetime (UTC) from env or next UTC month start."""
    if reset_at_env:
        raw = os.getenv(reset_at_env)
        if raw:
            try:
                parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                parsed = parsed.astimezone(timezone.utc)
                if parsed > current:
                    return parsed, parsed.isoformat()
            except ValueError:
                pass
    if current.month == 12:
        nxt = datetime(current.year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        nxt = datetime(current.year, current.month + 1, 1, tzinfo=timezone.utc)
    return nxt, nxt.isoformat()


def _conservation_mode_for_target_ratio(target_ratio: float) -> str:
    """Map operating-target utilization ratio to v4 conservation mode."""
    if target_ratio >= 0.90:
        return "critical_conservation"
    if target_ratio >= 0.75:
        return "conservation"
    if target_ratio >= 0.60:
        return "warning"
    return "normal"


def _is_trading_day_safe(dt: datetime) -> bool:
    try:
        from core.trader_core import IST, is_trading_day
        return bool(is_trading_day(dt.astimezone(IST).date()))
    except Exception:
        return dt.weekday() < 5


def load_default_budgets(provider_config=None) -> dict[str, ResourceBudget]:
    """Load configurable monthly budgets for active providers only (no inflated local quotas)."""
    from core.resources.providers import load_provider_config

    cfg = provider_config if provider_config is not None else load_provider_config()
    headroom = min(0.5, max(0.0, _float_env("RESOURCE_HEADROOM_RATIO", 0.10)))
    budgets: dict[str, ResourceBudget] = {}

    if cfg.uses_neon:
        neon_transfer_allowance = _float_env("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", 5 * DECIMAL_GB)
        neon_transfer_target = _float_env("NEON_TARGET_TRANSFER_BYTES", 3.5 * DECIMAL_GB)
        neon_compute_allowance = _float_env("NEON_MONTHLY_COMPUTE_CU_HOURS", 100.0)
        neon_compute_target = _float_env("NEON_TARGET_COMPUTE_CU_HOURS", 70.0)
        neon_storage_allowance = _float_env("NEON_MONTHLY_STORAGE_BYTES", 1 * DECIMAL_GB)
        neon_storage_target = _float_env("NEON_TARGET_STORAGE_BYTES", 500 * DECIMAL_MB)
        budgets["neon_transfer"] = ResourceBudget(
            resource="neon_transfer",
            unit="bytes",
            monthly_allowance=neon_transfer_allowance,
            operating_target=min(neon_transfer_target, neon_transfer_allowance),
            plan=_str_env("NEON_PLAN", "free"),
            headroom_ratio=headroom,
            reset_at_env="NEON_BILLING_RESET_AT",
        )
        budgets["neon_compute"] = ResourceBudget(
            resource="neon_compute",
            unit="cu_hours",
            monthly_allowance=neon_compute_allowance,
            operating_target=min(neon_compute_target, neon_compute_allowance),
            plan=_str_env("NEON_PLAN", "free"),
            headroom_ratio=headroom,
            reset_at_env="NEON_BILLING_RESET_AT",
        )
        budgets["neon_storage"] = ResourceBudget(
            resource="neon_storage",
            unit="bytes",
            monthly_allowance=neon_storage_allowance,
            operating_target=min(neon_storage_target, neon_storage_allowance),
            plan=_str_env("NEON_PLAN", "free"),
            headroom_ratio=headroom,
            reset_at_env="NEON_BILLING_RESET_AT",
        )

    if cfg.uses_upstash:
        redis_allowance = _float_env("UPSTASH_MONTHLY_COMMANDS_LIMIT", 500_000.0)
        redis_target = _float_env("UPSTASH_TARGET_COMMANDS_LIMIT", 350_000.0)
        budgets["upstash_redis"] = ResourceBudget(
            resource="upstash_redis",
            unit="commands",
            monthly_allowance=redis_allowance,
            operating_target=min(redis_target, redis_allowance),
            plan=_str_env("UPSTASH_PLAN", "free"),
            headroom_ratio=headroom,
            reset_at_env="UPSTASH_BILLING_RESET_AT",
        )

    # Preserve Inngest budget whenever enabled or in cloud mode (backward compatible).
    if cfg.is_resource_applicable("inngest") or cfg.is_railway:
        inngest_allowance = _float_env("INNGEST_MONTHLY_EXECUTIONS_LIMIT", 50_000.0)
        inngest_target = _float_env("INNGEST_TARGET_EXECUTIONS_LIMIT", 10_000.0)
        budgets["inngest"] = ResourceBudget(
            resource="inngest",
            unit="executions",
            monthly_allowance=inngest_allowance,
            operating_target=min(inngest_target, inngest_allowance),
            plan=_str_env("INNGEST_PLAN", "free"),
            headroom_ratio=headroom,
            reset_at_env="INNGEST_BILLING_RESET_AT",
        )

    if cfg.is_railway:
        railway_allowance = _float_env("RAILWAY_MONTHLY_ALLOWANCE_USD", 5.0)
        railway_target = _float_env("RAILWAY_MONTHLY_SPEND_TARGET_USD", 5.0)
        budgets["railway"] = ResourceBudget(
            resource="railway",
            unit="usd",
            monthly_allowance=railway_allowance,
            operating_target=min(railway_target, railway_allowance),
            plan=_str_env("RAILWAY_PLAN", "trial"),
            headroom_ratio=headroom,
            reset_at_env="RAILWAY_BILLING_RESET_AT",
        )

    return budgets


class ResourceBudgetManager:
    """Compute consumption rates, month-end projections, and exhaustion dates."""

    def __init__(self, budgets: dict[str, ResourceBudget] | None = None) -> None:
        self._lock = threading.Lock()
        self._budgets = dict(budgets) if budgets is not None else load_default_budgets()

    def has_budget(self, resource: str) -> bool:
        with self._lock:
            return resource in self._budgets

    def get_budget(self, resource: str) -> ResourceBudget | None:
        with self._lock:
            return self._budgets.get(resource)

    def set_budget(self, budget: ResourceBudget) -> None:
        with self._lock:
            self._budgets[budget.resource] = budget

    def all_budgets(self) -> dict[str, ResourceBudget]:
        with self._lock:
            return dict(self._budgets)

    def forecast_or_none(
        self,
        resource: str,
        consumed: float,
        *,
        now: datetime | None = None,
        recent_daily_rate: float | None = None,
        measurement_source: str = "app_estimated",
        is_trading_day_today: bool | None = None,
    ) -> BudgetForecast | None:
        """Return a forecast when the resource has an active budget, else ``None``."""
        if not self.has_budget(resource):
            return None
        return self.forecast(
            resource,
            consumed,
            now=now,
            recent_daily_rate=recent_daily_rate,
            measurement_source=measurement_source,
            is_trading_day_today=is_trading_day_today,
        )

    def forecast(
        self,
        resource: str,
        consumed: float,
        *,
        now: datetime | None = None,
        recent_daily_rate: float | None = None,
        measurement_source: str = "app_estimated",
        is_trading_day_today: bool | None = None,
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
        reset_dt, reset_iso = _resolve_billing_reset(current, budget.reset_at_env)
        used = max(0.0, float(consumed or 0.0))
        allowance = budget.monthly_allowance
        remaining = max(0.0, allowance - used)
        utilization = used / allowance if allowance > 0 else 1.0
        target_ratio = used / budget.operating_target if budget.operating_target > 0 else utilization

        month_avg_rate = used / elapsed_days
        if recent_daily_rate is not None and recent_daily_rate >= 0:
            # Blend recent rate with month average so sudden spikes surface early.
            daily_rate = max(month_avg_rate, float(recent_daily_rate))
        else:
            daily_rate = month_avg_rate

        remaining_days = max(0.0, (reset_dt - current).total_seconds() / 86400.0)
        if remaining_days <= 0.0:
            remaining_days = max(0.0, days_in_month - elapsed_days)

        # Dynamic daily budget respects target, reserved headroom, remaining days, and trading vs non-trading day.
        safe_target = max(0.0, budget.operating_target * (1.0 - max(0.0, min(0.5, budget.headroom_ratio))))
        remaining_target = max(0.0, safe_target - used)
        base_daily_budget = remaining_target / max(1.0, remaining_days)
        trading_today = _is_trading_day_safe(current) if is_trading_day_today is None else bool(is_trading_day_today)
        day_weight = 1.15 if trading_today else 0.70
        dynamic_daily_budget = max(0.0, base_daily_budget * day_weight)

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
            target_utilization_ratio=round(target_ratio, 6),
            dynamic_daily_budget=round(dynamic_daily_budget, 2),
            days_remaining=round(remaining_days, 2),
            billing_period_reset_at=reset_iso,
            conservation_mode=_conservation_mode_for_target_ratio(target_ratio),
            plan=budget.plan,
        )


_DEFAULT_BUDGET_MANAGER: ResourceBudgetManager | None = None
_DEFAULT_BUDGET_LOCK = threading.Lock()


def get_budget_manager() -> ResourceBudgetManager:
    global _DEFAULT_BUDGET_MANAGER
    with _DEFAULT_BUDGET_LOCK:
        if _DEFAULT_BUDGET_MANAGER is None:
            _DEFAULT_BUDGET_MANAGER = ResourceBudgetManager()
        return _DEFAULT_BUDGET_MANAGER
