from __future__ import annotations

import asyncio
import threading

import pytest

from core.cache import Cache, MemoryCache, cache_metrics, db_metrics, record_db_query


class ConnectedRedis:
    def __init__(self):
        self.values = {}
        self._connected = True

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ttl=None):
        self.values[key] = value
        return True

    async def delete(self, key):
        return self.values.pop(key, None) is not None

    async def clear_prefix(self, prefix):
        for key in list(self.values):
            if key.startswith(prefix):
                del self.values[key]
        return True

    async def publish_invalidation(self, channel, key):
        return 1

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_reconnect_does_not_resurrect_invalidated_memory():
    cache = Cache(namespace="phase2")
    backend = ConnectedRedis()
    cache._redis = backend

    await cache.aset("key", {"value": "old"})
    assert await cache.aget("key") == {"value": "old"}
    await cache.adelete("key")

    backend.values.clear()
    assert await cache.aget("key") is None


def test_memory_cache_is_thread_safe():
    cache = MemoryCache(ttl_seconds=60, max_size=32)

    def writer(offset):
        for index in range(500):
            key = f"{(index + offset) % 64}"
            cache.set(key, index)
            cache.get(key)
            if index % 7 == 0:
                cache.delete(key)

    threads = [threading.Thread(target=writer, args=(offset,)) for offset in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(cache.cache) <= 32


@pytest.mark.asyncio
async def test_async_invalidation_clears_local_and_remote_values():
    cache = Cache(namespace="phase2")
    backend = ConnectedRedis()
    cache._redis = backend
    await cache.aset("key", "value")

    assert await cache.invalidate_async("key") is True
    assert await cache.aget("key") is None
    assert backend.values == {}


def test_metrics_snapshot_records_database_bytes():
    before = dict(db_metrics)
    record_db_query("orders", result_bytes=123)
    assert db_metrics["queries"] == before["queries"] + 1
    assert db_metrics["result_bytes"] == before["result_bytes"] + 123
    assert set(cache_metrics) >= {"hits", "misses", "fallbacks", "redis_errors"}


@pytest.mark.asyncio
async def test_connected_miss_discards_fallback_before_the_next_outage(monkeypatch):
    monkeypatch.setenv("CACHE_FALLBACK_ENABLED", "true")
    cache = Cache(namespace="phase2")
    backend = ConnectedRedis()
    cache._redis = backend

    cache.set("key", "fallback")
    assert await cache.aget("key") is None
    backend._connected = False
    assert await cache.aget("key") is None


@pytest.mark.asyncio
async def test_successful_redis_write_does_not_seed_fallback():
    cache = Cache(namespace="phase2")
    backend = ConnectedRedis()
    cache._redis = backend
    await cache.aset("key", "redis-only")

    backend.values.clear()
    backend._connected = False
    assert await cache.aget("key") is None


@pytest.mark.asyncio
async def test_failed_remote_invalidation_is_retried_before_serving_on_reconnect():
    class ReconnectRedis(ConnectedRedis):
        async def get(self, key):
            return await super().get(key) if self._connected else None

        async def delete(self, key):
            return await super().delete(key) if self._connected else False

    cache = Cache(namespace="phase2")
    backend = ReconnectRedis()
    cache._redis = backend
    await cache.aset("key", "stale")
    backend._connected = False
    await cache.invalidate_async("key")

    backend._connected = True
    assert await cache.aget("key") is None
    assert backend.values == {}


@pytest.mark.asyncio
async def test_invalidation_detaches_an_older_fill():
    cache = Cache(namespace="phase2")
    cache._redis = ConnectedRedis()
    started, release = asyncio.Event(), asyncio.Event()

    async def older_fetch():
        started.set()
        await release.wait()
        return "old"

    async def newer_fetch():
        return "new"

    older = asyncio.create_task(cache.aget_or_set("key", older_fetch))
    try:
        await started.wait()
        await cache.invalidate_async("key")
        assert await asyncio.wait_for(cache.aget_or_set("key", newer_fetch), 1) == "new"
    finally:
        release.set()
        await older
    assert await cache.aget("key") == "new"


@pytest.mark.asyncio
async def test_invalidation_preserves_an_unrelated_fill():
    cache = Cache(namespace="phase2")
    cache._redis = ConnectedRedis()
    started, release = asyncio.Event(), asyncio.Event()

    async def fetch():
        started.set()
        await release.wait()
        return "value"

    fill = asyncio.create_task(cache.aget_or_set("keep", fetch))
    try:
        await started.wait()
        await cache.invalidate_async("evict")
    finally:
        release.set()
        await fill
    assert await cache.aget("keep") == "value"


@pytest.mark.asyncio
async def test_sync_invalidation_in_event_loop_uses_native_redis(monkeypatch):
    from core import cache as cache_module

    deleted, published = [], []

    class SyncRedis:
        def delete(self, key):
            deleted.append(key)
            return 1

        def publish(self, channel, message):
            published.append((channel, message))
            return 0

    monkeypatch.setattr(cache_module, "REDIS_URL", "redis://unused")
    monkeypatch.setenv("REDIS_ENABLED", "true")
    cache = Cache(namespace="phase2")
    cache._sync_client = SyncRedis()

    assert cache.invalidate_sync("key") is True
    assert deleted == [cache._key("key")]
    assert len(published) == 1
    assert published[0][0].startswith(f"{cache._key('')}:")


@pytest.mark.asyncio
async def test_metrics_endpoint_reports_counts_without_db_label():
    from main import metrics

    record_db_query("private-query-name", result_bytes=17)
    body = (await metrics()).body.decode()

    assert f"db_queries_total {db_metrics['queries']}\n" in body
    assert f"db_result_bytes_total {db_metrics['result_bytes']}\n" in body
    assert "cache_redis_hits_total " in body
    assert "private-query-name" not in body
