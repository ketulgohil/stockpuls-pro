"""Runtime regression tests for Task 4: domain caches, conservation mode, and telemetry."""

from __future__ import annotations

import datetime
import logging
import os
from types import SimpleNamespace
import pandas as pd
import pytest

from core.cache import (
    Cache,
    _warning_logged_bytes,
    _warning_logged_queries,
    db_metrics,
    metrics_snapshot,
    record_db_query,
    record_db_result_bytes,
)


class RecordingRedis:
    def __init__(self):
        self.values = {}
        self.ttls = {}
        self._connected = True

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ttl=None, epoch_key=None, is_current=None):
        self.values[key] = value
        self.ttls[key] = ttl
        return True

    async def delete(self, key, epoch_key=None):
        return self.values.pop(key, None) is not None

    async def clear_prefix(self, prefix, epoch_key=None):
        for key in list(self.values):
            if key.startswith(prefix):
                del self.values[key]
        return True

    async def publish_invalidation(self, channel, message):
        return 1

    async def close(self):
        return None


def _fresh_async_cache(namespace="market-data", ttl=30):
    cache = Cache(namespace=namespace, ttl_seconds=ttl)
    backend = RecordingRedis()
    cache._redis = backend
    return cache, backend


@pytest.mark.asyncio
async def test_parameterized_keys_are_namespaced_and_invalidation_is_scoped():
    cache, backend = _fresh_async_cache("scanner", ttl=300)
    await cache.aset("daily:RELIANCE.NS:min_price=100", {"hits": 1})
    await cache.aset("daily:TCS.NS:min_price=100", {"hits": 0})
    assert any(
        "scanner" in key and "RELIANCE.NS" in key and "min_price=100" in key
        for key in backend.values
    )

    await cache.invalidate_async("daily:RELIANCE.NS:min_price=100")
    assert cache._key("daily:RELIANCE.NS:min_price=100") not in backend.values
    assert cache._key("daily:TCS.NS:min_price=100") in backend.values


def test_db_metrics_are_copies_and_counter_helpers_are_separate():
    cache_snapshot, db_snapshot = metrics_snapshot()
    cache_snapshot["hits"] = 999
    db_snapshot["queries"] = 888
    assert metrics_snapshot()[0]["hits"] != 999
    assert metrics_snapshot()[1]["queries"] != 888

    before = dict(db_metrics)
    record_db_query("db_operation", result_bytes=1024)
    assert db_metrics["queries"] == before["queries"] + 1
    assert db_metrics["result_bytes"] == before["result_bytes"] + 1024

    before = dict(db_metrics)
    record_db_result_bytes(2048)
    assert db_metrics["queries"] == before["queries"]
    assert db_metrics["result_bytes"] == before["result_bytes"] + 2048


@pytest.mark.asyncio
async def test_warning_thresholds_log_for_query_and_result_bytes(monkeypatch, caplog):
    monkeypatch.setenv("CACHE_QUERY_WARNING_THRESHOLD", "1")
    monkeypatch.setenv("CACHE_RESULT_BYTES_WARNING_THRESHOLD", "50")
    _warning_logged_queries.clear()
    _warning_logged_bytes.clear()
    caplog.set_level(logging.WARNING, logger="core.cache")
    try:
        record_db_query("warn_query", result_bytes=1)
        record_db_query("warn_query_2", result_bytes=60)
        messages = [record.getMessage().lower() for record in caplog.records]
        assert any("query count threshold exceeded" in message for message in messages)
        assert any("result bytes threshold exceeded" in message for message in messages)
    finally:
        _warning_logged_queries.clear()
        _warning_logged_bytes.clear()


