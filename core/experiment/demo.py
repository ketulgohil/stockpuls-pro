"""Deterministic replay/demo fixture for the paper-trading experiment.

The generator produces synthetic five-minute OHLCV bars and two-sided quotes
that exercise the frozen strategy, ranking, sizing, fills, protective exits
and time exits.  Results are clearly labelled as replay/demo and are meant
for UI verification and deterministic tests only -- they are never mixed with
forward paper-trading evidence or the manual paper account.
"""

from __future__ import annotations

import argparse
import os
import random
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.trader_core.calendar import IST

from .alerts import FileAlertSink
from .ledger import ExperimentLedger
from .replay import ReplayDay, ReplayResult, bar_to_ticks, run_replay

FIXTURE_HISTORY_DAYS: Tuple[date, ...] = (
    date(2026, 12, 10),
    date(2026, 12, 11),
    date(2026, 12, 14),
    date(2026, 12, 15),
)
FIXTURE_SESSIONS: Tuple[date, ...] = (
    date(2026, 12, 16),
    date(2026, 12, 17),
    date(2026, 12, 18),
)
FIXTURE_HISTORY_SEED = 16
# Seeds selected so each continuous session produces a qualified entry signal
# at a different time of day (10:40, 10:30 and 10:00 IST respectively).
FIXTURE_SESSION_SEEDS: Tuple[int, ...] = (16 + 999, 127, 31)

DEMO_SYMBOL_CONFIGS: Tuple[Tuple[str, str, float], ...] = (
    ("TCS", "IT", 2400.0),
    ("INFY", "IT", 1300.0),
    ("RELIANCE", "Oil & Gas", 1450.0),
    ("HDFCBANK", "Banking", 900.0),
    ("SBIN", "Banking", 800.0),
    ("HINDUNILVR", "FMCG", 2800.0),
)


def make_fixture_bars(
    day: date,
    start_price: float,
    seed: int,
    *,
    n: int = 75,
) -> Tuple[List[Dict[str, Any]], float]:
    """Generate one synthetic session of five-minute bars (dicts) + close."""
    rng = random.Random(seed)
    start = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST)
    price = float(start_price)
    bars: List[Dict[str, Any]] = []
    for i in range(n):
        drift = 0.00035 if i < n * 0.8 else 0.0001
        ret = drift + rng.gauss(0.0, 0.0012)
        open_p = price
        close_p = round(open_p * (1.0 + ret), 2)
        high_p = round(max(open_p, close_p) * (1.0 + abs(rng.gauss(0.0, 0.0006))), 2)
        low_p = round(min(open_p, close_p) * (1.0 - abs(rng.gauss(0.0, 0.0006))), 2)
        if high_p <= max(open_p, close_p):
            high_p = round(max(open_p, close_p) + 0.05, 2)
        if low_p >= min(open_p, close_p):
            low_p = round(min(open_p, close_p) - 0.05, 2)
        volume = 10000 + rng.randint(0, 4000)
        ts = start + timedelta(minutes=5 * i)
        bars.append(
            {
                "timestamp": ts.isoformat(),
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": close_p,
                "volume": volume,
            }
        )
        price = close_p
    return bars, price


def build_fixture_series(
    start_price: float,
    *,
    history_days: Sequence[date] = FIXTURE_HISTORY_DAYS,
    sessions: Sequence[date] = FIXTURE_SESSIONS,
    history_seed: int = FIXTURE_HISTORY_SEED,
    session_seeds: Sequence[int] = FIXTURE_SESSION_SEEDS,
    n: int = 75,
) -> Dict[str, Any]:
    """Build continuous history and session bars for one instrument."""
    price = float(start_price)
    history: List[Dict[str, Any]] = []
    for k, day in enumerate(history_days):
        bars, price = make_fixture_bars(day, price, history_seed + k * 17, n=n)
        history.extend(bars)
    session_bars: Dict[str, List[Dict[str, Any]]] = {}
    for idx, session_day in enumerate(sessions):
        seed = session_seeds[idx % len(session_seeds)]
        bars, price = make_fixture_bars(session_day, price, seed, n=n)
        session_bars[session_day.isoformat()] = bars
    return {
        "history": history,
        "session_bars": session_bars,
        "last_close": price,
    }


def _symbol_quote_profile(symbol: str, price: float) -> Dict[str, float]:
    """Quote/depth profile.  SBIN simulates a wide spread to exercise rejects."""
    if symbol.upper() == "SBIN":
        spread = 0.0020 * float(price)  # 20 bps of midpoint (> 10 bps limit)
    else:
        spread = 0.10
    half = spread / 2.0
    return {
        "bid": round(price - half, 2),
        "ask": round(price + half, 2),
        "bid_qty": 5000.0,
        "ask_qty": 5000.0,
    }


