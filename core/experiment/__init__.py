"""Continuously monitored paper-trading experiment (Stage 1 foundation).

This package is intentionally isolated from the existing manual paper desk in
``core/intraday/paper_trading.py``. It provides the data/worker primitives
described in ``docs/LIVE_PAPER_TRADING_PLAN.md``:

* session gating against the NSE calendar,
* correct five-minute bar aggregation from tick events,
* quote freshness / feed-silence health checks,
* a durable worker lease, heartbeat and incident log.

Strategy rules, sizing, simulated fills and the ledger land in later stages.
Nothing in this package places real orders or mutates the manual paper account.
"""

from .session import (
    ENTRY_END,
    ENTRY_START,
    NO_ENTRY_AFTER,
    SQUARE_OFF,
    WARMUP_BARS,
    SessionPlan,
    build_session_plan,
    can_enter,
    can_square_off,
)
from .bars import Bar, BarAggregator, BarIngestResult, VolumeMode, detect_volume_mode
from .health import HealthMonitor, HealthSnapshot, HealthState
from .state import ExperimentStore, LeaseInfo, LeaseLostError
from .worker import ExperimentWorker, WorkerStatus
from .upstox_adapter import (
    UpstoxQuoteSource,
    infer_volume_mode,
    warmup_experiment,
)
from .reconcile import BarFieldDiff, ReconcileReport, reconcile_session
from .alerts import Alert, CompositeAlertSink, FileAlertSink, log_alert, read_alerts
from .watchdog import ExperimentWatchdog, WatchdogReport, make_watchdog
from .preflight import PreflightCheck, PreflightReport, run_preflight
from .service import DayReport, ExperimentConfig, ExperimentService

__all__ = [
    "ENTRY_END",
    "ENTRY_START",
    "NO_ENTRY_AFTER",
    "SQUARE_OFF",
    "WARMUP_BARS",
    "SessionPlan",
    "build_session_plan",
    "can_enter",
    "can_square_off",
    "Bar",
    "BarAggregator",
    "BarIngestResult",
    "VolumeMode",
    "detect_volume_mode",
    "HealthMonitor",
    "HealthSnapshot",
    "HealthState",
    "ExperimentStore",
    "LeaseInfo",
    "LeaseLostError",
    "ExperimentWorker",
    "WorkerStatus",
    "UpstoxQuoteSource",
    "infer_volume_mode",
    "warmup_experiment",
    "BarFieldDiff",
    "ReconcileReport",
    "reconcile_session",
    "Alert",
    "CompositeAlertSink",
    "FileAlertSink",
    "log_alert",
    "read_alerts",
    "ExperimentWatchdog",
    "WatchdogReport",
    "make_watchdog",
    "PreflightCheck",
    "PreflightReport",
    "run_preflight",
    "DayReport",
    "ExperimentConfig",
    "ExperimentService",
]
