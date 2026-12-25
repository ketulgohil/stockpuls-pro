"""Tests for SP-06 unified market data contracts, freshness, dedup, and no-Yahoo rule."""

from datetime import datetime, timedelta

import pytest

from core.trader_core.calendar import IST
from core.trader_core.contracts import (
    MarketDataValidationError,
    classify_freshness,
    normalize_quote_dict,
    normalize_symbol,
    validate_bar_sequence,
)
from core.trader_core.providers.base import ProviderPolicyError
from core.upstox.stream import UpstoxMarketEngine


def test_normalize_symbol_and_no_yahoo_policy():
    assert normalize_symbol("reliance.ns") == "RELIANCE"
    assert normalize_symbol(" TCS.BO ") == "TCS"
    with pytest.raises(MarketDataValidationError):
        normalize_symbol("   ")

    now = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    with pytest.raises(ProviderPolicyError, match="Yahoo Finance"):
        normalize_quote_dict("RELIANCE", {"last_price": 2500.0}, provider="yahoo", now=now)


def test_classify_freshness_states():
    now = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    assert classify_freshness(now - timedelta(seconds=10), now, market_open=True) == "live"
    assert classify_freshness(now - timedelta(seconds=180), now, market_open=True) == "delayed"
    assert classify_freshness(now - timedelta(seconds=600), now, market_open=True) == "stale"
    assert classify_freshness(now - timedelta(seconds=10), now, market_open=True, is_partial=True) == "partial"
    assert classify_freshness(now - timedelta(seconds=10), now, market_open=False) == "closed"
    assert classify_freshness(None, now, market_open=True) == "unavailable"


def test_validate_bar_sequence_rejects_future_stale_duplicate_and_out_of_order():
    base = datetime(2026, 12, 23, 9, 15, tzinfo=IST)
    now = base + timedelta(minutes=20)
    bars = [
        {"timestamp": (base + timedelta(minutes=5)).isoformat(), "open": 100, "high": 102, "low": 99, "close": 101, "volume": 10},
        {"timestamp": (base + timedelta(minutes=5)).isoformat(), "open": 100, "high": 102, "low": 99, "close": 101, "volume": 10},  # dup
        {"timestamp": base.isoformat(), "open": 100, "high": 102, "low": 99, "close": 101, "volume": 10},  # out of order
        {"timestamp": (now + timedelta(minutes=10)).isoformat(), "open": 100, "high": 102, "low": 99, "close": 101, "volume": 10},  # future
        {"timestamp": (base + timedelta(minutes=10)).isoformat(), "open": 100, "high": 90, "low": 99, "close": 95, "volume": 10},  # bad OHLC
        {"timestamp": (base + timedelta(minutes=15)).isoformat(), "open": 101, "high": 103, "low": 100, "close": 102, "volume": 20},  # valid
    ]
    accepted, rejected = validate_bar_sequence(bars, now=now)
    assert len(accepted) == 2
    assert set(rejected) == {"duplicate_bar", "out_of_order_bar", "future_bar", "invalid_ohlc_bounds"}

    # Stale filter
    accepted_stale, rejected_stale = validate_bar_sequence(bars[:1], now=now, max_stale_age_seconds=300)
    assert accepted_stale == []
    assert rejected_stale == ["stale_bar"]


def test_upstox_stream_rejects_out_of_order_and_exposes_normalized_quotes():
    engine = UpstoxMarketEngine()
    t1 = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    t2 = datetime(2026, 12, 23, 10, 10, tzinfo=IST)
    t_old = datetime(2026, 12, 23, 9, 45, tzinfo=IST)

    engine.record_tick("RELIANCE.NS", 2500.0, 100, t1, cumulative_volume=100)
    engine.record_tick("RELIANCE.NS", 2510.0, 50, t2, cumulative_volume=150)
    engine.record_tick("RELIANCE.NS", 2400.0, 999, t_old, cumulative_volume=999)

    candles = engine.get_5m_candles("RELIANCE")
    assert len(candles) == 2
    assert candles[0]["timestamp"] == t1.isoformat()
    assert candles[1]["timestamp"] == t2.isoformat()

    norm = engine.get_normalized_quotes(now=t2 + timedelta(seconds=10), market_open=True)
    assert "RELIANCE" in norm
    assert norm["RELIANCE"]["symbol"] == "RELIANCE"
    assert norm["RELIANCE"]["provider"] == "upstox"
    assert norm["RELIANCE"]["freshness"] == "live"
    assert norm["RELIANCE"]["exchange_timestamp"] is not None
    assert norm["RELIANCE"]["received_timestamp"] is not None


def test_upstox_stream_rejects_same_bucket_out_of_order_and_duplicate_ticks():
    engine = UpstoxMarketEngine()
    t1 = datetime(2026, 12, 23, 10, 2, 0, tzinfo=IST)
    t_dup = datetime(2026, 12, 23, 10, 2, 0, tzinfo=IST)
    t_earlier_same_bucket = datetime(2026, 12, 23, 10, 1, 0, tzinfo=IST)

    engine.record_tick("TCS", 4000.0, 100, t1, cumulative_volume=100)
    engine.record_tick("TCS", 3900.0, 500, t_dup, cumulative_volume=600)
    engine.record_tick("TCS", 3800.0, 500, t_earlier_same_bucket, cumulative_volume=1100)

    candles = engine.get_5m_candles("TCS")
    assert len(candles) == 1
    assert candles[0]["close"] == 4000.0
    assert candles[0]["volume"] == 100
    assert engine.get_latest_quotes()["TCS"]["last_price"] == 4000.0
