"""Alert primitives for the paper experiment.

The experiment must alert on outages, risk locks and data gaps even when no
browser is open. Delivery is pluggable: the worker/preflight/watchdog call an
alert sink, and the default sink appends JSON lines to a durable log under
``data/experiment/`` so unattended runs leave evidence behind.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from core.trader_core.calendar import IST

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Alert:
    at: datetime
    kind: str
    detail: str
    severity: str = "warning"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "at": self.at.isoformat(),
            "kind": self.kind,
            "detail": self.detail,
            "severity": self.severity,
        }


AlertSink = Callable[[Alert], None]


class FileAlertSink:
    """Append alerts as JSON lines; creates the parent directory lazily."""

    def __init__(self, path: str = "data/experiment/alerts.jsonl") -> None:
        self.path = path

    def __call__(self, alert: Alert) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(alert.to_dict(), sort_keys=True) + "\n")


def log_alert(alert: Alert) -> None:
    level = logging.ERROR if alert.severity in ("critical", "error") else logging.WARNING
    logger.log(level, "experiment alert [%s] %s: %s", alert.kind, alert.severity, alert.detail)


def desktop_alert(alert: Alert) -> None:
    """Use arguments for variable text; never interpolate it into AppleScript."""
    script = ('on run argv\n display notification (item 1 of argv) '
              'with title "StockPulse · PAPER" subtitle (item 2 of argv)\nend run')
    subprocess.run(["/usr/bin/osascript", "-e", script, alert.detail[:350], alert.kind],
                   timeout=5, check=True)


def configured_sink(path: str) -> AlertSink:
    file_sink = FileAlertSink(path)
    if os.getenv("EXPERIMENT_DESKTOP_ALERTS") == "1":
        return CompositeAlertSink(file_sink, desktop_alert)
    return file_sink


class CompositeAlertSink:
    """Send each alert to several sinks; one failing sink does not block the rest."""

    def __init__(self, *sinks: AlertSink) -> None:
        self.sinks: List[AlertSink] = list(sinks)

    def __call__(self, alert: Alert) -> None:
        for sink in self.sinks:
            try:
                sink(alert)
            except Exception:  # pragma: no cover - defensive
                logger.exception("alert sink failed for %s", alert.kind)


def read_alerts(path: str = "data/experiment/alerts.jsonl") -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    alerts: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                alerts.append(json.loads(line))
            except ValueError:
                continue
    return alerts
