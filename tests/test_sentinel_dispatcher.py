"""Tests for concise Sentinel Telegram formatting and market-hours gating."""

from datetime import datetime

from core.sentinel.dispatcher import format_sentinel_telegram
from core.sentinel.engine import SentinelEngine
from core.sentinel.types import BullBearReview, SentinelAlert
from core.trader_core.calendar import IST


def _alert(**overrides):
    review = overrides.pop(
        "analysis",
        BullBearReview(
            bull_case="Volume surge *with* _strong_ breakout " + ("momentum " * 25),
            bear_case="No bearish evidence available",
            consensus_bias="MODERATE_BULLISH",
            confidence_score=68,
            target_resistance=None,
            invalidation_level=None,
        ),
    )
    defaults = dict(
        id="a1",
        symbol="RELIANCE.NS",
        title="RELIANCE: Unusual volume spike 3.2x",
        summary="4 desk findings. Unusual volume spike 3.2x",
        severity="HIGH",
        analysis=review,
        created_at="2026-12-24T10:00:00+05:30",
        data_as_of="2026-12-24",
        market_data_session="2026-12-24",
    )
    defaults.update(overrides)
    return SentinelAlert(**defaults)


def test_format_sentinel_telegram_is_concise_and_hides_na_levels():
    msg = format_sentinel_telegram(_alert())
    assert "*RELIANCE* · HIGH" in msg
    assert "RELIANCE: RELIANCE:" not in msg
    assert "N/A" not in msg
    assert "Target:" not in msg
    assert "No bearish evidence available" not in msg
    assert "2026-12-24 session" in msg
    assert "heuristic" in msg
    assert "Research only" in msg
    assert "…" in msg  # long bull case truncated
    assert "with strong" in msg  # markdown chars stripped from dynamic text


def test_format_sentinel_telegram_shows_target_and_sl_when_present():
    review = BullBearReview(
        bull_case="Breakout",
        bear_case="Overhead resistance",
        consensus_bias="STRONG_BULLISH",
        confidence_score=80,
        target_resistance=2600.0,
        invalidation_level=2450.0,
    )
    msg = format_sentinel_telegram(_alert(severity="CRITICAL", analysis=review))
    assert "🎯 Target: ₹2,600.00" in msg
    assert "🛑 SL: ₹2,450.00" in msg
    assert "🐻 *Bear:*" in msg


def test_sentinel_engine_is_market_open_blocks_holidays_and_after_hours():
    engine = SentinelEngine()
    # Christmas holiday (2026-12-25) -> closed
    assert engine.is_market_open(datetime(2026, 12, 25, 11, 0, tzinfo=IST)) is False
    # After market close on a trading weekday (2026-12-24 16:00 IST) -> closed
    assert engine.is_market_open(datetime(2026, 12, 24, 16, 0, tzinfo=IST)) is False
    # Regular trading hours on a trading weekday (2026-12-24 11:00 IST) -> open
    assert engine.is_market_open(datetime(2026, 12, 24, 11, 0, tzinfo=IST)) is True
