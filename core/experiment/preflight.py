"""Pre-session checks for the paper experiment (target: 08:55 IST).

Checks clock sanity, exchange calendar, credentials, NSE instrument mapping,
database readability, alert delivery configuration and warm-up history.
A failed blocking check prevents the worker from starting for the day.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from core.trader_core.calendar import IST, ExchangeCalendar, get_default_calendar

from .alerts import Alert, AlertSink
from .bars import BarAggregator
from .session import SessionPlan, build_session_plan
from .state import ExperimentStore
from .upstox_adapter import clean_symbol, warmup_experiment

ISIN_KEY_PATTERN = re.compile(r"^NSE_EQ\|[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def _to_ist(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


@dataclass
class PreflightCheck:
    name: str
    ok: bool
    detail: str
    blocking: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "detail": self.detail,
            "blocking": self.blocking,
        }


@dataclass
class PreflightReport:
    at: datetime
    trading_date: str
    trading_day: bool
    entries_allowed: bool
    ready: bool
    checks: List[PreflightCheck] = field(default_factory=list)
    warmup: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def check(self, name: str) -> Optional[PreflightCheck]:
        for item in self.checks:
            if item.name == name:
                return item
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "at": self.at.isoformat(),
            "trading_date": self.trading_date,
            "trading_day": self.trading_day,
            "entries_allowed": self.entries_allowed,
            "ready": self.ready,
            "checks": [c.to_dict() for c in self.checks],
            "warmup": self.warmup,
        }


async def run_preflight(
    client: Any,
    symbols: Iterable[str],
    store: ExperimentStore,
    *,
    calendar: Optional[ExchangeCalendar] = None,
    now: Optional[datetime] = None,
    alert_sink: Optional[AlertSink] = None,
    aggregator: Optional[BarAggregator] = None,
    required_bars: int = 200,
    lookback_days: int = 10,
) -> PreflightReport:
    raw_now = now or datetime.now(IST)
    current = _to_ist(raw_now)
    day = current.date()
    cal = calendar or get_default_calendar()
    plan: SessionPlan = build_session_plan(current, cal)
    checks: List[PreflightCheck] = []
    warmup: Dict[str, Dict[str, Any]] = {}

    checks.append(
        PreflightCheck(
            "clock",
            raw_now.tzinfo is not None,
            "timezone-aware clock" if raw_now.tzinfo is not None else "clock is naive; IST offset unknown",
        )
    )

    session_ok = bool(plan.is_trading_day and plan.session_start is not None)
    checks.append(
        PreflightCheck(
            "session",
            session_ok,
            plan.reason if session_ok else "%s: %s" % (day.isoformat(), plan.reason),
        )
    )

    clean_symbols: List[str] = []
    seen = set()
    for raw in symbols:
        sym = clean_symbol(raw)
        if sym and sym not in seen:
            seen.add(sym)
            clean_symbols.append(sym)

    if not session_ok:
        # Closed day or special session without validated schedule: record and stop.
        report = PreflightReport(
            at=current,
            trading_date=day.isoformat(),
            trading_day=bool(plan.is_trading_day),
            entries_allowed=bool(plan.entries_allowed),
            ready=False,
            checks=checks,
            warmup=warmup,
        )
        try:
            store.record_incident(
                "preflight_closed",
                "%s: %s" % (day.isoformat(), plan.reason),
                at=current,
            )
        except Exception:
            pass
        return report

    authenticated = getattr(client, "is_authenticated", None)
    if callable(authenticated):
        authenticated = authenticated()
    if authenticated is None:
        authenticated = bool(getattr(client, "token", ""))
    checks.append(
        PreflightCheck(
            "credentials",
            bool(authenticated),
            "access token configured" if authenticated else "missing Upstox access token",
        )
    )

    checks.append(
        PreflightCheck(
            "universe",
            bool(clean_symbols),
            "%d symbol(s)" % len(clean_symbols) if clean_symbols else "no symbols configured",
        )
    )

    invalid_instruments: List[str] = []
    for symbol in clean_symbols:
        try:
            key = str(client.resolve_instrument_key(symbol) or "")
        except Exception as exc:
            invalid_instruments.append("%s (%s)" % (symbol, exc))
            continue
        if not ISIN_KEY_PATTERN.match(key):
            invalid_instruments.append("%s (%s)" % (symbol, key or "no key"))
    checks.append(
        PreflightCheck(
            "instruments",
            not invalid_instruments,
            "all %d instrument keys resolve to NSE equity ISINs" % len(clean_symbols)
            if not invalid_instruments
            else "%d invalid: %s" % (len(invalid_instruments), ", ".join(invalid_instruments[:5])),
        )
    )

    database_ok = True
    database_detail = "state readable and writable"
    try:
        store.current_lease()
    except Exception as exc:
        database_ok = False
        database_detail = "state read failed: %s" % exc

    alerts_ok = callable(alert_sink)
    checks.append(
        PreflightCheck(
            "alerts",
            alerts_ok,
            "alert sink configured" if alerts_ok else "no alert sink configured",
        )
    )

    if clean_symbols:
        try:
            warmup = await warmup_experiment(
                client,
                clean_symbols,
                now=current,
                required_bars=required_bars,
                lookback_days=lookback_days,
                aggregator=aggregator,
            )
        except Exception as exc:
            warmup = {}
            warmup_ok = False
            warmup_detail = "warm-up failed: %s" % exc
        else:
            failures = []
            for symbol, info in warmup.items():
                if info.get("error"):
                    failures.append("%s: %s" % (symbol, info["error"]))
                elif not info.get("warmed_up"):
                    failures.append("%s: %d/%d bars" % (symbol, info.get("loaded", 0), required_bars))
            warmup_ok = bool(warmup) and not failures
            warmup_detail = (
                "all %d symbols loaded at least %d completed bars" % (len(warmup), required_bars)
                if warmup_ok
                else "%d symbol issue(s): %s" % (len(failures), ", ".join(failures[:5]))
            )
    else:
        warmup_ok = False
        warmup_detail = "no symbols to warm up"
    checks.append(PreflightCheck("warmup", warmup_ok, warmup_detail))

    ready = all(c.ok for c in checks if c.blocking)
    report = PreflightReport(
        at=current,
        trading_date=day.isoformat(),
        trading_day=True,
        entries_allowed=bool(plan.entries_allowed),
        ready=ready,
        checks=checks,
        warmup=warmup,
    )
    try:
        if ready:
            store.record_incident(
                "preflight_ok", "preflight passed for %s" % day.isoformat(), at=current
            )
        else:
            failed = [c.name for c in checks if c.blocking and not c.ok]
            store.record_incident(
                "preflight_failed",
                "preflight failed for %s: %s" % (day.isoformat(), ", ".join(failed)),
                at=current,
            )
    except Exception as exc:
        database_ok = False
        database_detail = "state write failed: %s" % exc
    checks.append(PreflightCheck("database", database_ok, database_detail))
    report.ready = ready and database_ok

    if not report.ready and callable(alert_sink):
        failed = [c for c in checks if c.blocking and not c.ok]
        alert_sink(
            Alert(
                at=current,
                kind="preflight_failed",
                detail="; ".join("%s: %s" % (c.name, c.detail) for c in failed),
                severity="critical",
            )
        )
    return report
