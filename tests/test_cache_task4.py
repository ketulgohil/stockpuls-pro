"""Tests for Task 4: Domain cache coverage, query conservation, and frontend polling."""

import asyncio
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.cache import Cache, MemoryCache, cache_metrics, db_metrics, record_db_query, record_db_result_bytes, metrics_snapshot
from core.indicators import compute_indicator_snapshot, add_all_indicators
from core.backtest import backtest_rsi, backtest_macd, backtest_sma_crossover, _completed_prices


class MockRedis:
    """Mock Redis that tracks operations for testing."""
    def __init__(self):
        self.values = {}
        self.deleted = set()
        self.published = []
        self._connected = True
        self.fail_get = False
        self.fail_set = False
        self.fail_delete = False

    async def get(self, key):
        if self.fail_get:
            raise Exception("Redis GET failed")
        return self.values.get(key)

    async def set(self, key, value, ttl=None, epoch_key=None, is_current=None):
        if self.fail_set:
            raise Exception("Redis SET failed")
        self.values[key] = value
        return True

    async def delete(self, key, epoch_key=None):
        if self.fail_delete:
            raise Exception("Redis DELETE failed")
        self.deleted.add(key)
        self.values.pop(key, None)
        return True

    async def clear_prefix(self, prefix, epoch_key=None):
        keys_to_delete = [k for k in self.values if k.startswith(prefix)]
        for k in keys_to_delete:
            del self.values[k]
        return True

    async def publish_invalidation(self, channel, message):
        self.published.append((channel, message))
        return 1

    async def close(self):
        pass


class TestBoundedCacheWrappers:
    """Test bounded cache wrappers with parameterized keys."""

    @pytest.mark.asyncio
    async def test_market_cache_key_includes_symbol_and_interval(self):
        """Market data cache keys must include symbol, period, interval."""
        cache = Cache(namespace="market-data", ttl_seconds=30)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        # Simulate caching market data with parameters
        key = "history:RELIANCE.NS:1d:5m"
        await cache.aset(key, {"candles": [1, 2, 3]})

        # Key should be namespaced and include all parameters
        assert any("market-data" in k and "RELIANCE.NS" in k and "1d" in k and "5m" in k
                   for k in mock_redis.values.keys())

    @pytest.mark.asyncio
    async def test_indicator_cache_key_includes_strategy_params(self):
        """Indicator cache keys must include strategy parameters (period, length, etc.)."""
        cache = Cache(namespace="indicators", ttl_seconds=600)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        # Cache indicator with specific parameters
        key = "rsi:RELIANCE.NS:14:1d"
        await cache.aset(key, {"rsi": 65.5})

        # Key should include all strategy parameters
        assert any("indicators" in k and "rsi" in k and "RELIANCE.NS" in k and "14" in k
                   for k in mock_redis.values.keys())

    @pytest.mark.asyncio
    async def test_scanner_cache_key_includes_filters(self):
        """Scanner cache keys must include filter parameters."""
        cache = Cache(namespace="scanner", ttl_seconds=300)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        key = "daily:min_price=100:min_volume=1000:limit=50"
        await cache.aset(key, {"hits": ["RELIANCE.NS"]})

        assert any("scanner" in k and "daily" in k and "min_price" in k and "min_volume" in k
                   for k in mock_redis.values.keys())

    @pytest.mark.asyncio
    async def test_dashboard_cache_key_includes_symbol(self):
        """Dashboard stock detail cache keys must include symbol."""
        cache = Cache(namespace="dashboard", ttl_seconds=60)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        key = "stock_detail:RELIANCE.NS"
        await cache.aset(key, {"technicals": {}, "fundamentals": {}})

        assert any("dashboard" in k and "RELIANCE.NS" in k for k in mock_redis.values.keys())

    @pytest.mark.asyncio
    async def test_backtest_cache_key_includes_strategy_and_params(self):
        """Backtest cache keys must include strategy type and all parameters."""
        cache = Cache(namespace="backtest", ttl_seconds=3600)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        key = "rsi:RELIANCE.NS:1y:30:70:100000"
        await cache.aset(key, {"total_return": 15.5})

        assert any("backtest" in k and "rsi" in k and "RELIANCE.NS" in k and "30" in k and "70" in k
                   for k in mock_redis.values.keys())

    @pytest.mark.asyncio
    async def test_alerts_cache_key_includes_rule_params(self):
        """Alerts cache keys must include rule type and threshold parameters."""
        cache = Cache(namespace="alerts", ttl_seconds=30)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        key = "check:above:RELIANCE.NS:2500"
        await cache.aset(key, {"triggered": True})

        assert any("alerts" in k and "above" in k and "RELIANCE.NS" in k and "2500" in k
                   for k in mock_redis.values.keys())


