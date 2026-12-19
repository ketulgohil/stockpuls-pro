"""Command-line entry points for the paper experiment.

Run as separate supervised processes:

    python -m core.experiment preflight
    python -m core.experiment worker
    python -m core.experiment watchdog
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import subprocess
import sys
from datetime import time
from typing import List, Optional

from dotenv import load_dotenv

from .alerts import configured_sink
from .preflight import run_preflight
from .service import ExperimentConfig, ExperimentService
from .state import ExperimentStore
from .watchdog import ExperimentWatchdog


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m core.experiment",
        description="Continuously monitored paper-trading experiment",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review", help="read validation or forward session evidence")
    review.add_argument("--db-path", default="data/experiment/validation.db")
    notes = sub.add_parser("check-costs", help="compare redacted execution charges")
    notes.add_argument("csv_path")

    worker = sub.add_parser("worker", help="run the daily worker supervisor loop")
    worker.add_argument("--db-path", default=None)
    worker.add_argument("--alert-log", default=None)
    worker.add_argument("--symbols", default=None, help="comma-separated symbols")
    worker.add_argument("--universe", default=None, help="dated universe JSON file")
    worker.add_argument("--once", action="store_true", help="run one day then exit")
    worker.add_argument("--today", action="store_true", help="daily scheduled run; never wait for another date")
    worker.add_argument("--days", type=int, default=None, help="run at most N days")
    worker.add_argument("--poll-interval", type=float, default=None)

    preflight = sub.add_parser("preflight", help="run 08:55 pre-session checks once")
    preflight.add_argument("--db-path", default=None)
    preflight.add_argument("--alert-log", default=None)
    preflight.add_argument("--symbols", default=None)
    preflight.add_argument("--universe", default=None)

    watchdog = sub.add_parser("watchdog", help="run the independent heartbeat watchdog")
    watchdog.add_argument("--db-path", default=None)
    watchdog.add_argument("--alert-log", default=None)
    watchdog.add_argument("--interval", type=float, default=None)
    watchdog.add_argument("--max-heartbeat-age", type=float, default=None)
    watchdog.add_argument("--once", action="store_true", help="check once then exit")
    watchdog.add_argument(
        "--always", action="store_true", help="monitor outside trading hours too"
    )
    return parser


def _apply_common_env(args: argparse.Namespace) -> None:
    if getattr(args, "db_path", None):
        os.environ["EXPERIMENT_DB_PATH"] = args.db_path
    if getattr(args, "alert_log", None):
        os.environ["EXPERIMENT_ALERT_LOG"] = args.alert_log
    if getattr(args, "symbols", None):
        os.environ["EXPERIMENT_SYMBOLS"] = args.symbols
    if getattr(args, "universe", None):
        os.environ["EXPERIMENT_UNIVERSE_FILE"] = args.universe
    if getattr(args, "poll_interval", None) is not None:
        os.environ["EXPERIMENT_POLL_INTERVAL"] = str(args.poll_interval)


def _run_worker(args: argparse.Namespace) -> int:
    config = ExperimentConfig.from_env()
    service = ExperimentService(config)
    max_days = 1 if args.once else args.days
    try:
        if args.today:
            now = service.clock()
            if not config.preflight_time <= now.time() < time(15, 30):
                return 0
            if config.validation_only and sys.platform == "darwin":
                # Scoped to this process; leave system power settings unchanged.
                subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
            report = asyncio.run(service.run_day(now.date()))
            print(json.dumps(report.to_dict(), sort_keys=True, default=str))
            return 1 if report.error else 0
        reports = asyncio.run(service.run_forever(max_days=max_days))
    except KeyboardInterrupt:
        return 130
    for report in reports:
        print(json.dumps(report.to_dict(), sort_keys=True, default=str))
    return 0


def _run_preflight(args: argparse.Namespace) -> int:
    config = ExperimentConfig.from_env()
    store = ExperimentStore(config.db_path)
    sink = configured_sink(config.alert_log_path)
    try:
        from .market import MarketData

        client = MarketData()
        report = asyncio.run(
            run_preflight(
                client,
                config.symbols,
                store,
                alert_sink=sink,
                required_bars=config.warmup_required_bars,
                lookback_days=config.warmup_lookback_days,
            )
        )
        print(json.dumps(report.to_dict(), sort_keys=True, default=str))
        return 0 if report.ready else 1
    finally:
        store.close()


async def _watchdog_loop(watchdog: ExperimentWatchdog, interval: float, once: bool) -> None:
    if once:
        watchdog.check()
    else:
        await watchdog.run(interval_seconds=interval)


def _run_watchdog(args: argparse.Namespace) -> int:
    config = ExperimentConfig.from_env()
    interval = args.interval if args.interval is not None else config.watchdog_interval_seconds
    max_age = (
        args.max_heartbeat_age
        if args.max_heartbeat_age is not None
        else config.watchdog_max_heartbeat_age_seconds
    )
    store = ExperimentStore(config.db_path)
    watchdog = ExperimentWatchdog(
        store,
        alert_sink=configured_sink(config.alert_log_path),
        max_heartbeat_age_seconds=max_age,
        monitor_window=None if args.always else (time(9, 15), time(15, 30)),
        monitor_trading_days_only=not args.always,
    )
    try:
        asyncio.run(_watchdog_loop(watchdog, interval, args.once))
        if args.once and watchdog.last_report is not None:
            print(json.dumps(watchdog.last_report.to_dict(), sort_keys=True, default=str))
    except KeyboardInterrupt:
        return 130
    finally:
        store.close()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    _apply_common_env(args)
    if args.command == "check-costs":
        from .review import compare_notes
        result = compare_notes(args.csv_path)
        print(json.dumps(result, indent=2))
        return 0 if result["matched"] else 1
    if args.command == "review":
        from .ledger import ExperimentLedger
        db = ExperimentLedger(args.db_path, read_only=True)
        try:
            print(json.dumps(db.review(), indent=2))
        finally:
            db.close()
        return 0
    if args.command == "worker":
        return _run_worker(args)
    if args.command == "preflight":
        return _run_preflight(args)
    if args.command == "watchdog":
        return _run_watchdog(args)
    parser.error("unknown command")
    return 2
