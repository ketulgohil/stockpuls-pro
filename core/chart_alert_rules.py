"""Condition evaluation for rules created by the chart workspace."""

import math

PRICE_TRANSITIONS = {"cross_above", "cross_below", "enter_range", "leave_range"}
INDICATOR_TRANSITIONS = {"rsi_above", "rsi_below", "ma_cross_above", "ma_cross_below"}
CHART_RULE_TYPES = PRICE_TRANSITIONS | INDICATOR_TRANSITIONS


def transition(kind, previous, current, threshold, upper=None):
    if previous is None or not math.isfinite(current) or not math.isfinite(previous):
        return False
    if kind in {"cross_above", "rsi_above", "ma_cross_above"}:
        return previous < threshold <= current
    if kind in {"cross_below", "rsi_below", "ma_cross_below"}:
        return previous > threshold >= current
    inside = threshold <= current <= upper
    was_inside = threshold <= previous <= upper
    return (inside and not was_inside) if kind == "enter_range" else (was_inside and not inside)


def indicator_sample(df, kind, period=14, slow_period=21):
    if df is None or df.empty:
        return None
    close = df["Close"].astype(float)
    if kind.startswith("rsi_"):
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
        if not math.isfinite(gain.iloc[-1]) or not math.isfinite(loss.iloc[-1]):
            return None
        if not loss.iloc[-1]:
            return 100.0 if gain.iloc[-1] else 50.0
        return float(100 - 100 / (1 + gain.iloc[-1] / loss.iloc[-1]))
    if len(close) < slow_period:
        return None
    return float(close.rolling(period).mean().iloc[-1] - close.rolling(slow_period).mean().iloc[-1])