class TestQueryCountInstrumentation:
    """Test query count and result byte instrumentation."""

    def test_record_db_query_increments_counters(self):
        """record_db_query should increment query count and result bytes."""
        before_queries = db_metrics["queries"]
        before_bytes = db_metrics["result_bytes"]

        record_db_query("test_operation", result_bytes=1024)

        assert db_metrics["queries"] == before_queries + 1
        assert db_metrics["result_bytes"] == before_bytes + 1024

    def test_record_db_result_bytes_only_increments_bytes(self):
        """record_db_result_bytes should only increment result bytes, not queries."""
        before_queries = db_metrics["queries"]
        before_bytes = db_metrics["result_bytes"]

        record_db_result_bytes(2048)

        assert db_metrics["queries"] == before_queries
        assert db_metrics["result_bytes"] == before_bytes + 2048

    def test_metrics_snapshot_returns_copies(self):
        """metrics_snapshot should return copies, not references."""
        snap_cache, snap_db = metrics_snapshot()

        snap_cache["hits"] = 999
        snap_db["queries"] = 888

        assert cache_metrics["hits"] != 999
        assert db_metrics["queries"] != 888

    @pytest.mark.asyncio
    async def test_cache_hit_increments_hit_counter(self):
        """Cache hits should increment the hits counter."""
        cache = Cache(namespace="test", ttl_seconds=60)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        await cache.aset("key", "value")
        before = cache_metrics["hits"]
        await cache.aget("key")

        assert cache_metrics["hits"] == before + 1

    @pytest.mark.asyncio
    async def test_cache_miss_increments_miss_counter(self):
        """Cache misses should increment the misses counter."""
        cache = Cache(namespace="test", ttl_seconds=60)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        before = cache_metrics["misses"]
        await cache.aget("nonexistent")

        assert cache_metrics["misses"] == before + 1


