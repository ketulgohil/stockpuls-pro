"""Regression tests for Stage 3 Upstash Redis command reduction."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core import cache as cache_mod
from core.cache import Cache, RedisCache, _DEFAULT_PING_INTERVAL_SECONDS, _jitter_ttl


def test_default_ping_interval_is_300_seconds(monkeypatch):
    monkeypatch.delenv("REDIS_PING_INTERVAL_SECONDS", raising=False)
    rc = RedisCache(url="rediss://example.upstash.io:6379")
    assert rc.ping_interval_seconds == _DEFAULT_PING_INTERVAL_SECONDS == 300.0


def test_jitter_ttl_stays_bounded_by_max_ttl():
    for _ in range(100):
        j = _jitter_ttl(60, 65)
        assert 60 <= j <= 65
    assert _jitter_ttl(30, 60) == 30
    assert _jitter_ttl(5, 10) == 5
    assert _jitter_ttl(0, 10) == 0


@pytest.mark.asyncio
async def test_shared_async_pool_reused_across_namespaces(monkeypatch):
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setattr(cache_mod, "REDIS_AVAILABLE", True)
    fake_client = AsyncMock()
    fake_client.ping = AsyncMock(return_value=True)
    fake_client.aclose = AsyncMock()
    created = []

    def fake_from_url(url, **kwargs):
        created.append(url)
        return fake_client

    cache_mod._SHARED_ASYNC_POOLS.clear()
    with patch.object(cache_mod.redis, "from_url", side_effect=fake_from_url):
        rc1 = RedisCache(url="rediss://shared-test.upstash.io:6379")
        rc2 = RedisCache(url="rediss://shared-test.upstash.io:6379")
        # Concurrent initialization creates only ONE shared client.
        r1, r2 = await asyncio.gather(rc1._ensure_connected(), rc2._ensure_connected())
        assert r1 is True and r2 is True
        assert len(created) == 1
        assert fake_client.ping.await_count == 1
        # Closing ONE consumer must NOT close the client while rc2 is active.
        await rc1.close()
        assert fake_client.aclose.await_count == 0
        assert len(cache_mod._SHARED_ASYNC_POOLS) == 1
        # Closing the LAST consumer closes the underlying client cleanly.
        await rc2.close()
        assert fake_client.aclose.await_count == 1
        assert cache_mod._SHARED_ASYNC_POOLS == {}


@pytest.mark.asyncio
async def test_successful_get_resets_idle_ping_timer(monkeypatch):
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setattr(cache_mod, "REDIS_AVAILABLE", True)
    fake_client = AsyncMock()
    fake_client.ping = AsyncMock(return_value=True)
    fake_client.get = AsyncMock(return_value='"ok"')
    rc = RedisCache(url="rediss://ping-test.upstash.io:6379", ping_interval_seconds=60.0)
    rc._client = fake_client
    rc._connected = True
    rc._last_ping_at = time.monotonic() - 50.0
    before = rc._last_ping_at

    found, val = await rc.lookup("k1")
    assert found is True and val == "ok"
    assert rc._last_ping_at > before
    assert fake_client.ping.await_count == 0


@pytest.mark.asyncio
async def test_aget_or_set_performs_single_get_on_miss():
    c = Cache(ttl_seconds=60, namespace="test-single-get")
    get_calls = 0

    class FakeBackend:
        _connected = True

        async def lookup(self, key):
            nonlocal get_calls
            get_calls += 1
            return True, None

        async def set(self, key, value, ttl):
            return True

        async def delete(self, key):
            return True

    c._redis = FakeBackend()
    result = await c.aget_or_set("item", lambda: asyncio.sleep(0, result={"v": 1}))
    assert result == {"v": 1}
    assert get_calls == 1