def build_demo_days(
    symbol_configs: Sequence[Tuple[str, str, float]] = DEMO_SYMBOL_CONFIGS,
    *,
    history_days: Sequence[date] = FIXTURE_HISTORY_DAYS,
    sessions: Sequence[date] = FIXTURE_SESSIONS,
    n: int = 75,
) -> Tuple[List[str], List[ReplayDay]]:
    """Build replay days for the demo universe with combined quote events."""
    symbols = [sym for sym, _sector, _start in symbol_configs]
    series = {
        sym: build_fixture_series(
            start,
            history_days=history_days,
            sessions=sessions,
            n=n,
        )
        for sym, _sector, start in symbol_configs
    }
    days: List[ReplayDay] = []
    # Replay days are continuous: each session's warm-up history includes every
    # earlier replay session so rolling indicators match a live multi-day run.
    cumulative_history: Dict[str, List[Dict[str, Any]]] = {
        sym: list(series[sym]["history"]) for sym in symbols
    }
    for session_day in sessions:
        day_key = session_day.isoformat()
        history = {sym: list(cumulative_history[sym]) for sym in symbols}
        events: List[Dict[str, Any]] = []
        quotes_by_time: Dict[datetime, Dict[str, Any]] = {}
        for sym in symbols:
            today_bars = series[sym]["session_bars"][day_key]
            for bar in today_bars:
                events.extend(bar_to_ticks(sym, bar))
                end = datetime.fromisoformat(bar["timestamp"]) + timedelta(minutes=5)
                close = float(bar["close"])
                profile = _symbol_quote_profile(sym, close)
                for offset_seconds in (0, 1):
                    at = end + timedelta(seconds=offset_seconds)
                    quotes_by_time.setdefault(at, {})[sym] = {
                        "symbol": sym,
                        "timestamp": at.isoformat(),
                        "last_price": (profile["bid"] + profile["ask"]) / 2.0,
                        "bid": profile["bid"],
                        "ask": profile["ask"],
                        "bid_qty": profile["bid_qty"],
                        "ask_qty": profile["ask_qty"],
                        "depth_present": True,
                    }
        for at in sorted(quotes_by_time):
            events.append(
                {
                    "at": at,
                    "kind": "quote",
                    "quotes": quotes_by_time[at],
                }
            )
        events.sort(key=lambda event: event["at"])
        days.append(ReplayDay(trading_date=session_day, history=history, events=events))
        for sym in symbols:
            cumulative_history[sym].extend(series[sym]["session_bars"][day_key])
    return symbols, days


def seed_demo_database(
    db_path: str = "data/experiment/demo.db",
    *,
    alert_log_path: str = "data/experiment/demo_alerts.jsonl",
    reset: bool = True,
) -> ReplayResult:
    """Create (or reset) a deterministic replay/demo ledger database."""
    if os.path.exists(db_path):
        existing = ExperimentLedger(db_path, read_only=True)
        try:
            if not existing.initialized() or (existing.get_account() or {}).get("mode") != "replay":
                raise ValueError("Demo seeding requires a new path or a replay ledger")
        finally:
            existing.close()
    if reset:
        for path in (db_path, db_path + "-wal", db_path + "-shm"):
            if path and os.path.exists(path):
                os.remove(path)
    symbols, days = build_demo_days()
    sector_map = {sym: sector for sym, sector, _start in DEMO_SYMBOL_CONFIGS}
    sink = FileAlertSink(alert_log_path)
    return run_replay(
        db_path,
        symbols,
        days,
        mode="replay",
        sector_map=sector_map,
        alert_sink=sink,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Seed deterministic experiment replay/demo ledger")
    parser.add_argument("--db", default="data/experiment/demo.db")
    parser.add_argument("--alerts", default="data/experiment/demo_alerts.jsonl")
    parser.add_argument("--no-reset", action="store_true")
    args = parser.parse_args(argv)
    result = seed_demo_database(args.db, alert_log_path=args.alerts, reset=not args.no_reset)
    print(
        "Seeded replay/demo ledger: %s (days=%d, decisions=%d, orders=%d, fills=%d, equity=%.2f)"
        % (
            args.db,
            len(result.days),
            len(result.decisions),
            len(result.orders),
            len(result.fills),
            float(result.metrics.get("equity", 0.0)),
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
