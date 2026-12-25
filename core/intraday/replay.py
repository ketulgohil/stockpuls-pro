"""Chronological replay of the paper trial's strategies.

The replay answers one question: on the same instruments, sessions, and
₹50,000 starting balance, how do the four daily-confirmation rules compare
with the ORB and technical-confluence baseline?

Replay rules (kept explicit so a result can be audited):

* A daily setup for session ``S`` is computed only from daily candles strictly
  before ``S``. The intraday scan never sees the session it is trading.
* A signal is evaluated on a completed five-minute bar. The fill is the open of
  the next available bar, never the signal bar's close.
* A bar that touches both the stop and the target is resolved as a stop first.
  This is the conservative choice and avoids optimistic path assumptions.
* Costs are the statutory intraday costs from ``trader_core.costs`` plus 0.05%
  slippage on each side. ``gross_pnl`` uses slipped fills; ``net_pnl`` also
  subtracts statutory costs.
* Drawdown is measured on marked equity (cash plus open positions) at every
  five-minute bar.

Each strategy runs on its own ₹50,000 ledger so the comparison is not distorted
by one strategy consuming another's capital.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from core.intraday.confirmations import (
    ADAPTERS,
    REWARD_RISK,
    is_watch_only,
)
from core.intraday.daily_discovery import preceding_session
from core.intraday.daily_setups import (
    DEFAULT_MIN_VOLUME,
    DEFAULT_PRICE_FLOOR,
    MIN_DAILY_BARS,
    find_setups,
    reference_levels,
)
import pandas as pd

from core.indicators import ema, rsi
from core.intraday.orb import ORBScanner
from core.intraday.signals import ConfluenceSignalEngine
from core.trader_core import IST, calculate_intraday_costs

STARTING_CAPITAL = 50_000.0
MAX_ENTRIES_PER_SESSION = 5
POSITION_CAP_PCT = 0.15
SESSION_SLOTS = 75
SLIPPAGE_RATE = 0.0005
OPEN_MINUTE = 9 * 60 + 15

CONFIRMATION_TAGS = ("breakout_20d", "reclaim_ma20", "bull_flag", "oversold_bounce")
BASELINE_STRATEGIES = ("orb", "confluence")
STRATEGY_ORDER = BASELINE_STRATEGIES + CONFIRMATION_TAGS
STRATEGY_LABELS = {
    "orb": "Opening range breakout",
    "confluence": "Technical confluence",
    "breakout_20d": "20-session breakout",
    "reclaim_ma20": "MA20 reclaim",
    "bull_flag": "Bull flag",
    "oversold_bounce": "Oversold bounce",
}
_ADAPTERS = {adapter.tag: adapter for adapter in ADAPTERS}
_NOTES = {
    "daily_setups": "Computed only from daily candles before the session being replayed.",
    "fills": "Signal evaluated on a completed 5-minute bar; fill at the next available bar open.",
    "baseline_vwap": "Historical VWAP is estimated from completed OHLCV bars. The paper trial uses quote VWAP when available.",
    "stop_and_target_same_bar": "Resolved as stop first (conservative).",
    "costs": "Statutory intraday costs plus 0.05% slippage on entry and exit.",
    "drawdown": "Peak-to-trough of marked equity at each 5-minute bar.",
    "ledger": "Each strategy runs on its own ₹50,000 ledger.",
}


def _clean(symbol):
    return str(symbol).upper().replace(".NS", "").replace(".BO", "").strip()


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def trade_costs(buy_price, sell_price, qty, session_date):
    """Statutory intraday costs, with the Time Machine fallback estimate."""
    try:
        breakdown = calculate_intraday_costs(
            Decimal(str(round(buy_price, 2))),
            Decimal(str(round(sell_price, 2))),
            int(qty),
            exchange="NSE",
            segment="EQ",
            broker_schedule="discount",
            effective_date=session_date,
        )
        return float(breakdown.total_costs)
    except Exception:
        turnover = (buy_price + sell_price) * qty
        return (
            min(40.0, turnover * 0.0003)
            + sell_price * qty * 0.00025
            + turnover * 0.0000297
            + turnover * 0.000001
            + buy_price * qty * 0.00003
        )


def daily_record(symbol, session_date, daily_rows, min_price=DEFAULT_PRICE_FLOOR,
                 min_volume=DEFAULT_MIN_VOLUME, expected_session=None):
    """Build the shadow daily record available before ``session_date``."""
    clean = _clean(symbol)
    rows = [row for row in daily_rows if row[0] < session_date]
    record = {
        "symbol": clean,
        "session_date": rows[-1][0] if rows else None,
        "setup_tags": [],
        "reference_levels": {},
        "liquidity": {"min_price": min_price, "min_volume": min_volume},
        "status": "missing_data",
        "reason": "No completed daily candles before the session",
    }
    if rows and expected_session and rows[-1][0] != expected_session:
        record.update(status="stale_data", reason=f"Expected completed candle for {expected_session}")
        return record
    if len(rows) < MIN_DAILY_BARS:
        if rows:
            record.update(status="short_history",
                          reason="Only %d completed candles before the session" % len(rows))
        return record
    closes = [row[1] for row in rows]
    tags, numbers = find_setups(closes)
    price, volume = rows[-1][1], rows[-1][2]
    record["reference_levels"] = reference_levels(closes, numbers)
    record["liquidity"] = {"price": price, "volume": volume,
                           "min_price": min_price, "min_volume": min_volume}
    if price < min_price or (min_volume > 0 and volume < min_volume):
        record.update(status="illiquid", reason="Below the price or completed-session volume floor")
    elif not tags:
        record.update(status="no_setup", reason="No daily setup tag")
    else:
        record.update(setup_tags=tags, status="setup", reason=None)
    return record


def _session_features(bars):
    ordered = sorted(bars.items())
    closes = pd.Series([bar["close"] for _, bar in ordered], dtype=float)
    ema9, ema20, momentum = ema(closes, 9), ema(closes, 20), rsi(closes, 14).fillna(50)
    volumes = [bar["volume"] for _, bar in ordered]
    features = {}
    cumulative_pv = cumulative_volume = 0
    for index, (slot, bar) in enumerate(ordered):
        typical = (bar["high"] + bar["low"] + bar["close"]) / 3
        cumulative_pv += typical * bar["volume"]
        cumulative_volume += bar["volume"]
        window = volumes[max(0, index - 19):index + 1]
        features[slot] = {
            "vwap": cumulative_pv / cumulative_volume if cumulative_volume else typical,
            "ema9": ema9.iloc[index], "ema20": ema20.iloc[index], "rsi": momentum.iloc[index],
            "avg_volume": sum(window) / len(window),
            "bar_count": index + 1,
        }
    return features


def _opening_range(bars):
    rows = [bars.get(slot) for slot in (0, 1, 2)]
    if not all(rows):
        return None
    return {"locked": True, "high": max(row["high"] for row in rows),
            "low": min(row["low"] for row in rows)}


def _orb_signal(symbol, bar, feature, opening_range):
    signal = ORBScanner().evaluate_breakout(
        symbol, opening_range, bar, feature["avg_volume"], feature["vwap"])
    if signal:
        signal.update(bar_time=bar["timestamp"], level=None)
    return signal


def _confluence_signal(symbol, bar, feature):
    if feature["bar_count"] < 20:
        return None
    close = bar["close"]
    signal = ConfluenceSignalEngine().evaluate_signal(
        symbol, close, feature["vwap"], feature["ema9"], feature["ema20"],
        feature["rsi"], bar["volume"], feature["avg_volume"])
    if not signal["qualified"]:
        return None
    return {
        "bar_time": bar["timestamp"], "entry_price": close,
        "stop_loss": signal["invalidation_sl"], "target_1": close * 1.03, "level": None,
    }


def _detect(strategy, symbol, record, bars, features, slot, opening_range):
    if strategy == "orb":
        signal = _orb_signal(symbol, bars[slot], features[slot], opening_range) if slot >= 3 else None
    elif strategy == "confluence":
        signal = _confluence_signal(symbol, bars[slot], features[slot])
    else:
        if not record or record.get("status") != "setup":
            return None
        adapter = _ADAPTERS.get(strategy)
        if adapter is None or strategy not in record.get("setup_tags", []):
            return None
        signal = adapter.confirm(record, bars[slot])
    if signal:
        signal["slot"] = slot
    return signal


def _next_slot(bars, slot):
    candidates = [candidate for candidate in bars if candidate > slot]
    return min(candidates) if candidates else None


def _run_strategy(strategy, sessions, records, dates, starting_capital, slippage):
    cash = starting_capital
    open_positions = {}
    trades = []
    equity_curve = []
    skips = []
    skip_counts = {}
    watchlist = 0
    peak_equity = starting_capital
    max_drawdown = 0.0

    def skip(date, symbol, slot, reason):
        skip_counts[reason] = skip_counts.get(reason, 0) + 1
        if len(skips) < 1000:
            skips.append({"session": date, "symbol": _clean(symbol), "slot": slot, "reason": reason})

    def close_position(symbol, pos, slot, when, exit_price, outcome, date):
        nonlocal cash
        fill_exit = exit_price * (1 - slippage)
        gross = (fill_exit - pos["entry_fill"]) * pos["qty"]
        costs = trade_costs(pos["entry_fill"], fill_exit, pos["qty"], date)
        net = gross - costs
        cash += fill_exit * pos["qty"] - costs
        trades.append({
            "strategy": strategy, "symbol": _clean(symbol), "session": date,
            "signal_slot": pos["signal_slot"], "signal_time": pos["signal_time"],
            "signal_close": round(pos["signal_close"], 4), "level": pos["level"],
            "fill_slot": pos["fill_slot"], "fill_time": pos["fill_time"],
            "entry": round(pos["entry_fill"], 4), "stop": round(pos["stop"], 4),
            "target": round(pos["target"], 4), "qty": pos["qty"],
            "exit_slot": slot, "exit_time": when, "exit_price": round(fill_exit, 4),
            "outcome": outcome, "gross_pnl": round(gross, 2),
            "estimated_costs": round(costs, 2), "net_pnl": round(net, 2),
        })
        open_positions.pop(symbol, None)

    for date in dates:
        day_bars = {symbol: sessions[symbol][date] for symbol in sessions if date in sessions[symbol]}
        if not day_bars:
            continue
        features = ({symbol: _session_features(bars) for symbol, bars in day_bars.items()}
                    if strategy in BASELINE_STRATEGIES else {})
        signals_by_slot = {}
        for symbol, bars in day_bars.items():
            record = records.get((symbol, date))
            if strategy in CONFIRMATION_TAGS and record["status"] != "setup":
                if record["status"] != "no_setup":
                    skip(date, symbol, min(bars), record["status"])
                continue
            if strategy == "oversold_bounce" and record and is_watch_only(record):
                watchlist += 1
            opening_range = _opening_range(bars) if strategy == "orb" else None
            for slot in bars:
                signal = _detect(strategy, symbol, record, bars, features.get(symbol), slot, opening_range)
                if signal:
                    signals_by_slot.setdefault(slot, []).append((symbol, signal))

        entries_today = 0
        signaled = set()
        pending = {}
        max_slot = max(max(bars) for bars in day_bars.values())
        for slot in range(max_slot + 1):
            for symbol, signal in pending.pop(slot, []):
                bars = day_bars[symbol]
                bar = bars.get(slot)
                if bar is None:
                    skip(date, symbol, slot, "missing_fill_bar")
                    continue
                fill_price = bar["open"]
                stop, target = signal["stop_loss"], signal["target_1"]
                if strategy == "confluence":
                    target = fill_price * 1.03
                if strategy in CONFIRMATION_TAGS:
                    if signal.get("level") is not None and fill_price < signal["level"]:
                        skip(date, symbol, slot, "fill_below_level")
                        continue
                    target = fill_price + REWARD_RISK * (fill_price - stop)
                if not 0 < stop < fill_price < target:
                    skip(date, symbol, slot, "invalid_entry_range")
                    continue
                if len(open_positions) >= MAX_ENTRIES_PER_SESSION:
                    skip(date, symbol, slot, "open_limit")
                    continue
                if entries_today >= MAX_ENTRIES_PER_SESSION:
                    skip(date, symbol, slot, "daily_limit")
                    continue
                fill_entry = fill_price * (1 + slippage)
                qty = int(min(cash, starting_capital * POSITION_CAP_PCT) / fill_entry)
                if qty < 1:
                    skip(date, symbol, slot, "budget")
                    continue
                cash -= fill_entry * qty
                open_positions[symbol] = {
                    "qty": qty, "entry_fill": fill_entry, "stop": stop, "target": target,
                    "signal_slot": signal.get("slot", signal.get("bar_time")),
                    "signal_time": signal.get("bar_time"), "signal_close": signal.get("entry_price"),
                    "level": signal.get("level"), "fill_slot": slot, "fill_time": bar["timestamp"],
                    "last_price": bar["close"],
                }
                entries_today += 1

            for symbol in list(open_positions):
                pos = open_positions[symbol]
                bar = day_bars[symbol].get(slot)
                if not bar:
                    continue
                hit_stop = bar["low"] <= pos["stop"]
                hit_target = bar["high"] >= pos["target"]
                if hit_stop:  # stop first when both are touched
                    close_position(symbol, pos, slot, bar["timestamp"], min(bar["open"], pos["stop"]),
                                   "STOP_LOSS_HIT", date)
                elif hit_target:
                    close_position(symbol, pos, slot, bar["timestamp"], pos["target"],
                                   "TARGET_HIT", date)

            for symbol, pos in open_positions.items():
                bar = day_bars[symbol].get(slot)
                if bar:
                    pos["last_price"] = bar["close"]
            equity = cash + sum(pos["qty"] * pos["last_price"] for pos in open_positions.values())
            peak_equity = max(peak_equity, equity)
            max_drawdown = max(max_drawdown, peak_equity - equity)

            for symbol, signal in signals_by_slot.get(slot, []):
                if symbol in signaled:
                    # A daily setup confirms on many bars; only the first
                    # confirmation per symbol and session is a candidate.
                    continue
                if symbol in open_positions:
                    continue
                signaled.add(symbol)
                if entries_today >= MAX_ENTRIES_PER_SESSION:
                    skip(date, symbol, slot, "daily_limit")
                    continue
                next_slot = _next_slot(day_bars[symbol], slot)
                if next_slot is None:
                    skip(date, symbol, slot, "no_next_bar")
                    continue
                if next_slot >= SESSION_SLOTS - 1:
                    skip(date, symbol, slot, "session_cutoff")
                    continue
                pending.setdefault(next_slot, []).append((symbol, signal))

        for symbol in list(open_positions):
            bars = day_bars[symbol]
            last_slot = max(bars)
            close_position(symbol, open_positions[symbol], last_slot, bars[last_slot]["timestamp"],
                           bars[last_slot]["close"], "SESSION_EXIT", date)
        peak_equity = max(peak_equity, cash)
        max_drawdown = max(max_drawdown, peak_equity - cash)
        equity_curve.append({"date": date, "equity": round(cash, 2)})

    net_pnls = [trade["net_pnl"] for trade in trades]
    wins = sum(1 for pnl in net_pnls if pnl > 0)
    gross_profit = sum(pnl for pnl in net_pnls if pnl > 0)
    gross_loss = sum(abs(pnl) for pnl in net_pnls if pnl < 0)
    # ``None`` rather than ``inf`` so the report is JSON-safe (no losing trades).
    profit_factor = (round(gross_profit / gross_loss, 2) if gross_loss
                     else (None if gross_profit else 0.0))
    risk_r = []
    for trade in trades:
        risk = (trade["entry"] - trade["stop"]) * trade["qty"]
        if risk > 0:
            risk_r.append(trade["net_pnl"] / risk)
    return {
        "strategy": strategy,
        "label": STRATEGY_LABELS[strategy],
        "sessions": len(dates),
        "instruments": len(sessions),
        "starting_capital": round(starting_capital, 2),
        "ending_capital": round(cash, 2),
        "fills": len(trades),
        "skips": sum(skip_counts.values()),
        "skip_reasons": skip_counts,
        "watchlist": watchlist,
        "gross_pnl": round(sum(trade["gross_pnl"] for trade in trades), 2),
        "estimated_costs": round(sum(trade["estimated_costs"] for trade in trades), 2),
        "net_pnl": round(sum(net_pnls), 2),
        "win_rate": round(wins / len(trades), 4) if trades else 0.0,
        "profit_factor": profit_factor,
        "avg_r": round(sum(risk_r) / len(risk_r), 4) if risk_r else 0.0,
        "max_drawdown": round(max_drawdown, 2),
        "equity_curve": equity_curve,
        "trades": trades,
        "skips_detail": skips,
    }


def build_replay_validation_summary(sessions, dates, walk_forward, slippage):
    """Build a deterministic validation summary for an intraday replay run."""
    canonical = json.dumps(
        {
            "dates": dates,
            "symbols": sorted(sessions),
            "sessions": {
                sym: {
                    day: [
                        [slot, bar["open"], bar["high"], bar["low"], bar["close"], bar["volume"]]
                        for slot, bar in sorted(days[day].items())
                    ]
                    for day in sorted(days)
                }
                for sym, days in sorted(sessions.items())
            },
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    data_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    disjoint = False
    is_range = None
    oos_range = None
    if walk_forward:
        is_sessions = walk_forward["in_sample"]["sessions"]
        oos_sessions = walk_forward["out_of_sample"]["sessions"]
        if is_sessions:
            is_range = {"start_date": is_sessions[0], "end_date": is_sessions[-1]}
        if oos_sessions:
            oos_range = {"start_date": oos_sessions[0], "end_date": oos_sessions[-1]}
        disjoint = bool(is_sessions and oos_sessions and oos_sessions[0] > is_sessions[-1])
    return {
        "data_hash": data_hash,
        "session_count": len(dates),
        "slippage_rate": float(slippage),
        "split_disjoint": disjoint,
        "in_sample_range": is_range,
        "out_of_sample_range": oos_range,
        "embargo_sessions": walk_forward["embargo_sessions"] if walk_forward else 0,
    }


def run_replay(sessions, daily, strategies=None, starting_capital=STARTING_CAPITAL,
               slippage=SLIPPAGE_RATE, min_price=DEFAULT_PRICE_FLOOR,
               min_volume=DEFAULT_MIN_VOLUME, split_ratio=0.70, embargo_sessions=1):
    """Run each strategy on its own ledger over the supplied market data.

    ``sessions`` maps symbol -> {session date -> {slot -> bar}}. ``daily`` maps
    symbol -> [(date, close, volume)] oldest first. Bars must contain
    ``timestamp``, ``open``, ``high``, ``low``, ``close`` and ``volume``.
    """
    if slippage < 0:
        raise ValueError("slippage cannot be negative")
    if not 0 < split_ratio < 1 or embargo_sessions < 0:
        raise ValueError("invalid walk-forward split or embargo")
    selected = list(strategies) if strategies else list(STRATEGY_ORDER)
    unknown = [name for name in selected if name not in STRATEGY_ORDER]
    if unknown:
        raise ValueError("unknown strategies: %s" % ", ".join(unknown))
    sessions = {_clean(symbol): value for symbol, value in sessions.items()}
    daily = {_clean(symbol): value for symbol, value in daily.items()}
    dates = sorted({date for symbol in sessions for date in sessions[symbol]})
    records = {}
    if any(name in CONFIRMATION_TAGS for name in selected):
        previous_sessions = {day: preceding_session(date.fromisoformat(day)) for day in dates}
        for symbol in sessions:
            for day in sessions[symbol]:
                expected = previous_sessions[day]
                records[(symbol, day)] = daily_record(
                    symbol, day, daily.get(symbol, []), min_price, min_volume,
                    expected_session=expected.isoformat() if expected else None)
    def run_window(window):
        return {
            name: _run_strategy(name, sessions, records, window, float(starting_capital), float(slippage))
            for name in selected
        }

    def comparison(reports):
        fields = ("strategy", "label", "fills", "skips", "gross_pnl", "estimated_costs",
                  "net_pnl", "win_rate", "profit_factor", "avg_r", "max_drawdown")
        return [{field: report[field] for field in fields} for report in reports.values()]

    reports = run_window(dates)
    walk_forward = None
    if len(dates) >= 2:
        split = max(1, min(int(len(dates) * split_ratio), len(dates) - 1))
        holdout_start = min(split + embargo_sessions, len(dates) - 1)
        in_sample, holdout = dates[:split], dates[holdout_start:]
        walk_forward = {
            "split_ratio": split_ratio,
            "embargo_sessions": holdout_start - split,
            "in_sample": {"sessions": in_sample, "comparison": comparison(run_window(in_sample))},
            "out_of_sample": {"sessions": holdout, "comparison": comparison(run_window(holdout))},
        }
    return {
        "starting_capital": round(float(starting_capital), 2),
        "slippage_rate": float(slippage),
        "sessions": dates,
        "session_count": len(dates),
        "instruments": sorted(sessions),
        "sessions_by_symbol": {symbol: sorted(days) for symbol, days in sessions.items()},
        "strategies": reports,
        "comparison": comparison(reports),
        "walk_forward": walk_forward,
        "validation_summary": build_replay_validation_summary(sessions, dates, walk_forward, slippage),
        "notes": _NOTES,
    }


def run_rolling_walk_forward(
    sessions,
    daily,
    *,
    strategies=None,
    train_sessions: int = 5,
    test_sessions: int = 2,
    embargo_sessions: int = 1,
    step_sessions: int | None = None,
    starting_capital: float = STARTING_CAPITAL,
    slippage: float = SLIPPAGE_RATE,
):
    """Run disjoint rolling walk-forward folds with explicit embargo separation.

    Returns fold ranges, per-fold in-sample and out-of-sample comparison metrics,
    and methodology notes stating clearly that historical simulation provides
    no guarantee of future returns.
    """
    if train_sessions < 1 or test_sessions < 1 or embargo_sessions < 0:
        raise ValueError("invalid rolling walk-forward window sizes")
    step = int(step_sessions) if step_sessions is not None else int(test_sessions)
    if step < 1:
        raise ValueError("step_sessions must be >= 1")
    selected = list(strategies) if strategies else list(STRATEGY_ORDER)
    sessions_clean = {_clean(sym): val for sym, val in sessions.items()}
    daily_clean = {_clean(sym): val for sym, val in daily.items()}
    dates = sorted({d for sym in sessions_clean for d in sessions_clean[sym]})
    min_needed = train_sessions + embargo_sessions + test_sessions
    folds = []
    start = 0
    while start + min_needed <= len(dates):
        train_end = start + train_sessions
        test_start = train_end + embargo_sessions
        test_end = test_start + test_sessions
        train_dates = dates[start:train_end]
        test_dates = dates[test_start:test_end]
        is_reports = {
            name: _run_strategy(name, sessions_clean, {}, train_dates, float(starting_capital), float(slippage))
            for name in selected
        }
        oos_reports = {
            name: _run_strategy(name, sessions_clean, {}, test_dates, float(starting_capital), float(slippage))
            for name in selected
        }
        folds.append({
            "fold_index": len(folds),
            "in_sample_sessions": train_dates,
            "out_of_sample_sessions": test_dates,
            "embargo_sessions": embargo_sessions,
            "disjoint": test_dates[0] > train_dates[-1],
            "in_sample_net_pnl": {k: v["net_pnl"] for k, v in is_reports.items()},
            "out_of_sample_net_pnl": {k: v["net_pnl"] for k, v in oos_reports.items()},
            "out_of_sample_fills": {k: v["fills"] for k, v in oos_reports.items()},
        })
        start += step

    return {
        "fold_count": len(folds),
        "train_sessions": train_sessions,
        "test_sessions": test_sessions,
        "embargo_sessions": embargo_sessions,
        "step_sessions": step,
        "folds": folds,
        "methodology": (
            "Rolling disjoint walk-forward simulation with next-bar-open fills, "
            "statutory costs, and embargo separation. Historical results do not "
            "guarantee future returns."
        ),
    }


def build_market_data(symbols, bars_fetch, daily_fetch, from_date=None, to_date=None):
    """Fetch and shape intraday bars and daily closes for ``run_replay``."""
    sessions, daily = {}, {}
    now = datetime.now(IST)
    latest = now.date() - timedelta(days=now.time() < time(15, 30))
    end = min(date.fromisoformat(to_date), latest) if to_date else latest
    start = date.fromisoformat(from_date) if from_date else end - timedelta(days=59)
    for symbol in symbols:
        clean = _clean(symbol)
        by_day = {}
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=24), end)
            candles = bars_fetch(
                symbol, start=datetime.combine(chunk_start, time(9, 15), IST),
                end=datetime.combine(chunk_end, time(15, 30), IST),
            )
            for candle in candles:
                stamp = candle.timestamp.astimezone(IST)
                day = stamp.date()
                if not candle.is_complete or not chunk_start <= day <= chunk_end:
                    continue
                offset = stamp.hour * 60 + stamp.minute - OPEN_MINUTE
                if not 0 <= offset < SESSION_SLOTS * 5 or offset % 5:
                    continue
                slot = offset // 5
                by_day.setdefault(day.isoformat(), {})[slot] = {
                    "timestamp": stamp.isoformat(), "slot": slot, "open": float(candle.open),
                    "high": float(candle.high), "low": float(candle.low),
                    "close": float(candle.close), "volume": int(candle.volume),
                }
            chunk_start = chunk_end + timedelta(days=1)
        if by_day:
            sessions[clean] = by_day
            daily_candles = daily_fetch(
                symbol, interval="day", start=datetime.combine(start - timedelta(days=120), time.min, IST),
                end=datetime.combine(end, time(23, 59, 59), IST),
            )
            daily[clean] = [
                (candle.timestamp.astimezone(IST).date().isoformat(), float(candle.close), int(candle.volume))
                for candle in daily_candles if candle.is_complete
            ]
    return sessions, daily
