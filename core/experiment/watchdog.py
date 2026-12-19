"""Independent watchdog for the continuously monitored paper experiment.

The watchdog is a separate process from the worker. It only reads the durable
SQLite state (lease, heartbeat, incidents) and raises alerts when the worker
disappears, loses its lease, stops heartbeating or reports a degraded state.
It never places orders or writes experiment state.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Callable, Dict, List, Optional, Tuple

from core.trader_core.calendar import IST, ExchangeCalendar, get_default_calendar

from .alerts import Alert, AlertSink, FileAlertSink, log_alert
from .state import ExperimentStore

logger = logging.getLogger(__name__)


def _to_ist(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


def _parse_iso(value: str) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)


@dataclass
class WatchdogReport:
    at: datetime
    in_window: bool
    healthy: bool
    alerts: List[Alert] = field(default_factory=list)
    recovered: List[str] = field(default_factory=list)
    lease_active: bool = False
    lease_owner: Optional[str] = None
    heartbeat_age_seconds: Optional[float] = None
    heartbeat_status: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "at": self.at.isoformat(),
            "in_window": self.in_window,
            "healthy": self.healthy,
            "alerts": [a.to_dict() for a in self.alerts],
            "recovered": list(self.recovered),
            "lease_active": self.lease_active,
            "lease_owner": self.lease_owner,
            "heartbeat_age_seconds": self.heartbeat_age_seconds,
            "heartbeat_status": self.heartbeat_status,
        }


class ExperimentWatchdog:
    """Read-only health checker with alert deduplication."""

    def __init__(
        self,
        store: ExperimentStore,
        *,
        alert_sink: Optional[AlertSink] = None,
        max_heartbeat_age_seconds: float = 20.0,
        calendar: Optional[ExchangeCalendar] = None,
        monitor_window: Optional[Tuple[time, time]] = (time(9, 15), time(15, 30)),
        monitor_trading_days_only: bool = True,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self.store = store
        self.alert_sink: AlertSink = alert_sink or log_alert
        self.max_heartbeat_age_seconds = float(max_heartbeat_age_seconds)
        self.calendar = calendar or get_default_calendar()
        self.monitor_window = monitor_window
        self.monitor_trading_days_only = monitor_trading_days_only
        self.clock = clock or (lambda: datetime.now(IST))
        self._active: Dict[str, str] = {}
        self.last_report: Optional[WatchdogReport] = None

    # ------------------------------------------------------------------
    # Window and alert emission
    # ------------------------------------------------------------------
    def in_monitoring_window(self, now: datetime) -> bool:
        current = _to_ist(now)
        if self.monitor_trading_days_only:
            try:
                if not self.calendar.is_trading_day(current.date()):
                    return False
            except Exception:
                pass
        if self.monitor_window is None:
            return True
        start, end = self.monitor_window
        return start <= current.time() <= end

    def _emit(self, alert: Alert) -> None:
        try:
            self.alert_sink(alert)
        except Exception:  # pragma: no cover - sink failure must not kill watchdog
            logger.exception("watchdog alert sink failed for %s", alert.kind)

    # ------------------------------------------------------------------
    # One check
    # ------------------------------------------------------------------
    def check(self, now: Optional[datetime] = None) -> WatchdogReport:
        current = _to_ist(now or self.clock())
        if not self.in_monitoring_window(current):
            self._active.clear()
            report = WatchdogReport(at=current, in_window=False, healthy=True)
            self.last_report = report
            return report

        problems: List[Tuple[str, str, str]] = []
        lease_active = False
        lease_owner: Optional[str] = None
        heartbeat_age: Optional[float] = None
        heartbeat_status: Optional[str] = None
        lease = None
        latest = None
        try:
            lease = self.store.current_lease()
            latest = self.store.latest_heartbeat()
        except Exception as exc:
            problems.append(("store_error", "cannot read experiment state: %s" % exc, "critical"))

        if lease is None:
            if not any(kind == "store_error" for kind, _, _ in problems):
                problems.append(("lease_missing", "no worker holds the experiment lease", "critical"))
        else:
            lease_owner = lease.owner_id
            lease_active = lease.expires_at > current
            if not lease_active:
                problems.append(
                    (
                        "lease_expired",
                        "lease for %s expired at %s" % (lease.owner_id, lease.expires_at.isoformat()),
                        "critical",
                    )
                )

        if latest is None:
            if not any(kind == "store_error" for kind, _, _ in problems):
                problems.append(("heartbeat_missing", "worker has not recorded a heartbeat", "critical"))
        else:
            heartbeat_status = str(latest.get("status"))
            at = _parse_iso(str(latest.get("at", "")))
            if at is None:
                problems.append(("heartbeat_invalid", "latest heartbeat timestamp is unreadable", "critical"))
            else:
                heartbeat_age = max(0.0, (current - at).total_seconds())
                if heartbeat_age > self.max_heartbeat_age_seconds:
                    problems.append(
                        (
                            "heartbeat_stale",
                            "latest heartbeat from %s is %.1fs old (limit %.1fs)"
                            % (latest.get("owner_id"), heartbeat_age, self.max_heartbeat_age_seconds),
                            "critical",
                        )
                    )
            if lease is not None and (
                lease.owner_id != latest.get("owner_id")
                or int(lease.fencing_token) != int(latest.get("fencing_token", -1))
            ):
                problems.append(
                    (
                        "heartbeat_owner_mismatch",
                        "heartbeat owner/token %s/%s does not match lease %s/%s"
                        % (
                            latest.get("owner_id"),
                            latest.get("fencing_token"),
                            lease.owner_id,
                            lease.fencing_token,
                        ),
                        "warning",
                    )
                )
            if heartbeat_status in ("degraded", "unhealthy"):
                detail = str(latest.get("detail") or heartbeat_status)
                problems.append(("worker_degraded", detail, "warning"))

        current_map = {kind: detail for kind, detail, _ in problems}
        alerts: List[Alert] = []
        for kind, detail, severity in problems:
            if kind in self._active:
                continue
            alert = Alert(at=current, kind=kind, detail=detail, severity=severity)
            alerts.append(alert)
            self._emit(alert)
        recovered: List[str] = []
        for kind in sorted(set(self._active) - set(current_map)):
            recovered.append(kind)
            alert = Alert(
                at=current,
                kind="watchdog_recovered",
                detail="%s cleared" % kind,
                severity="info",
            )
            alerts.append(alert)
            self._emit(alert)
        self._active = current_map
        report = WatchdogReport(
            at=current,
            in_window=True,
            healthy=not self._active,
            alerts=alerts,
            recovered=recovered,
            lease_active=lease_active,
            lease_owner=lease_owner,
            heartbeat_age_seconds=heartbeat_age,
            heartbeat_status=heartbeat_status,
        )
        self.last_report = report
        return report

    # ------------------------------------------------------------------
    # Loop
    # ------------------------------------------------------------------
    async def run(
        self,
        *,
        interval_seconds: float = 5.0,
        max_iterations: Optional[int] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> None:
        iterations = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            try:
                self.check()
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("watchdog check failed: %s", exc)
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                break
            await asyncio.sleep(max(0.0, interval_seconds))


def make_watchdog(
    db_path: str,
    alert_log_path: str = "data/experiment/alerts.jsonl",
    **kwargs,
) -> ExperimentWatchdog:
    return ExperimentWatchdog(
        ExperimentStore(db_path),
        alert_sink=FileAlertSink(alert_log_path),
        **kwargs,
    )