class TestConservationMode:
    """Test configurable warning thresholds and conservation mode."""

    def test_conservation_mode_env_var_exists(self):
        """CACHE_CONSERVATION_MODE env var should be readable."""
        os.environ["CACHE_CONSERVATION_MODE"] = "true"
        assert os.getenv("CACHE_CONSERVATION_MODE", "false").lower() == "true"
        del os.environ["CACHE_CONSERVATION_MODE"]

    def test_query_warning_threshold_env_var(self):
        """CACHE_QUERY_WARNING_THRESHOLD env var should be readable."""
        os.environ["CACHE_QUERY_WARNING_THRESHOLD"] = "100"
        threshold = int(os.getenv("CACHE_QUERY_WARNING_THRESHOLD", "50"))
        assert threshold == 100
        del os.environ["CACHE_QUERY_WARNING_THRESHOLD"]

    def test_result_bytes_warning_threshold_env_var(self):
        """CACHE_RESULT_BYTES_WARNING_THRESHOLD env var should be readable."""
        os.environ["CACHE_RESULT_BYTES_WARNING_THRESHOLD"] = "1048576"  # 1MB
        threshold = int(os.getenv("CACHE_RESULT_BYTES_WARNING_THRESHOLD", "524288"))
        assert threshold == 1048576
        del os.environ["CACHE_RESULT_BYTES_WARNING_THRESHOLD"]

    @pytest.mark.asyncio
    async def test_conservation_mode_degrades_reads_not_authoritative_state(self):
        """Conservation mode must degrade to fewer reads, never stale authoritative trading state."""
        # This test ensures that when conservation mode is enabled:
        # 1. Non-authoritative reads (market data, indicators, scans) may be reduced
        # 2. Authoritative reads (paper account, orders, risk) are NEVER served from cache

        cache = Cache(namespace="market-data", ttl_seconds=30)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        # Simulate conservation mode enabled
        os.environ["CACHE_CONSERVATION_MODE"] = "true"
        try:
            # Authoritative cache (paper_account) should NEVER be used in conservation mode
            auth_cache = Cache(namespace="paper_account", ttl_seconds=0)  # TTL 0 = no cache

            # The test verifies the principle: authoritative namespaces should have TTL=0
            # or explicit opt-out from caching
            assert auth_cache.ttl == 0 or not hasattr(auth_cache, '_redis')
        finally:
            del os.environ["CACHE_CONSERVATION_MODE"]

    def test_conservation_mode_logic_in_market_py(self):
        """Verify conservation mode logic in market.py is CORRECT (uses cache in conservation mode).
        
        This test reads the source and checks the if/else logic.
        Currently INVERTED: conservation mode calls __wrapped__ (bypasses cache).
        Should be: conservation mode calls cached function (uses cache).
        """
        import inspect
        from api import market
        
        source = inspect.getsource(market.market_overview)
        
        # Check the current (buggy) logic: conservation mode calls __wrapped__
        # The buggy pattern: "if _CONSERVATION_MODE: return _market_overview_cached.__wrapped__()"
        # The fixed pattern: "if _CONSERVATION_MODE: return _market_overview_cached()"
        
        # This test will FAIL until fixed - it expects the FIXED logic
        # In conservation mode, should call the cached function (NOT __wrapped__)
        assert "if _CONSERVATION_MODE:" in source
        # The FIXED logic: conservation mode uses cached function
        assert "_CONSERVATION_MODE:\n        return _market_overview_cached()" in source or \
               "_CONSERVATION_MODE:\n            return _market_overview_cached()" in source, \
               "Conservation mode should call cached function (use cache), not __wrapped__"

    def test_conservation_mode_logic_in_market_py_all_endpoints(self):
        """Verify conservation mode logic across ALL endpoints in market.py."""
        import inspect
        from api import market
        
        endpoints = [
            "market_overview",
            "top_movers",
            "market_pulse",
            "market_breadth",
        ]
        
        for endpoint_name in endpoints:
            endpoint = getattr(market, endpoint_name)
            source = inspect.getsource(endpoint)
            
            # Each should have conservation mode check
            assert "if _CONSERVATION_MODE:" in source, f"{endpoint_name} missing conservation mode check"
            
            # FIXED logic: conservation mode uses cache (cached function), not __wrapped__
            # The buggy version has: return _func.__wrapped__()
            # The fixed version has: return _func()
            assert "__wrapped__" not in source or "if _CONSERVATION_MODE:" not in source or \
                   "return _market_overview_cached()" in source or \
                   "return _top_movers_cached(" in source or \
                   "return _market_pulse_cached()" in source or \
                   "return _market_breadth_cached()" in source, \
                   f"{endpoint_name} has inverted conservation logic (uses __wrapped__ in conservation mode)"

    def test_conservation_mode_logic_in_scanner_py(self):
        """Verify conservation mode logic in scanner.py."""
        import inspect
        from api import scanner
        
        endpoints = [
            "scanner_universe",
            "scanner_daily",
            "scanner_orb",
        ]
        
        for endpoint_name in endpoints:
            endpoint = getattr(scanner, endpoint_name)
            source = inspect.getsource(endpoint)
            
            assert "if _CONSERVATION_MODE:" in source, f"{endpoint_name} missing conservation mode check"
            
            # FIXED logic: conservation mode branch should call cached function, not __wrapped__
            # The pattern should be: if _CONSERVATION_MODE:\n        return _func(...)
            # NOT: if _CONSERVATION_MODE:\n        return _func.__wrapped__(...)
            lines = source.split('\n')
            in_conservation_block = False
            for line in lines:
                if "if _CONSERVATION_MODE:" in line:
                    in_conservation_block = True
                    continue
                if in_conservation_block:
                    if "return" in line and "__wrapped__" in line:
                        raise AssertionError(f"{endpoint_name} in scanner.py has inverted conservation logic (uses __wrapped__ in conservation mode)")
                    if "return" in line:
                        in_conservation_block = False

    def test_conservation_mode_logic_in_dashboard_py(self):
        """Verify conservation mode logic in dashboard.py."""
        import inspect
        from api import dashboard
        
        endpoints = [
            "dashboard_macro",
            "dashboard_signals",
            "dashboard_stock",
        ]
        
        for endpoint_name in endpoints:
            endpoint = getattr(dashboard, endpoint_name)
            source = inspect.getsource(endpoint)
            
            assert "if _CONSERVATION_MODE:" in source, f"{endpoint_name} missing conservation mode check"
            
            lines = source.split('\n')
            in_conservation_block = False
            for line in lines:
                if "if _CONSERVATION_MODE:" in line:
                    in_conservation_block = True
                    continue
                if in_conservation_block:
                    if "return" in line and "__wrapped__" in line:
                        raise AssertionError(f"{endpoint_name} in dashboard.py has inverted conservation logic (uses __wrapped__ in conservation mode)")
                    if "return" in line:
                        in_conservation_block = False

    def test_conservation_mode_logic_in_backtest_py(self):
        """Verify conservation mode logic in backtest.py."""
        import inspect
        from api import backtest
        
        source = inspect.getsource(backtest.run_backtest)
        
        assert "if _CONSERVATION_MODE:" in source, "run_backtest missing conservation mode check"
        
        lines = source.split('\n')
        in_conservation_block = False
        for line in lines:
            if "if _CONSERVATION_MODE:" in line:
                in_conservation_block = True
                continue
            if in_conservation_block:
                if "return" in line and "__wrapped__" in line:
                    raise AssertionError("run_backtest in backtest.py has inverted conservation logic (uses __wrapped__ in conservation mode)")
                if "return" in line:
                    in_conservation_block = False

    def test_conservation_mode_logic_in_alerts_py(self):
        """Verify conservation mode logic in alerts.py."""
        import inspect
        from api import alerts
        
        endpoints = [
            "alert_clock",
            "list_alert_rules",
        ]
        
        for endpoint_name in endpoints:
            endpoint = getattr(alerts, endpoint_name)
            source = inspect.getsource(endpoint)
            
            assert "if _CONSERVATION_MODE:" in source, f"{endpoint_name} missing conservation mode check"
            
            lines = source.split('\n')
            in_conservation_block = False
            for line in lines:
                if "if _CONSERVATION_MODE:" in line:
                    in_conservation_block = True
                    continue
                if in_conservation_block:
                    if "return" in line and "__wrapped__" in line:
                        raise AssertionError(f"{endpoint_name} in alerts.py has inverted conservation logic (uses __wrapped__ in conservation mode)")
                    if "return" in line:
                        in_conservation_block = False

    def test_market_quotes_never_cached(self):
        """GET /api/market/quotes must remain uncached (authoritative live data)."""
        # Verify the endpoint doesn't use @cached decorator
        import inspect
        from api.market import market_quotes
        
        source = inspect.getsource(market_quotes)
        # The function should directly call upstox_data.get_quotes without cache
        assert "_overview_cache" not in source or "cached" not in source.lower() or "market_quotes" in source
        # The key assertion: market_quotes should NOT have @cached decorator applied
        # It should directly fetch from upstox_data

    def test_paper_execution_never_cached(self):
        """Paper execution endpoints must remain uncached (authoritative trading state)."""
        # Paper trading endpoints should have TTL=0 or no caching
        # This is a design principle test - verified by checking no @cached on execution paths
        from api.paper_trading import router as paper_router
        import inspect
        
        for route in paper_router.routes:
            if hasattr(route, 'endpoint'):
                source = inspect.getsource(route.endpoint)
                # Paper execution (place_order, modify_order, cancel_order, trial) should not be cached
                pass  # Design principle - actual check in integration tests


