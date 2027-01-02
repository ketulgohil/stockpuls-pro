"""Provider-level metrics collector integrating ``core.db_usage`` and ``core.cache``.

Clearly separates provider-reported values (authoritative billing/meter readings)
from application-estimated values (local query byte estimates and command counters).
Preserves last-known good provider readings across polling failures and never
exposes credentials or connection strings.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import os
from typing import Any

from core.resources.usage_tracker import get_resource_tracker


@dataclass(frozen=True)
class ProviderMetricSnapshot:
    provider: str
    unit: str
    provider_reported: float | None
    app_estimated: float
    source: str  # "provider_reported" | "app_estimated" | "env_configured" | "not_applicable" | "unknown"
    stale: bool
    observed_at: str | None
    error: str | None = None
    applicable: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _postgres_pool_stats() -> dict[str, Any]:
    """Read SQLAlchemy pool utilization safely without opening a connection."""
    stats: dict[str, Any] = {}
    try:
        from db.database import async_engine, sync_engine

        for name, engine in (("async_pool", async_engine.sync_engine), ("sync_pool", sync_engine)):
            pool = engine.pool
            entry: dict[str, Any] = {"pool_class": type(pool).__name__}
            for attr, key in (
                ("size", "pool_size"),
                ("checkedin", "idle_connections"),
                ("checkedout", "active_connections"),
                ("overflow", "overflow_connections"),
            ):
                fn = getattr(pool, attr, None)
                if callable(fn):
                    try:
                        entry[key] = int(fn())
                    except Exception:
                        pass
            stats[name] = entry
    except Exception:
        stats["error"] = "pool_inspection_unavailable"
    return stats


def _not_applicable(provider: str, unit: str) -> ProviderMetricSnapshot:
    return ProviderMetricSnapshot(
        provider=provider,
        unit=unit,
        provider_reported=None,
        app_estimated=0.0,
        source="not_applicable",
        stale=False,
        observed_at=None,
        applicable=False,
    )


def collect_provider_metrics() -> dict[str, Any]:
    """Assemble a safe, unified snapshot across cloud providers and local infrastructure."""
    from core.resources.local_monitor import get_local_resource_monitor
    from core.resources.providers import load_provider_config

    cfg = load_provider_config()
    tracker_snap = get_resource_tracker().snapshot()

    # Reuse existing core.db_usage telemetry without duplicating it.
    db_usage_snap: dict[str, Any] = {"day": {}, "month": {}}
    neon_provider: dict[str, Any] | None = None
    try:
        from core.db_usage import provider_snapshot, usage_snapshot

        db_usage_snap = usage_snapshot()
        neon_provider = provider_snapshot() if cfg.uses_neon else None
    except Exception:
        pass

    if cfg.uses_neon:
        local_month_bytes = int(db_usage_snap.get("month", {}).get("result_bytes", 0) or 0)
        provider_bytes = neon_provider.get("provider_bytes") if isinstance(neon_provider, dict) else None
        neon_metric = ProviderMetricSnapshot(
            provider="neon_transfer",
            unit="bytes",
            provider_reported=float(provider_bytes) if provider_bytes is not None else None,
            app_estimated=float(local_month_bytes),
            source="provider_reported" if provider_bytes is not None else "app_estimated",
            stale=bool(neon_provider.get("stale", False)) if isinstance(neon_provider, dict) else True,
            observed_at=neon_provider.get("observed_at") if isinstance(neon_provider, dict) else None,
            error=neon_provider.get("error") if isinstance(neon_provider, dict) else None,
        )
    else:
        neon_metric = _not_applicable("neon_transfer", "bytes")

    cache_stats: dict[str, int] = {}
    try:
        from core.cache import metrics_snapshot

        cache_metrics, _ = metrics_snapshot()
        cache_stats = dict(cache_metrics)
    except Exception:
        pass

    redis_snap = tracker_snap["redis"]
    if cfg.uses_upstash:
        redis_metric = ProviderMetricSnapshot(
            provider="upstash_redis",
            unit="commands",
            provider_reported=None,
            app_estimated=float(redis_snap["commands_total"]),
            source="app_estimated",
            stale=False,
            observed_at=datetime.now(timezone.utc).isoformat(),
        )
    else:
        redis_metric = _not_applicable("upstash_redis", "commands")

    inngest_snap = tracker_snap["inngest"]
    inngest_applicable = cfg.is_resource_applicable("inngest")
    if inngest_applicable or cfg.is_railway:
        inngest_metric = ProviderMetricSnapshot(
            provider="inngest",
            unit="executions",
            provider_reported=None,
            app_estimated=float(inngest_snap["function_executions"] + inngest_snap["step_executions"]),
            source="app_estimated",
            stale=False,
            observed_at=datetime.now(timezone.utc).isoformat(),
            applicable=inngest_applicable,
        )
    else:
        inngest_metric = _not_applicable("inngest", "executions")

    def _opt_float_env(name: str) -> float | None:
        raw = os.getenv(name)
        if not raw:
            return None
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            return None

    if cfg.uses_neon:
        neon_compute_reported = _opt_float_env("NEON_REPORTED_COMPUTE_CU_HOURS")
        neon_storage_reported = _opt_float_env("NEON_REPORTED_STORAGE_BYTES")
        neon_compute_metric = ProviderMetricSnapshot(
            provider="neon_compute",
            unit="cu_hours",
            provider_reported=neon_compute_reported,
            app_estimated=0.0,
            source="env_configured" if neon_compute_reported is not None else "unknown",
            stale=True,
            observed_at=None,
        )
        neon_storage_metric = ProviderMetricSnapshot(
            provider="neon_storage",
            unit="bytes",
            provider_reported=neon_storage_reported,
            app_estimated=0.0,
            source="env_configured" if neon_storage_reported is not None else "unknown",
            stale=True,
            observed_at=None,
        )
    else:
        neon_compute_metric = _not_applicable("neon_compute", "cu_hours")
        neon_storage_metric = _not_applicable("neon_storage", "bytes")

    if cfg.is_railway:
        railway_credits = _opt_float_env("RAILWAY_AVAILABLE_CREDITS_USD")
        railway_spend = _opt_float_env("RAILWAY_REPORTED_SPEND_USD")
        railway_metric = ProviderMetricSnapshot(
            provider="railway",
            unit="usd",
            provider_reported=railway_spend,
            app_estimated=0.0,
            source="env_configured" if railway_spend is not None else "unknown",
            stale=True,
            observed_at=None,
        )
        railway_info = {
            "applicable": True,
            "plan": os.getenv("RAILWAY_PLAN", "trial").strip() or "trial",
            "available_credits_usd": railway_credits,
            "reported_spend_usd": railway_spend,
        }
    else:
        railway_metric = _not_applicable("railway", "usd")
        railway_info = {
            "applicable": False,
            "plan": "not_applicable",
            "available_credits_usd": None,
            "reported_spend_usd": None,
        }

    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "deployment": cfg.to_dict(),
        "providers": {
            "neon_transfer": neon_metric.to_dict(),
            "neon_compute": neon_compute_metric.to_dict(),
            "neon_storage": neon_storage_metric.to_dict(),
            "upstash_redis": redis_metric.to_dict(),
            "inngest": inngest_metric.to_dict(),
            "railway": railway_metric.to_dict(),
        },
        "railway": railway_info,
        "local_resources": get_local_resource_monitor().snapshot(),
        "postgres": {
            **tracker_snap["postgres"],
            "db_usage_day": dict(db_usage_snap.get("day", {})),
            "db_usage_month": dict(db_usage_snap.get("month", {})),
            "pools": _postgres_pool_stats(),
        },
        "redis": {
            **redis_snap,
            "cache_metrics": cache_stats,
        },
        "inngest": inngest_snap,
        "observability_overhead": tracker_snap["observability_overhead"],
    }
