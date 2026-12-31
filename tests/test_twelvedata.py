"""Unit tests for Twelve Data XAU/USD spot gold integration."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from core import twelvedata


def test_symbol_normalization():
    assert twelvedata.normalize_symbol("XAUUSD") == "XAU/USD"
    assert twelvedata.normalize_symbol("xau/usd") == "XAU/USD"
    assert twelvedata.normalize_symbol("XAU") == "XAU/USD"
    assert twelvedata.normalize_symbol("goldusd") == "XAU/USD"
    assert twelvedata.normalize_symbol("RELIANCE") is None
    assert twelvedata.is_twelvedata_symbol("XAUUSD") is True
    assert twelvedata.is_twelvedata_symbol("TCS") is False


def test_search_symbol():
    assert twelvedata.search_symbol("xau")[0]["symbol"] == "XAUUSD"
    assert twelvedata.search_symbol("gold")[0]["exchange"] == "SPOT"
    assert twelvedata.search_symbol("reliance") == []


def test_missing_api_key_raises_503(monkeypatch):
    monkeypatch.delenv("TWELVEDATA_API_KEY", raising=False)
    twelvedata._CANDLE_CACHE.clear()
    with pytest.raises(twelvedata.TwelveDataError) as exc_info:
        twelvedata.get_candles("XAUUSD", resolution="5m", limit=5)
    assert exc_info.value.status_code == 503
    assert twelvedata.get_spot_price("XAUUSD") is None


def test_get_candles_and_caching(monkeypatch):
    monkeypatch.setenv("TWELVEDATA_API_KEY", "test-key")
    twelvedata._CANDLE_CACHE.clear()

    fake_payload = {
        "status": "ok",
        "values": [
            {
                "datetime": "2026-12-29 10:00:00",
                "open": "3610.5",
                "high": "3615.0",
                "low": "3609.0",
                "close": "3614.25",
                "volume": "0",
            },
            {
                "datetime": "2026-12-29 10:05:00",
                "open": "3614.25",
                "high": "3618.0",
                "low": "3613.0",
                "close": "3617.5",
            },
        ],
    }

    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    with patch("core.twelvedata._get_json", return_value=fake_payload) as mock_get:
        first = twelvedata.get_candles(
            "XAUUSD", resolution="5m", start=now - timedelta(hours=3), end=now, limit=10
        )
        second = twelvedata.get_candles(
            "XAUUSD", resolution="5m", start=now - timedelta(hours=3), end=now, limit=10
        )

    assert mock_get.call_count == 1
    assert first["symbol"] == "XAUUSD"
    assert first["exchange"] == "SPOT"
    assert first["timezone"] == "Asia/Kolkata"
    assert len(first["candles"]) == 2
    assert first["candles"][0]["open"] == 3610.5
    assert first["candles"][1]["close"] == 3617.5
    assert second == first


def test_chart_history_routes_xauusd(monkeypatch):
    from api.chart_history import chart_history

    monkeypatch.setenv("TWELVEDATA_API_KEY", "test-key")
    twelvedata._CANDLE_CACHE.clear()
    now = datetime.now(timezone.utc)
    fake_res = {
        "symbol": "XAUUSD",
        "exchange": "SPOT",
        "resolution": "15m",
        "timezone": "Asia/Kolkata",
        "data_as_of": now.isoformat(),
        "next_to": None,
        "candles": [],
    }
    with patch("core.twelvedata.get_candles", return_value=fake_res) as mock_candles:
        res = chart_history("XAUUSD", "15m", now - timedelta(days=1), now, 100)
    assert res["exchange"] == "SPOT"
    mock_candles.assert_called_once()