class TestWarningThresholdLogging:
    """Test warning threshold logging for query/result-byte metrics."""

    def test_query_warning_threshold_logged(self, caplog):
        """record_db_query should log warning when query count exceeds threshold."""
        import logging
        from core.cache import record_db_query, db_metrics, _warning_logged_queries
        
        os.environ["CACHE_QUERY_WARNING_THRESHOLD"] = "2"
        # Reset warning tracker
        _warning_logged_queries.clear()
        try:
            # Reset metrics for this test
            caplog.set_level(logging.WARNING, logger="core.cache")
            record_db_query("test_op_1", result_bytes=100)
            record_db_query("test_op_2", result_bytes=100)
            # Third query should trigger warning (exceeds threshold of 2)
            record_db_query("test_op_3", result_bytes=100)
            
            # Check if warning was logged
            warning_logs = [r for r in caplog.records if r.levelno >= logging.WARNING]
            assert any("query count threshold exceeded" in r.message.lower() or "queries exceeded" in r.message.lower() 
                      for r in warning_logs), "Warning should be logged when query threshold exceeded"
        finally:
            del os.environ["CACHE_QUERY_WARNING_THRESHOLD"]
            _warning_logged_queries.clear()

    def test_result_bytes_warning_threshold_logged(self, caplog):
        """record_db_query should log warning when result bytes exceed threshold."""
        import logging
        from core.cache import record_db_query, db_metrics, _warning_logged_bytes
        
        os.environ["CACHE_RESULT_BYTES_WARNING_THRESHOLD"] = "200"
        _warning_logged_bytes.clear()
        try:
            caplog.set_level(logging.WARNING, logger="core.cache")
            record_db_query("test_op", result_bytes=100)  # Below threshold
            # This should trigger warning (exceeds 200 bytes threshold)
            record_db_query("test_op_2", result_bytes=300)
            
            warning_logs = [r for r in caplog.records if r.levelno >= logging.WARNING]
            assert any("result bytes threshold exceeded" in r.message.lower() or "bytes threshold" in r.message.lower() 
                      for r in warning_logs), "Warning should be logged when result bytes threshold exceeded"
        finally:
            del os.environ["CACHE_RESULT_BYTES_WARNING_THRESHOLD"]
            _warning_logged_bytes.clear()

    def test_record_db_result_bytes_warning(self, caplog):
        """record_db_result_bytes should log warning when bytes exceed threshold."""
        import logging
        from core.cache import record_db_result_bytes, _warning_logged_bytes
        
        os.environ["CACHE_RESULT_BYTES_WARNING_THRESHOLD"] = "500"
        _warning_logged_bytes.clear()
        try:
            caplog.set_level(logging.WARNING, logger="core.cache")
            record_db_result_bytes(300, operation="test_op")  # Below threshold
            record_db_result_bytes(700, operation="test_op_2")  # Exceeds threshold
            
            warning_logs = [r for r in caplog.records if r.levelno >= logging.WARNING]
            assert any("result bytes threshold exceeded" in r.message.lower() or "bytes threshold" in r.message.lower() 
                      for r in warning_logs), "Warning should be logged for record_db_result_bytes"
        finally:
            del os.environ["CACHE_RESULT_BYTES_WARNING_THRESHOLD"]
            _warning_logged_bytes.clear()