@pytest.mark.asyncio
async def test_conservation_mode_extends_ttl_and_never_disables_cache_by_default(monkeypatch):
    monkeypatch.delenv("CACHE_CONSERVATION_MODE", raising=False)
    cache, backend = _fresh_async_cache("market-overview", ttl=30)
    await cache.aset("indices", {"ok": True})
    assert backend.ttls[cache._key("indices")] == 30

    monkeypatch.setenv("CACHE_CONSERVATION_MODE", "true")
    conservation_cache, conservation_backend = _fresh_async_cache("market-overview", ttl=30)
    await conservation_cache.aset("indices", {"ok": True})
    assert conservation_backend.ttls[conservation_cache._key("indices")] > 30


def test_market_overview_cached_by_default_and_conservation_keeps_caching(monkeypatch):
    import core.cache as cache_module
    from api import market

    monkeypatch.delenv("CACHE_CONSERVATION_MODE", raising=False)
    monkeypatch.setattr(cache_module, "REDIS_URL", None)
    market._overview_cache = Cache(ttl_seconds=30, namespace="market-overview")
    calls = []

    def fake_indices(symbols):
        calls.append(tuple(symbols))
        return {
            symbol: {
                "price": 100.0, "change": 1.0, "changePercent": 1.0,
                "dayHigh": 101.0, "dayLow": 99.0, "previousClose": 99.0,
            }
            for symbol in symbols
        }

    monkeypatch.setattr(market.upstox_data, "get_market_indices", fake_indices)
    first = market.market_overview()
    second = market.market_overview()
    assert first == second
    assert len(calls) == 1

    monkeypatch.setenv("CACHE_CONSERVATION_MODE", "true")
    third = market.market_overview()
    assert third == first
    assert len(calls) == 1


def test_market_quotes_remains_uncached(monkeypatch):
    import core.cache as cache_module
    from api import market

    monkeypatch.setattr(cache_module, "REDIS_URL", None)
    calls = []

    def fake_quotes(symbols):
        calls.append(tuple(symbols))
        return {symbol: {"price": 100.0, "change": 1.0, "changePercent": 1.0} for symbol in symbols}

    monkeypatch.setattr(market.upstox_data, "get_quotes", fake_quotes)
    assert market.market_quotes("TCS.NS") == market.market_quotes("TCS.NS")
    assert len(calls) == 2


def _fake_daily_frame():
    dates = pd.date_range("2026-01-01", periods=30, freq="D")
    rows = []
    for index in range(30):
        close = 100.0 + index
        rows.append({"Date": dates[index], "Open": close - 1, "High": close + 1,
                     "Low": close - 2, "Close": close, "Volume": 100000 + index})
    return pd.DataFrame(rows).set_index("Date")


def test_scanner_daily_persists_scan_result_on_cache_miss(monkeypatch):
    import core.cache as cache_module
    from api import scanner
    from core import state_store

    monkeypatch.setattr(cache_module, "REDIS_URL", None)
    monkeypatch.setattr(scanner, "_daily_scan_cache", Cache(ttl_seconds=300, namespace="scanner-daily"))
    monkeypatch.setattr(scanner, "ALL_SYMBOLS", ["TCS.NS"])
    monkeypatch.setattr(scanner, "get_default_calendar", lambda: SimpleNamespace(is_trading_day=lambda day: True))
    monkeypatch.setattr(scanner.upstox_data, "get_stock_data", lambda *args, **kwargs: _fake_daily_frame())
    monkeypatch.setattr(scanner.upstox_data, "get_quote", lambda symbol: {"price": 130.0, "volume": 200000})
    monkeypatch.setattr(scanner, "find_setups", lambda closes: (["breakout_20d"], {"rsi": 55.0, "high20": 130.0, "ma20": 120.0}))
    saved = []
    monkeypatch.setattr(state_store, "save_state", lambda key, doc, **kwargs: saved.append((key, doc)))

    request = scanner.DailyScanRequest(symbols=["TCS.NS"], min_price=1, min_volume=0)
    first = scanner.scanner_daily(request, auth=True)
    assert first["mode"] == "daily"
    assert len(saved) == 1
    assert saved[0][0] == "scanner_scans"
    assert saved[0][1]["mode"] == "daily"

    second = scanner.scanner_daily(request, auth=True)
    assert second == first
    assert len(saved) == 1, "cache hit should not persist a duplicate scan"


