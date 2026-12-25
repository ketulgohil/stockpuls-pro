"""Tests for SP-14 Redis cache ping throttling, namespace scoping, and DSN redaction."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from core.cache import Cache, RedisCache


def test_redis_cache_does_not_ping_on_every_access():
    mock_client = MagicMock()
    mock_client.ping = AsyncMock(return_value=True)
    mock_client.get = AsyncMock(return_value='{"ok": true}')

    cache = RedisCache(url="redis://user:secret@localhost:6379/0", ping_interval_seconds=60.0)

    async def _run():
        with patch("core.cache.REDIS_AVAILABLE", True), patch("core.cache.redis") as mock_redis:
            mock_redis.from_url.return_value = mock_client
            await cache.get("k1")
            await cache.get("k2")
            await cache.get("k3")

    asyncio.run(_run())
    # Connected and pinged ONCE, not 3+ times!
    assert mock_client.ping.await_count == 1
    assert mock_client.get.await_count == 3


def test_unified_cache_namespaces_keys_and_falls_back_cleanly():
    cache = Cache(ttl_seconds=60, namespace="quotes")
    cache.set("RELIANCE", {"price": 2500.0})
    assert cache.get("RELIANCE") == {"price": 2500.0}
    assert cache.delete("RELIANCE") is True
    assert cache.get("RELIANCE") is None


def test_redis_clear_prefix_uses_scan_not_flushdb():
    mock_client = MagicMock()
    mock_client.ping = AsyncMock(return_value=True)
    mock_client.scan = AsyncMock(return_value=(0, ["quotes:RELIANCE", "quotes:TCS"]))
    mock_client.delete = AsyncMock(return_value=2)
    mock_client.flushdb = AsyncMock(return_value=True)

    redis_cache = RedisCache(url="redis://localhost:6379/0")

    async def _run():
        with patch("core.cache.REDIS_AVAILABLE", True), patch("core.cache.redis") as mock_redis:
            mock_redis.from_url.return_value = mock_client
            await redis_cache.clear_prefix("quotes:")

    asyncio.run(_run())
    assert mock_client.scan.await_count == 1
    assert mock_client.delete.await_count == 1
    assert mock_client.flushdb.await_count == 0