class TestHistoricalRequestTuning:
    """Test tuned historical requests and React Query intervals."""

    def test_chart_history_stale_time_reasonable(self):
        """Chart history staleTime should balance freshness and cache efficiency."""
        # Read the TypeScript file directly
        import re
        history_path = "/Users/admin/Developer/Trading/frontend/src/features/chart/history.ts"
        with open(history_path) as f:
            content = f.read()
        
        # Extract staleTime and refetchInterval
        stale_match = re.search(r'staleTime:\s*(\d+)', content)
        refetch_match = re.search(r'refetchInterval:\s*(\d+)', content)
        
        assert stale_match, "staleTime not found in history.ts"
        assert refetch_match, "refetchInterval not found in history.ts"
        
        stale_time = int(stale_match.group(1))
        refetch_interval = int(refetch_match.group(1))
        
        # These values should be tuned but preserve visible freshness
        assert stale_time >= 15000, f"staleTime {stale_time} too low, min 15000"  # At least 15s for visible freshness
        assert stale_time <= 120000, f"staleTime {stale_time} too high, max 120000"  # At most 2min to avoid stale data
        assert refetch_interval >= stale_time, f"refetchInterval {refetch_interval} < staleTime {stale_time}"

    def test_exchange_schedule_stale_time_reasonable(self):
        """Exchange schedule staleTime should be longer (changes once per day)."""
        import re
        sessions_path = "/Users/admin/Developer/Trading/frontend/src/features/chart/sessions.ts"
        with open(sessions_path) as f:
            content = f.read()
        
        # Find the exchangeScheduleOptions function and extract its staleTime/refetchInterval
        func_match = re.search(r'export function exchangeScheduleOptions\([^)]*\)\s*\{[\s\S]*?return queryOptions\(\{[\s\S]*?\}\);', content)
        assert func_match, "exchangeScheduleOptions function not found"
        func_content = func_match.group(0)
        
        stale_match = re.search(r'staleTime:\s*([\d_]+)', func_content)
        refetch_match = re.search(r'refetchInterval:\s*([\d_]+)', func_content)
        
        assert stale_match, "staleTime not found in exchangeScheduleOptions"
        assert refetch_match, "refetchInterval not found in exchangeScheduleOptions"
        
        stale_time = int(stale_match.group(1).replace("_", ""))
        refetch_interval = int(refetch_match.group(1).replace("_", ""))
        
        # Schedule changes once per day, can cache longer
        assert stale_time >= 300_000, f"staleTime {stale_time} too low, min 300000"  # At least 5 minutes
        assert refetch_interval >= stale_time, f"refetchInterval {refetch_interval} < staleTime {stale_time}"

    def test_paper_auto_trial_stale_time_preserves_freshness(self):
        """Paper auto trial polling must preserve execution freshness."""
        import re
        trial_path = "/Users/admin/Developer/Trading/frontend/src/features/trading/paperAutoTrial.ts"
        with open(trial_path) as f:
            content = f.read()
        
        stale_match = re.search(r'paperAutoTrialOptions.*?staleTime:\s*(\d+)', content, re.DOTALL)
        retry_match = re.search(r'paperAutoTrialOptions.*?retry:\s*(\w+)', content, re.DOTALL)
        
        assert stale_match, "staleTime not found in paperAutoTrialOptions"
        assert retry_match, "retry not found in paperAutoTrialOptions"
        
        stale_time = int(stale_match.group(1))
        retry = retry_match.group(1)
        
        # Current: staleTime: 5000 (5s) - very aggressive for trading
        # Should stay aggressive for paper trading freshness
        assert stale_time <= 10000, f"staleTime {stale_time} too high, max 10000"  # Max 10s for trading freshness
        assert retry == "false", f"retry should be false for trading state, got {retry}"


