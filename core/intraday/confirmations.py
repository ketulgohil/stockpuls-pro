"""Intraday confirmation adapters for shadow daily setups.

A daily tag is a watchlist entry, not an order. Each adapter here takes the
daily discovery record and the latest completed five-minute bar and decides
whether the setup confirmed. A confirmation carries the strategy version, the
signal-bar time, the entry level, a proposed stop and target, and the evidence
that produced the decision so a paper fill can be traced back to it.

Rules are intentionally simple and explicit; they are the baseline the replay
step will compare against:

* ``breakout_20d``   close above the previous 20-session closing high.
* ``reclaim_ma20``   close above the recorded 20-day average.
* ``bull_flag``      close above the five-session consolidation high.
* ``oversold_bounce`` close above the bounce session's close.

The stop sits below the entry at the confirmation level or the signal-bar low
(whichever is tighter), except for the bull flag, which uses the flag low. The
target is a fixed 2R from the entry. ``oversold`` on its own never trades.
"""

from __future__ import annotations

import math

CONFIRMATION_VERSION = "intraday-confirm-v1"
REWARD_RISK = 2.0


def _clean(symbol):
    return str(symbol).upper().replace(".NS", "").replace(".BO", "").strip()


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class ConfirmationAdapter:
    """Base adapter; subclasses define the confirmation level and stop."""

    tag = ""
    label = ""

    @property
    def strategy_version(self):
        return "%s:%s" % (self.tag, CONFIRMATION_VERSION)

    def confirmation_level(self, levels):
        raise NotImplementedError

    def stop_level(self, levels, bar_low, level):
        return max(level, bar_low)

    def confirm(self, record, bar):
        levels = record.get("reference_levels") or {}
        level = _number(self.confirmation_level(levels))
        close = _number(bar.get("close"))
        bar_low = _number(bar.get("low"))
        if level is None or level <= 0 or close is None or bar_low is None:
            return None
        if close <= level:
            return None
        stop = _number(self.stop_level(levels, bar_low, level))
        if stop is None or not 0 < stop < close:
            return None
        target = close + REWARD_RISK * (close - stop)
        return {
            "symbol": _clean(record.get("symbol") or ""),
            "strategy": self.tag,
            "strategy_version": self.strategy_version,
            "source": self.label,
            "bar_time": bar.get("timestamp"),
            "entry_price": close,
            "stop_loss": stop,
            "target_1": target,
            "level": level,
            "evidence": {
                "daily_session": record.get("session_date"),
                "daily_tags": list(record.get("setup_tags") or []),
                "reference_levels": levels,
                "bar": {key: bar.get(key) for key in ("timestamp", "open", "high", "low", "close", "volume")},
                "conditions": {
                    "bar_close": close,
                    "confirmation_level": level,
                    "close_above_level": True,
                    "stop_below_entry": True,
                    "reward_risk": REWARD_RISK,
                },
            },
        }


class Breakout20dConfirmation(ConfirmationAdapter):
    tag = "breakout_20d"
    label = "20-session breakout"

    def confirmation_level(self, levels):
        return levels.get("high20")


class ReclaimMa20Confirmation(ConfirmationAdapter):
    tag = "reclaim_ma20"
    label = "MA20 reclaim"

    def confirmation_level(self, levels):
        return levels.get("ma20")


class BullFlagConfirmation(ConfirmationAdapter):
    tag = "bull_flag"
    label = "Bull flag"

    def confirmation_level(self, levels):
        return levels.get("consolidation_high")

    def stop_level(self, levels, bar_low, level):
        flag_low = _number(levels.get("consolidation_low"))
        return min(bar_low, flag_low) if flag_low is not None else bar_low


class OversoldBounceConfirmation(ConfirmationAdapter):
    tag = "oversold_bounce"
    label = "Oversold bounce"

    def confirmation_level(self, levels):
        return levels.get("close")


ADAPTERS = (
    Breakout20dConfirmation(),
    ReclaimMa20Confirmation(),
    BullFlagConfirmation(),
    OversoldBounceConfirmation(),
)
WATCH_ONLY_TAG = "oversold"


def eligible_adapters(record):
    """Adapters whose tag is present on the daily record."""
    tags = set(record.get("setup_tags") or [])
    return [adapter for adapter in ADAPTERS if adapter.tag in tags]


def is_watch_only(record):
    """True when the only tag is ``oversold``; such candidates never trade."""
    return set(record.get("setup_tags") or []) == {WATCH_ONLY_TAG}


def confirm(record, bar):
    """Return one confirmation signal per eligible tag, or an empty list."""
    signals = []
    for adapter in eligible_adapters(record):
        signal = adapter.confirm(record, bar)
        if signal:
            signals.append(signal)
    return signals
