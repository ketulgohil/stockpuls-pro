"""Feature-flagged registry of resource-aware, idempotent Inngest workflows.

Each workflow:
- Uses real existing domain entry points (zero placeholder success stubs).
- Uses the supported Inngest durable `step.run(...)` API, `Concurrency`,
  `Timeouts`, and `idempotency` settings.
- Checks `check_workflow_allowed()` before executing expensive work.
- Defers cleanly on non-trading days or quota restrictions without retry storms.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta
import logging
import re
import threading
import time
from typing import Any

import inngest

from core.resources.policy import WorkloadClass
from core.trader_core import IST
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

_SYMBOL_RE = re.compile(r"^[A-Z0-9^._-]{1,24}$")
_ALLOWED_PERIODS = frozenset({"1mo", "3mo", "6mo", "1y", "2y", "5y"})
_ALLOWED_BACKTEST_STRATEGIES = frozenset({"rsi", "macd", "sma_crossover"})

# UTC cron expressions aligned to Asia/Kolkata (UTC+05:30).
_WORKFLOW_TRIGGERS: dict[str, list[Any]] = {
    "daily_scan": [
        inngest.TriggerEvent(event=EVT_DAILY_SCAN),
        inngest.TriggerCron(cron="30 3 * * 1-5"),  # 09:00 IST weekdays
    ],
    "market_report": [
        inngest.TriggerEvent(event=EVT_MARKET_REPORT),
        inngest.TriggerCron(cron="15 3 * * 1-5"),  # 08:45 IST pre-market
        inngest.TriggerCron(cron="35 9 * * 1-5"),  # 15:05 IST MIS warning
        inngest.TriggerCron(cron="15 10 * * 1-5"),  # 15:45 IST post-market
    ],
    "backtesting": [inngest.TriggerEvent(event=EVT_BACKTEST)],
    "strategy_validation": [inngest.TriggerEvent(event=EVT_STRATEGY_VALIDATION)],
    "ai_recommendations": [
        inngest.TriggerEvent(event=EVT_AI_RECOMMENDATIONS),
        inngest.TriggerCron(cron="30 10 * * 1-5"),  # 16:00 IST post-close
    ],
    "resource_monitoring": [
        inngest.TriggerEvent(event=EVT_RESOURCE_MONITORING),
        inngest.TriggerCron(cron="*/15 * * * *"),
    ],
    "maintenance": [
        inngest.TriggerEvent(event=EVT_MAINTENANCE),
        inngest.TriggerCron(cron="0 * * * *"),
    ],
}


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


def _clear_completed_ops_for_tests() -> None:
    with _COMPLETED_OPS_LOCK:
        _COMPLETED_OPS.clear()


def _validate_backtest_payload(payload: dict[str, Any]) -> tuple[str, str, str, float]:
    symbol = str(payload.get("symbol") or "").strip().upper()
    if not symbol or not _SYMBOL_RE.fullmatch(symbol):
        raise ValueError("Invalid or missing backtest symbol")
    strategy = str(payload.get("strategy") or "sma_crossover").strip().lower()
    if strategy not in _ALLOWED_BACKTEST_STRATEGIES:
        raise ValueError(f"Unsupported backtest strategy: {strategy}")
    period = str(payload.get("period") or "1y").strip().lower()
    if period not in _ALLOWED_PERIODS:
        raise ValueError(f"Unsupported backtest period: {period}")
    try:
        capital = float(payload.get("initial_capital", 100_000.0))
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid initial_capital") from exc
    if not (1_000.0 <= capital <= 100_000_000.0):
        raise ValueError("initial_capital out of allowed bounds")
    return symbol, strategy, period, capital


async def run_guarded_workflow(
    workflow: str,
    scope: str,
    fn,
    *,
    workload: WorkloadClass = WorkloadClass.P2_SCHEDULED,
    require_trading_day: bool = False,
    bucket: str | None = None,
    operation_id: str | None = None,
) -> dict[str, Any]:
    """Execute one idempotent, policy-gated workflow step with telemetry."""
    op_id = operation_id or deterministic_operation_id(workflow, scope, bucket=bucket)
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


def _scheduled_bucket(workflow: str, now_ist: datetime | None = None) -> str:
    """Return a time bucket so distinct cron invocations never suppress future runs."""
    cur = (now_ist or datetime.now(IST)).astimezone(IST)
    if workflow == "resource_monitoring":
        quarter = (cur.minute // 15) * 15
        return cur.strftime(f"%Y-%m-%dT%H:{quarter:02d}")
    if workflow == "maintenance":
        return cur.strftime("%Y-%m-%dT%H")
    return cur.strftime("%Y-%m-%d")


def _event_reference_datetime(event: Any) -> datetime:
    """Derive a stable IST timestamp from the event's original scheduled ts (not wall clock)."""
    from datetime import timezone as _tz

    raw_ts = getattr(event, "ts", None) if event is not None else None
    if isinstance(raw_ts, (int, float)) and raw_ts > 0:
        # Inngest event.ts is Unix epoch milliseconds.
        seconds = float(raw_ts) / 1000.0 if raw_ts > 1e11 else float(raw_ts)
        return datetime.fromtimestamp(seconds, tz=_tz.utc).astimezone(IST)
    return datetime.now(IST)