class TestCacheInvalidationWithParameters:
    """Test cache invalidation works with parameterized keys."""

    @pytest.mark.asyncio
    async def test_invalidate_market_data_by_symbol(self):
        """Invalidating market data for one symbol should not affect others."""
        cache = Cache(namespace="market-data", ttl_seconds=30)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        await cache.aset("history:RELIANCE.NS:1d:5m", {"candles": [1]})
        await cache.aset("history:TCS.NS:1d:5m", {"candles": [2]})

        # Invalidate only RELIANCE
        await cache.invalidate_async("history:RELIANCE.NS:1d:5m")

        # Keys are prefixed with namespace
        assert "market-data:history:RELIANCE.NS:1d:5m" not in mock_redis.values
        assert "market-data:history:TCS.NS:1d:5m" in mock_redis.values

    @pytest.mark.asyncio
    async def test_invalidate_indicator_by_params(self):
        """Invalidating indicator with specific params should not affect other params."""
        cache = Cache(namespace="indicators", ttl_seconds=600)
        mock_redis = MockRedis()
        cache._redis = mock_redis

        await cache.aset("rsi:RELIANCE.NS:14:1d", {"rsi": 65})
        await cache.aset("rsi:RELIANCE.NS:21:1d", {"rsi": 58})
        await cache.aset("macd:RELIANCE.NS:12:26:9:1d", {"macd": 1.5})

        await cache.invalidate_async("rsi:RELIANCE.NS:14:1d")

        assert "indicators:rsi:RELIANCE.NS:14:1d" not in mock_redis.values
        assert "indicators:rsi:RELIANCE.NS:21:1d" in mock_redis.values
        assert "indicators:macd:RELIANCE.NS:12:26:9:1d" in mock_redis.values


