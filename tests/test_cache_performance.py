"""SP-14 cache namespace isolation, global flush prohibition, bounded LRU, and async loop safety tests."""

from __future__ import annotations

import time
import pytest

from core.cache import Cache, MemoryCache, RedisCache


class _FakeRedisBackend:
    def __init__(self):
        self.store: dict[str, object] = {}
        self.flushdb_called = False

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: object, ttl=None):
        self.store[key] = value
        return True

    async def delete(self, key: str):
        return self.store.pop(key, None) is not None

    async def clear_prefix(self, prefix: str):
        for k in [k for k in self.store if k.startswith(prefix)]:
            del self.store[k]
        return True

    async def clear(self):
        self.flushdb_called = True
        return False

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_redis_cache_refuses_global_flushdb():
    rc = RedisCache(url="")
    assert await rc.clear() is False


@pytest.mark.asyncio
async def test_namespace_isolation_on_aclear_and_no_global_flush():
    backend = _FakeRedisBackend()
    ns_a = Cache(namespace="alpha")
    ns_b = Cache(namespace="beta")
    ns_a._redis = backend
    ns_b._redis = backend

    await ns_a.aset("k1", {"v": 1})
    await ns_b.aset("k1", {"v": 2})

    await ns_a.aclear()
    assert await ns_a.aget("k1") is None
    assert await ns_b.aget("k1") == {"v": 2}
    assert backend.flushdb_called is False

    # Un-namespaced cache must NOT call Redis flushdb
    ns_none = Cache(namespace="")
    ns_none._redis = backend
    await ns_none.aset("shared", 123)
    await ns_none.aclear()
    assert backend.store.get("shared") == 123
    assert backend.flushdb_called is False


@pytest.mark.asyncio
async def test_sync_wrappers_safe_inside_running_event_loop():
    cache = Cache(namespace="looptest")
    cache._redis = _FakeRedisBackend()
    cache._use_redis = True

    cache.set("x", 42)
    assert cache.get("x") == 42
    cache.clear()
    assert cache.get("x") is None


def test_memory_cache_bounded_lru_and_latency_baseline():
    mem = MemoryCache(ttl_seconds=60, max_size=50)
    for i in range(100):
        mem.set(f"k{i}", i)
    assert len(mem.cache) == 50
    assert mem.get("k0") is None
    assert mem.get("k99") == 99

    samples = []
    for i in range(500):
        t0 = time.perf_counter()
        mem.set(f"bench{i % 50}", i)
        _ = mem.get(f"bench{i % 50}")
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    p50 = samples[len(samples) // 2]
    p95 = samples[int(len(samples) * 0.95)]
    assert p50 < 1.0
    assert p95 < 5.0