def _make_workflow_handler(
    wf_name: str,
    workload: WorkloadClass,
    trading_day_only: bool,
):
    """Build an inngest 0.5.x compatible single-argument async handler `(ctx)`."""

    async def _handler(ctx: inngest.Context) -> dict[str, Any]:
        import asyncio

        event = getattr(ctx, "event", None)
        raw_data = getattr(event, "data", None) if event is not None else None
        data = dict(raw_data) if isinstance(raw_data, dict) else {}
        explicit_op_id = str(data.get("operation_id") or "").strip() or None
        event_id = str(getattr(event, "id", "") or "").strip() or None
        event_name = str(getattr(event, "name", "") or "")
        is_cron = event_name == "inngest/scheduled.timer" or not event_name
        ref_dt = _event_reference_datetime(event)
        attempt = int(getattr(ctx, "attempt", 0) or 0)
        retried = attempt > 0

        if explicit_op_id:
            op_id = explicit_op_id
        elif is_cron:
            op_id = deterministic_operation_id(
                wf_name,
                str(data.get("scope") or event_id or "cron"),
                bucket=_scheduled_bucket(wf_name, now_ist=ref_dt),
            )
        else:
            scope = str(data.get("scope") or event_id or "event")
            op_id = deterministic_operation_id(
                wf_name, scope, bucket=_scheduled_bucket(wf_name, now_ist=ref_dt)
            )

        existing = _get_completed_op(op_id)
        if existing is not None:
            return {**existing, "deduplicated": True}

        allowed, reason = check_workflow_allowed(
            wf_name, workload=workload, require_trading_day=trading_day_only
        )
        telemetry = get_workflow_telemetry()
        if not allowed:
            telemetry.record_deferred(wf_name)
            return {
                "status": "deferred",
                "workflow": wf_name,
                "operation_id": op_id,
                "reason": reason,
            }

        async def _execute_step() -> dict[str, Any]:
            try:
                return await asyncio.to_thread(_execute_workflow_body_sync, wf_name, data)
            except ValueError as exc:
                # Bad payloads / config errors are non-retryable — avoid retry storms.
                raise inngest.NonRetriableError(str(exc)) from exc

        t0 = time.monotonic()
        try:
            result = await ctx.step.run(f"execute-{wf_name}", _execute_step)
        except Exception:
            telemetry.record_outcome(
                wf_name,
                steps=1,
                failed=True,
                retried=retried,
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise
        # Record completion telemetry strictly AFTER the durable step succeeds.
        telemetry.record_outcome(
            wf_name,
            steps=1,
            failed=False,
            retried=retried,
            duration_ms=(time.monotonic() - t0) * 1000.0,
        )
        outcome = {
            "status": "ok",
            "workflow": wf_name,
            "operation_id": op_id,
            "result": result,
        }
        _record_completed_op(op_id, outcome)
        return outcome

    return _handler


_EVENT_ONLY_WORKFLOWS = frozenset({"backtesting", "strategy_validation"})


def build_registered_functions(client: Any | None = None) -> list[Any]:
    """Return the active Inngest function list based on validated config flags."""
    cfg = load_inngest_config()
    if not cfg.enabled:
        return []

    target_client = client if client is not None else inngest_client
    fns: list[Any] = []
    specs = (
        ("daily_scan", WorkloadClass.P2_SCHEDULED, True),
        ("market_report", WorkloadClass.P2_SCHEDULED, True),
        ("backtesting", WorkloadClass.P3_DEFERRABLE, False),
        ("strategy_validation", WorkloadClass.P3_DEFERRABLE, False),
        ("ai_recommendations", WorkloadClass.P2_SCHEDULED, True),
        ("resource_monitoring", WorkloadClass.P1_INTERACTIVE, False),
        ("maintenance", WorkloadClass.P2_SCHEDULED, False),
    )

    for wf_name, workload, trading_day_only in specs:
        if cfg.owner_for(wf_name) != "inngest":
            continue

        triggers = _WORKFLOW_TRIGGERS[wf_name]
        handler = _make_workflow_handler(wf_name, workload, trading_day_only)
        kwargs: dict[str, Any] = {
            "fn_id": f"stockpulse-{wf_name.replace('_', '-')}",
            "name": f"StockPulse {wf_name.replace('_', ' ').title()}",
            "trigger": triggers,
            "retries": cfg.default_retries,
            "concurrency": [inngest.Concurrency(limit=cfg.global_concurrency)],
            "timeouts": inngest.Timeouts(finish=timedelta(seconds=cfg.default_timeout_seconds)),
        }
        # Only apply event.data.operation_id idempotency on event-only workflows.
        # Cron triggers omit event.data.operation_id and would otherwise collide.
        if wf_name in _EVENT_ONLY_WORKFLOWS:
            kwargs["idempotency"] = "event.data.operation_id"

        fns.append(target_client.create_function(**kwargs)(handler))
    return fns


def _execute_workflow_body_sync(workflow: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Invoke the REAL existing repository entry points synchronously (safe for step.run)."""
    now_ist = datetime.now(IST)

    if workflow == "resource_monitoring":
        from core.db_usage import _neon_monitor
        snap = _neon_monitor.refresh()
        return {"workflow": workflow, "refreshed": True, "stale": bool(snap and snap.get("stale"))}

    if workflow == "maintenance":
        from core.db_usage import flush_usage
        flush_usage()
        return {"workflow": workflow, "flushed": True}

    if workflow == "daily_scan":
        from api import paper_trading
        result = paper_trading.trial_desk.run_discovery(now_ist)
        return {"workflow": workflow, "ran": True, "has_result": result is not None}

    if workflow == "market_report":
        from core.telegram_digest import run_digest_tick
        sent_kinds = run_digest_tick(now=now_ist)
        return {"workflow": workflow, "sent": list(sent_kinds or [])}

    if workflow == "ai_recommendations":
        from core.portfolio_recommendations import scan_portfolio_recommendations
        result = scan_portfolio_recommendations(trigger="inngest_scheduled")
        return {"workflow": workflow, "status": result.get("status") if isinstance(result, dict) else "ok"}

    if workflow == "backtesting":
        from core import backtest
        symbol, strategy, period, capital = _validate_backtest_payload(payload)
        if strategy == "rsi":
            res = backtest.backtest_rsi(symbol, period=period, initial_capital=capital)
        elif strategy == "macd":
            res = backtest.backtest_macd(symbol, period=period, initial_capital=capital)
        else:
            res = backtest.backtest_sma_crossover(symbol, period=period, initial_capital=capital)
        return {
            "workflow": workflow,
            "symbol": symbol,
            "strategy": strategy,
            "has_error": bool(isinstance(res, dict) and res.get("error")),
            "result": res,
        }

    if workflow == "strategy_validation":
        from core.strategy_lab import Store
        from core.strategy_lab.eligibility import evaluate_strategy_execution_eligibility
        version_id = str(payload.get("strategy_version_id") or payload.get("strategy_id") or "").strip()
        if not version_id:
            raise ValueError("strategy_version_id is required")
        store = Store()
        with store._transaction() as db:
            evidence = evaluate_strategy_execution_eligibility(
                db,
                version_id,
                strategy_id=payload.get("strategy_id"),
                expected_config_hash=payload.get("expected_config_hash"),
            )
        return {
            "workflow": workflow,
            "strategy_version_id": version_id,
            "paper_execution_allowed": bool(evidence.get("paper_execution_allowed")),
            "research_approved": bool(evidence.get("research_approved")),
            "shadow_eligible": bool(evidence.get("shadow_eligible")),
            "reject_reason": evidence.get("reject_reason"),
            "config_hash": evidence.get("config_hash"),
            "validation_backtest_id": evidence.get("validation_backtest_id"),
            "data_hash": evidence.get("data_hash"),
        }

    raise ValueError(f"Unknown workflow: {workflow}")


async def _execute_workflow_body(workflow: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Async adapter calling the verified synchronous workflow implementations off-loop."""
    import asyncio
    return await asyncio.to_thread(_execute_workflow_body_sync, workflow, payload)
