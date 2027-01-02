"""Final stabilization regression tests for fix/production-resource-stability-v4."""

from __future__ import annotations

import asyncio
import datetime as dt
from unittest.mock import AsyncMock, patch

import pytest

from api import alerts
from core import cache as cache_mod
from core.cache import Cache, RedisCache, _reset_redis_budget_gate_cache_for_tests
from core.resources.usage_tracker import get_resource_tracker
from core.trader_core import IST


def test_alert_cold_start_distinguishes_uninitialized_from_empty(monkeypatch):
    now = dt.datetime(2027, 1, 6, 3, 0, tzinfo=IST)
    monkeypatch.setattr(alerts, "_MONITOR_DOCUMENT_CACHE", {})
    assert alerts._has_active_off_hours_rules(now) is None

    monkeypatch.setattr(alerts, "_MONITOR_DOCUMENT_CACHE", {
        alerts.ALERTS_FILE: (("stamp",), {"rules": []}),
    })
    assert alerts._has_active_off_hours_rules(now) is False


def test_alert_quota_adjusted_sleep_clamped_to_market_open(monkeypatch):
    # 09:10 IST -> only 300s until 09:15 OPEN; even with aggressive quota backoff, must NOT oversleep OPEN.
    before_open = dt.datetime(2027, 1, 6, 9, 10, tzinfo=IST)
    monkeypatch.setattr(alerts, "_MONITOR_DOCUMENT_CACHE", {
        alerts.ALERTS_FILE: (("stamp",), {"rules": []}),
    })
    with (
        patch("core.db_usage.optional_background_interval", return_value=3600.0),
        patch.object(alerts, "is_trading_day", side_effect=lambda d: d.weekday() < 5),
    ):
        assert alerts._alert_loop_interval(15, before_open) == 300.0


@pytest.mark.asyncio
async def test_failed_shared_redis_init_closes_client(monkeypatch):
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setattr(cache_mod, "REDIS_AVAILABLE", True)
    bad_client = AsyncMock()
    bad_client.ping = AsyncMock(side_effect=ConnectionError("refused"))
    bad_client.aclose = AsyncMock()
    cache_mod._SHARED_ASYNC_POOLS.clear()

    with patch.object(cache_mod.redis, "from_url", return_value=bad_client):
        rc = RedisCache(url="rediss://fail-init.upstash.io:6379")
        assert await rc._ensure_connected() is False
        assert bad_client.aclose.await_count == 1
        cache_mod._SHARED_ASYNC_POOLS.clear()


@pytest.mark.asyncio
async def test_obsolete_client_disconnect_never_evicts_healthy_replacement(monkeypatch):
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setattr(cache_mod, "REDIS_AVAILABLE", True)
    old_client = AsyncMock()
    new_client = AsyncMock()
    new_client.aclose = AsyncMock()
    rc = RedisCache(url="rediss://stale-disconnect.upstash.io:6379")
    rc._client = new_client
    rc._connected = True
    await rc._disconnect(failed_client=old_client)
    assert rc._client is new_client
    assert rc._connected is True
    assert new_client.aclose.await_count == 0


@pytest.mark.asyncio
async def test_redis_budget_gate_skips_optional_fill_but_preserves_invalidation(monkeypatch):
    monkeypatch.setenv("HOSTING_PROVIDER", "railway")
    monkeypatch.setenv("REDIS_PROVIDER", "upstash")
    _reset_redis_budget_gate_cache_for_tests()
    import core.resources.budget_manager as bm
    monkeypatch.setattr(bm, "_DEFAULT_BUDGET_MANAGER", bm.ResourceBudgetManager(bm.load_default_budgets()))
    tracker = get_resource_tracker()
    tracker.reset()
    # Push Redis usage well above 90% of 350k target (340k).
    tracker.record_redis_command("GET", component="cache_async", count=340_000)

    c = Cache(ttl_seconds=60, namespace="test-budget-gate")
    calls = {"set": 0, "delete": 0}

    class FakeBackend:
        _connected = True

        async def lookup(self, key):
            return True, None

        async def set(self, key, value, ttl):
            calls["set"] += 1
            return True

        async def delete(self, key):
            calls["delete"] += 1
            return True

    c._redis = FakeBackend()
    fetch_calls = 0

    async def fake_fetch():
        nonlocal fetch_calls
        fetch_calls += 1
        return {"ok": True, "n": fetch_calls}

    result1 = await c.aget_or_set("k", fake_fetch)
    result2 = await c.aget_or_set("k", fake_fetch)
    assert result1 == {"ok": True, "n": 1}
    assert result2 == {"ok": True, "n": 1}
    assert fetch_calls == 1  # Reused bounded L1 result; did NOT hit source twice!
    assert calls["set"] == 0  # Optional L2 fill skipped under critical conservation!

    await c.invalidate_async("k")
    assert calls["delete"] == 1  # Invalidation ALWAYS executes!

    result3 = await c.aget_or_set("k", fake_fetch)
    assert result3 == {"ok": True, "n": 2}
    assert fetch_calls == 2  # Invalidation cleared L1 cleanly!

    tracker.reset()
    _reset_redis_budget_gate_cache_for_tests()
