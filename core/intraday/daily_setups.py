"""Daily setup predicates shared by the scanner API and the paper-trial discovery.

Ported from ``trader-scanner/scan.py`` in Indian Day Trader. A setup is a
description of a chart, not an instruction to trade: the paper trial records
these tags in shadow mode and only later asks for intraday confirmation.
"""

from __future__ import annotations

DEFAULT_PRICE_FLOOR = 50.0
DEFAULT_MIN_VOLUME = 100000
MIN_DAILY_BARS = 30
RSI_OVERSOLD = 30.0
BULL_FLAG_RUN_PCT = 0.10
BULL_FLAG_RANGE_PCT = 0.05

SETUPS = [
    ("breakout_20d", "20-day closing-high breakout"),
    ("bull_flag", "bull flag"),
    ("reclaim_ma20", "reclaimed the 20-day average"),
    ("oversold", "oversold (RSI under 30)"),
    ("oversold_bounce", "oversold bounce"),
]
LABEL = dict(SETUPS)


def rsi(closes, n=14):
    """Wilder's RSI on closes."""
    if len(closes) < n + 1:
        return None
    gains = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, len(closes))]
    losses = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, len(closes))]
    avg_gain, avg_loss = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(gains)):
        avg_gain = (avg_gain * (n - 1) + gains[i]) / n
        avg_loss = (avg_loss * (n - 1) + losses[i]) / n
    return 100 - 100 / (1 + avg_gain / avg_loss) if avg_loss else 100.0


def reference_levels(closes, numbers):
    """Reference levels stored on a daily setup record, rounded for storage."""
    return {
        "close": closes[-1],
        "high20": round(numbers["high20"], 4),
        "ma20": round(numbers["ma20"], 4),
        "consolidation_high": round(max(closes[-5:]), 4),
        "consolidation_low": round(min(closes[-5:]), 4),
        "rsi": round(numbers["rsi"], 4) if numbers["rsi"] is not None else None,
        "rsi_prev": round(numbers["rsi_prev"], 4) if numbers["rsi_prev"] is not None else None,
        "run_pct": round(numbers["run_pct"], 4),
        "range5_pct": round(numbers["range5_pct"], 4),
    }


def find_setups(closes):
    """closes (oldest first, >= 30) -> (setup keys, numbers)."""
    c = closes
    last = c[-1]
    hi20 = max(c[-21:-1])
    ma20 = sum(c[-20:]) / 20.0
    ma20_prev = sum(c[-21:-1]) / 20.0
    run = c[-6] / c[-16] - 1 if len(c) >= 16 else 0
    range5 = (max(c[-5:]) - min(c[-5:])) / last if last else 0
    current_rsi = rsi(c)
    previous_rsi = rsi(c[:-1])
    tags = []
    if last > hi20:
        tags.append("breakout_20d")
    if run > BULL_FLAG_RUN_PCT and range5 < BULL_FLAG_RANGE_PCT:
        tags.append("bull_flag")
    if c[-2] < ma20_prev and last > ma20:
        tags.append("reclaim_ma20")
    if current_rsi is not None and current_rsi < RSI_OVERSOLD:
        tags.append("oversold")
    if previous_rsi is not None and previous_rsi < RSI_OVERSOLD and last > c[-2]:
        tags.append("oversold_bounce")
    return tags, {
        "rsi": current_rsi,
        "rsi_prev": previous_rsi,
        "high20": hi20,
        "ma20": ma20,
        "run_pct": run * 100,
        "range5_pct": range5 * 100,
    }