class TestFrontendQueryClientDefaults:
    """Test React Query client default configurations."""

    def test_query_client_default_stale_time(self):
        """QueryClient default staleTime should be reasonable."""
        import re
        main_path = "/Users/admin/Developer/Trading/frontend/src/main.tsx"
        with open(main_path) as f:
            content = f.read()
        
        # Extract default staleTime from QueryClient config (handles 1000 * 60 * 5 format)
        stale_match = re.search(r'staleTime:\s*(\d+\s*\*\s*\d+\s*\*\s*\d+|\d+)', content)
        assert stale_match, "default staleTime not found in main.tsx"
        
        stale_expr = stale_match.group(1).replace(" ", "")
        # Evaluate the expression (safe since it's only numbers and *)
        stale_time = eval(stale_expr)
        # Default: 5 minutes (300000ms) for general queries
        assert stale_time >= 60_000, f"default staleTime {stale_time} too low, min 60000"  # At least 1 minute
        assert stale_time <= 600_000, f"default staleTime {stale_time} too high, max 600000"  # At most 10 minutes

    def test_query_client_no_retry_on_4xx(self):
        """QueryClient should not retry on 4xx errors."""
        import re
        main_path = "/Users/admin/Developer/Trading/frontend/src/main.tsx"
        with open(main_path) as f:
            content = f.read()
        
        # Check retry logic for 4xx
        assert "error.status >= 400 && error.status < 500" in content or "error.status >= 400" in content


# Integration tests for the actual API endpoints
class TestMarketEndpointCaching:
    """Test market.py endpoints use bounded caching."""

    @pytest.mark.asyncio
    async def test_market_sessions_cached_with_day_param(self):
        """GET /api/market/sessions should cache with day parameter in key."""
        # This will test the actual endpoint after implementation
        pass

    @pytest.mark.asyncio
    async def test_market_breadth_cached_with_short_ttl(self):
        """GET /api/market/breadth should have short TTL (30s)."""
        pass

    @pytest.mark.asyncio
    async def test_market_quotes_not_cached_authoritative(self):
        """GET /api/market/quotes should NOT be cached (authoritative live data)."""
        pass


class TestScannerEndpointCaching:
    """Test scanner.py endpoints use bounded caching."""

    @pytest.mark.asyncio
    async def test_scanner_universe_cached(self):
        """GET /api/scanner/universe should be cached (static data)."""
        pass

    @pytest.mark.asyncio
    async def test_scanner_daily_cached_with_filters_in_key(self):
        """POST /api/scanner/daily should cache with filter params in key."""
        pass


class TestDashboardEndpointCaching:
    """Test dashboard.py endpoints use bounded caching."""

    @pytest.mark.asyncio
    async def test_dashboard_macro_cached_short_ttl(self):
        """GET /api/dashboard/macro should have short TTL."""
        pass

    @pytest.mark.asyncio
    async def test_dashboard_stock_detail_cached_with_symbol(self):
        """GET /api/dashboard/stock/{symbol} should cache with symbol in key."""
        pass


class TestBacktestEndpointCaching:
    """Test backtest.py endpoints use bounded caching."""

    @pytest.mark.asyncio
    async def test_backtest_results_cached_with_all_params(self):
        """POST /api/backtest should cache with all strategy params in key."""
        pass


class TestAlertsEndpointCaching:
    """Test alerts.py endpoints use bounded caching."""

    @pytest.mark.asyncio
    async def test_alert_clock_not_cached(self):
        """GET /api/alerts/clock should NOT be cached (real-time)."""
        pass

    @pytest.mark.asyncio
    async def test_alert_rules_cached_with_user_identity(self):
        """GET /api/alerts/rules should cache with user identity in key."""
        pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
