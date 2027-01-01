"""Semantic Inngest event names and deterministic idempotency keys."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

EVT_DAILY_SCAN = "stockpulse/scanner.daily.requested"
EVT_MARKET_REPORT = "stockpulse/report.daily.requested"
EVT_BACKTEST = "stockpulse/backtest.requested"
EVT_STRATEGY_VALIDATION = "stockpulse/strategy.validation.requested"
EVT_AI_RECOMMENDATIONS = "stockpulse/portfolio.recommendation.requested"
EVT_RESOURCE_MONITORING = "stockpulse/resources.quota.refresh.requested"
EVT_MAINTENANCE = "stockpulse/maintenance.cleanup.requested"


def deterministic_operation_id(workflow: str, scope: str, *, bucket: str | None = None) -> str:
    """Build a stable, retry-safe operation identifier without PII or credentials."""
    date_bucket = bucket or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw = f"{workflow}:{scope}:{date_bucket}"
    return f"{workflow}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}"