def test_scanner_orb_persists_scan_result_on_cache_miss(monkeypatch):
    import core.cache as cache_module
    from api import scanner
    from core import state_store

    monkeypatch.setattr(cache_module, "REDIS_URL", None)
    monkeypatch.setattr(scanner, "_orb_scan_cache", Cache(ttl_seconds=60, namespace="scanner-orb"))
    monkeypatch.setattr(scanner, "ALL_SYMBOLS", ["TCS.NS"])
    monkeypatch.setattr(scanner, "get_default_calendar", lambda: SimpleNamespace(is_trading_day=lambda day: True))

    class FixedDateTime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 31, 10, 30, tzinfo=tz)

    monkeypatch.setattr(
        scanner, "datetime",
        SimpleNamespace(datetime=FixedDateTime, time=datetime.time, timedelta=datetime.timedelta),
    )
    monkeypatch.setattr(scanner.upstox_data, "get_stock_data", lambda *args, **kwargs: pd.DataFrame())
    saved = []
    monkeypatch.setattr(state_store, "save_state", lambda key, doc, **kwargs: saved.append((key, doc)))

    request = scanner.OrbScanRequest(symbols=["TCS.NS"], max_confirm=1)
    first = scanner.scanner_orb(request, auth=True)
    assert first["mode"] == "orb"
    assert len(saved) == 1 and saved[0][1]["mode"] == "orb"

    second = scanner.scanner_orb(request, auth=True)
    assert second == first
    assert len(saved) == 1


def test_external_market_and_indicator_computation_do_not_bump_db_metrics(monkeypatch):
    import core.cache as cache_module
    from api import dashboard, market
    from core import backtest
    from core.indicators import compute_indicator_snapshot

    monkeypatch.setattr(cache_module, "REDIS_URL", None)
    before_cache, before_db = metrics_snapshot()

    candles = [
        {"time": f"2026-01-{day:02d}T09:15:00+05:30", "open": 100 + day, "high": 102 + day,
         "low": 99 + day, "close": 101 + day, "volume": 1000}
        for day in range(1, 25)
    ]
    assert compute_indicator_snapshot(candles)["bar_count"] == 24
    assert compute_indicator_snapshot(candles)["valid"] is True

    frame = pd.DataFrame({"Close": [100.0, 101.0]}, index=pd.to_datetime(["2026-01-01", "2026-01-02"]))
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: frame)
    monkeypatch.setattr(backtest, "last_completed_session", lambda now: datetime.date(2026, 1, 2))
    backtest._completed_prices("TCS.NS", "1mo")

    market._overview_cache = Cache(ttl_seconds=30, namespace="market-overview")
    monkeypatch.setattr(market.upstox_data, "get_market_indices", lambda symbols: {
        symbol: {"price": 100.0, "change": 1.0, "changePercent": 1.0} for symbol in symbols
    })
    market.market_overview()

    dashboard._macro_cache = Cache(ttl_seconds=30, namespace="dashboard-macro")
    monkeypatch.setattr(dashboard._aggregator, "get_macro_overview", lambda: {"indices": {}, "breadth": {}, "session": {}})
    dashboard.dashboard_macro()

    _, after_db = metrics_snapshot()
    assert after_db["queries"] == before_db["queries"]
    assert after_db["result_bytes"] == before_db["result_bytes"]


@pytest.mark.asyncio
async def test_metrics_endpoint_remains_accurate_for_real_queries():
    from main import metrics

    before_cache, before_db = metrics_snapshot()
    record_db_query("explicit_real_db_query", result_bytes=17)
    body = (await metrics()).body.decode()
    assert f"db_queries_total {before_db['queries'] + 1}\n" in body
    assert f"db_result_bytes_total {before_db['result_bytes'] + 17}\n" in body
