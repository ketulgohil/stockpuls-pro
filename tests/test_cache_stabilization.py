"""Stabilization regressions: cache fill generation fencing and namespace max TTLs."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import fnmatch
import threading
import time

import pytest

import core.cache as cache_module
from core.cache import Cache, RedisCache, async_cached, cached


class SharedAsyncRedis:
    """Cross-instance async Redis fake supporting the fenced Lua scripts."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.published: list[tuple[str, str]] = []

    async def eval(self, script, numkeys, *args):
        if script == cache_module._GET_WRITE_EPOCH:
            epoch_key, token, ttl = args
            if epoch_key not in self.values:
                self.values[epoch_key] = f"{token}:{len(self.values)}"
                self.ttls[epoch_key] = int(ttl)
            return self.values[epoch_key]
        if script == cache_module._FENCED_SET:
            key, epoch_key, epoch, encoded, ttl = args
            if self.values.get(epoch_key) != epoch:
                return 0
            self.values[key] = encoded
            self.ttls[key] = int(ttl)
            return 1
        if script == cache_module._FENCED_DELETE:
            key, epoch_key = args
            self.values.pop(epoch_key, None)
            return int(self.values.pop(key, None) is not None)
        raise AssertionError(f"unexpected eval script: {script}")

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex=None):
        self.values[key] = value
        if ex is not None:
            self.ttls[key] = int(ex)
        return True

    async def delete(self, *keys):
        removed = 0
        for key in keys:
            removed += int(self.values.pop(key, None) is not None)
        return removed

    async def scan(self, cursor=0, match="*", count=200):
        return 0, [key for key in self.values if fnmatch.fnmatch(key, match)]

    async def publish(self, channel, message):
        self.published.append((channel, message))
        return 1

    async def aclose(self):
        return None


class FailNextFencedSetRedis(SharedAsyncRedis):
    def __init__(self):
        super().__init__()
        self.fail_next_fenced_set = False

    async def eval(self, script, numkeys, *args):
        if script == cache_module._FENCED_SET and self.fail_next_fenced_set:
            self.fail_next_fenced_set = False
            raise OSError("simulated Redis write failure")
        return await super().eval(script, numkeys, *args)


class SharedSyncRedis:
    """Cross-instance/thread-safe sync Redis fake supporting the fenced Lua scripts."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.published: list[tuple[str, str]] = []
        self.lock = threading.Lock()

    def eval(self, script, numkeys, *args):
        with self.lock:
            if script == cache_module._GET_WRITE_EPOCH:
                epoch_key, token, ttl = args
                if epoch_key not in self.values:
                    self.values[epoch_key] = f"{token}:{len(self.values)}"
                    self.ttls[epoch_key] = int(ttl)
                return self.values[epoch_key]
            if script == cache_module._FENCED_SET:
                key, epoch_key, epoch, encoded, ttl = args
                if self.values.get(epoch_key) != epoch:
                    return 0
                self.values[key] = encoded
                self.ttls[key] = int(ttl)
                return 1
            if script == cache_module._FENCED_DELETE:
                key, epoch_key = args
                self.values.pop(epoch_key, None)
                return int(self.values.pop(key, None) is not None)
        raise AssertionError(f"unexpected eval script: {script}")

    def get(self, key):
        with self.lock:
            return self.values.get(key)

    def delete(self, *keys):
        with self.lock:
            removed = 0
            for key in keys:
                removed += int(self.values.pop(key, None) is not None)
            return removed

    def scan_iter(self, match="*", count=200):
        with self.lock:
            keys = [key for key in self.values if fnmatch.fnmatch(key, match)]
        yield from keys

    def publish(self, channel, message):
        with self.lock:
            self.published.append((channel, message))
        return 1

    def close(self):
        return None


class UnavailableAsyncRedis:
    async def lookup(self, key):
        return False, None

    async def get(self, key):
        return None

    async def set(self, key, value, ttl=None, **kwargs):
        return False

    async def delete(self, key, **kwargs):
        return False

    async def clear_prefix(self, prefix, **kwargs):
        return False

    async def publish_invalidation(self, channel, message):
        return 0

    async def close(self):
        return None


def _async_cache(namespace: str, client, ttl: int = 30) -> Cache:
    cache = Cache(ttl_seconds=ttl, namespace=namespace)
    redis = RedisCache(url="redis://fake", default_ttl=ttl)
    redis._client = client
    redis._connected = True

    async def _connected():
        return True

    redis._ensure_connected = _connected
    cache._redis = redis
    return cache


def _sync_cache(namespace: str, client, monkeypatch, ttl: int = 30) -> Cache:
    monkeypatch.setattr(cache_module, "REDIS_URL", "redis://fake")
    monkeypatch.setenv("REDIS_ENABLED", "true")
    cache = Cache(ttl_seconds=ttl, namespace=namespace)
    cache._sync_client = client
    cache._sync_next_connect_at = 0.0
    return cache


def _decorator_key(func, *args, **kwargs) -> str:
    return f"{func.__name__}:{str(args)}:{str(kwargs)}"


# ---------------------------------------------------------------------------
# Fill generation fencing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_captured_generation_prevents_stale_fill():
    client = SharedAsyncRedis()
    cache_a = _async_cache("stabilization-shared", client)
    cache_b = _async_cache("stabilization-shared", client)
    started, release = asyncio.Event(), asyncio.Event()

    async def stale_fetch():
        started.set()
        await release.wait()
        return "stale"

    async def fresh_fetch():
        return "fresh"

    stale_fill = asyncio.create_task(cache_a.aget_or_set("key", stale_fetch))
    try:
        await asyncio.wait_for(started.wait(), 1)
        await cache_b.invalidate_async("key")
        assert await cache_b.aget_or_set("key", fresh_fetch) == "fresh"
    finally:
        release.set()

    assert await stale_fill == "stale"
    assert await cache_a.aget("key") == "fresh"
    assert await cache_b.aget("key") == "fresh"


@pytest.mark.asyncio
async def test_failed_shared_write_does_not_fallback_after_cross_instance_invalidation():
    client = FailNextFencedSetRedis()
    cache_a = _async_cache("stabilization-failed-shared-write", client)
    cache_b = _async_cache("stabilization-failed-shared-write", client)
    started, release = asyncio.Event(), asyncio.Event()

    async def stale_fetch():
        started.set()
        await release.wait()
        return "stale"

    stale_fill = asyncio.create_task(cache_a.aget_or_set("key", stale_fetch))
    try:
        await asyncio.wait_for(started.wait(), 1)
        await cache_b.invalidate_async("key")
        client.fail_next_fenced_set = True
    finally:
        release.set()

    assert await stale_fill == "stale"
    assert cache_a._memory.get(cache_a._key("key")) is None


@pytest.mark.asyncio
async def test_same_instance_async_decorator_stale_fill_is_fenced():
    client = SharedAsyncRedis()
    cache = _async_cache("stabilization-async-decorator", client)
    started, release = asyncio.Event(), asyncio.Event()

    @async_cached(cache)
    async def load(label):
        if label == "stale":
            started.set()
            await release.wait()
            return "stale"
        return "fresh"

    key = _decorator_key(load, "stale")
    stale_task = asyncio.create_task(load("stale"))
    try:
        await asyncio.wait_for(started.wait(), 1)
        await cache.invalidate_async(key)
        await cache.aset(key, "fresh")
    finally:
        release.set()

    assert await stale_task == "stale"
    assert await cache.aget(key) == "fresh"


@pytest.mark.asyncio
async def test_same_instance_aget_or_set_stale_fill_is_fenced():
    client = SharedAsyncRedis()
    cache = _async_cache("stabilization-same-instance", client)
    started, release = asyncio.Event(), asyncio.Event()

    async def stale_fetch():
        started.set()
        await release.wait()
        return "stale"

    stale_fill = asyncio.create_task(cache.aget_or_set("key", stale_fetch))
    try:
        await asyncio.wait_for(started.wait(), 1)
        await cache.invalidate_async("key")
        await cache.aset("key", "fresh")
    finally:
        release.set()

    assert await stale_fill == "stale"
    assert await cache.aget("key") == "fresh"


@pytest.mark.asyncio
async def test_captured_generation_prevents_stale_fill_with_direct_eval_backend():
    client = SharedAsyncRedis()
    cache_a = Cache(ttl_seconds=30, namespace="stabilization-direct")
    cache_b = Cache(ttl_seconds=30, namespace="stabilization-direct")
    cache_a._redis = client
    cache_b._redis = client
    started, release = asyncio.Event(), asyncio.Event()

    async def stale_fetch():
        started.set()
        await release.wait()
        return "stale"

    async def fresh_fetch():
        return "fresh"

    stale_fill = asyncio.create_task(cache_a.aget_or_set("key", stale_fetch))
    try:
        await asyncio.wait_for(started.wait(), 1)
        await cache_b.invalidate_async("key")
        assert await cache_b.aget_or_set("key", fresh_fetch) == "fresh"
    finally:
        release.set()

    assert await stale_fill == "stale"
    assert await cache_a.aget("key") == "fresh"


@pytest.mark.asyncio
async def test_local_generation_fences_fallback_after_invalidation_and_clear():
    cache = Cache(ttl_seconds=30, namespace="stabilization-fallback")
    cache._redis = UnavailableAsyncRedis()
    started, release = asyncio.Event(), asyncio.Event()

    @async_cached(cache)
    async def load(label):
        if label == "stale":
            started.set()
            await release.wait()
            return "stale"
        return "fresh"

    key = _decorator_key(load, "stale")
    stale_task = asyncio.create_task(load("stale"))
    try:
        await asyncio.wait_for(started.wait(), 1)
        await cache.invalidate_async(key)
    finally:
        release.set()

    assert await stale_task == "stale"
    assert await cache.aget(key) is None

    clear_started, clear_release = asyncio.Event(), asyncio.Event()

    @async_cached(cache)
    async def clear_load(label):
        clear_started.set()
        await clear_release.wait()
        return label

    key_before_clear = _decorator_key(clear_load, "before-clear")
    clear_task = asyncio.create_task(clear_load("before-clear"))
    try:
        await asyncio.wait_for(clear_started.wait(), 1)
        await cache.aclear()
    finally:
        clear_release.set()

    assert await clear_task == "before-clear"
    assert await cache.aget(key_before_clear) is None


def test_sync_cached_decorator_stale_fill_is_fenced_across_instances(monkeypatch):
    client = SharedSyncRedis()
    cache_a = _sync_cache("stabilization-sync-shared", client, monkeypatch)
    cache_b = _sync_cache("stabilization-sync-shared", client, monkeypatch)
    started, release = threading.Event(), threading.Event()

    @cached(cache_a)
    def load(label):
        if label == "stale":
            started.set()
            assert release.wait(5)
            return "stale"
        return "fresh"

    key = _decorator_key(load, "stale")
    result_box: dict[str, str] = {}

    def run_stale():
        result_box["value"] = load("stale")

    worker = threading.Thread(target=run_stale)
    worker.start()
    try:
        assert started.wait(2)
        cache_b.invalidate_sync(key)
        cache_b.set(key, "fresh")
    finally:
        release.set()
        worker.join(5)

    assert not worker.is_alive()
    assert result_box["value"] == "stale"
    assert cache_a.get(key) == "fresh"
    assert cache_b.get(key) == "fresh"


@pytest.mark.asyncio
async def test_concurrent_async_fills_and_invalidations_stress():
    client = SharedAsyncRedis()
    cache_a = _async_cache("stabilization-stress-async", client)
    cache_b = _async_cache("stabilization-stress-async", client)
    keys = [f"key-{index}" for index in range(12)]
    started = {key: asyncio.Event() for key in keys}
    release = asyncio.Event()

    def make_fetch(key):
        async def fetch():
            started[key].set()
            await release.wait()
            return f"stale-{key}"

        return fetch

    fills = {
        key: asyncio.create_task(cache_a.aget_or_set(key, make_fetch(key)))
        for key in keys
    }
    try:
        await asyncio.wait_for(
            asyncio.gather(*(event.wait() for event in started.values())), 2,
        )
        for key in keys:
            await cache_b.invalidate_async(key)
            await cache_b.aset(key, f"fresh-{key}")
    finally:
        release.set()

    for key in keys:
        assert await fills[key] == f"stale-{key}"

    for key in keys:
        assert await cache_a.aget(key) == f"fresh-{key}"
        assert await cache_b.aget(key) == f"fresh-{key}"


def test_concurrent_sync_fills_and_invalidations_stress(monkeypatch):
    client = SharedSyncRedis()
    cache_a = _sync_cache("stabilization-stress-sync", client, monkeypatch)
    cache_b = _sync_cache("stabilization-stress-sync", client, monkeypatch)
    keys = [f"key-{index}" for index in range(8)]
    started = {key: threading.Event() for key in keys}
    release = threading.Event()

    @cached(cache_a)
    def load(key):
        started[key].set()
        assert release.wait(5)
        return f"stale-{key}"

    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        futures = {key: pool.submit(load, key) for key in keys}
        try:
            for key in keys:
                assert started[key].wait(2)
            for key in keys:
                cache_key = _decorator_key(load, key)
                cache_b.invalidate_sync(cache_key)
                cache_b.set(cache_key, f"fresh-{key}")
        finally:
            release.set()

        for key in keys:
            assert futures[key].result(timeout=5) == f"stale-{key}"

    for key in keys:
        cache_key = _decorator_key(load, key)
        assert cache_a.get(cache_key) == f"fresh-{key}"


# ---------------------------------------------------------------------------
# Namespace max TTLs
# ---------------------------------------------------------------------------

EXPECTED_NAMESPACES = {
    "stock",
    "indicator",
    "price",
    "market-sessions",
    "market-overview",
    "market-movers",
    "market-pulse",
    "market-breadth",
    "dashboard-macro",
    "dashboard-signals",
    "dashboard-stock-detail",
    "scanner-universe",
    "scanner-daily",
    "scanner-orb",
    "alert-rules",
    "alert-clock",
    "backtest-results",
}


def test_namespace_max_ttl_defaults_cover_all_cache_namespaces(monkeypatch):
    defaults = cache_module.NAMESPACE_MAX_TTL_SECONDS
    assert EXPECTED_NAMESPACES <= set(defaults)
    assert all(isinstance(value, (int, float)) and value > 0 for value in defaults.values())
    assert cache_module.DEFAULT_MAX_TTL_SECONDS > 0

    monkeypatch.delenv("CACHE_MAX_TTL_UNKNOWN_NAMESPACE", raising=False)
    unknown = Cache(namespace="unknown-namespace", ttl_seconds=30)
    assert unknown.max_ttl_seconds == cache_module.DEFAULT_MAX_TTL_SECONDS


def test_namespace_max_ttl_clamps_normal_and_conservation(monkeypatch):
    monkeypatch.delenv("CACHE_CONSERVATION_MODE", raising=False)
    monkeypatch.setenv("CACHE_CONSERVATION_TTL_MULTIPLIER", "50")
    max_ttl = cache_module.NAMESPACE_MAX_TTL_SECONDS["market-overview"]
    cache = Cache(namespace="market-overview", ttl_seconds=30)

    assert cache.max_ttl_seconds == max_ttl
    assert cache._effective_ttl() == 30
    assert cache._effective_ttl(max_ttl + 500) == max_ttl
    assert cache._effective_ttl(120) == min(120, max_ttl)

    monkeypatch.setenv("CACHE_CONSERVATION_MODE", "true")
    conservation_ttl = cache._effective_ttl()
    assert 30 < conservation_ttl <= max_ttl
    assert cache._effective_ttl(max_ttl * 10) == max_ttl


@pytest.mark.asyncio
async def test_ttl_clamp_applies_to_redis_and_memory_fallback(monkeypatch):
    monkeypatch.delenv("CACHE_CONSERVATION_MODE", raising=False)
    max_ttl = cache_module.NAMESPACE_MAX_TTL_SECONDS["market-overview"]

    client = SharedAsyncRedis()
    cache = _async_cache("market-overview", client, ttl=30)
    await cache.aset("redis-key", {"ok": True}, ttl=max_ttl * 10)
    assert client.ttls[cache._key("redis-key")] == max_ttl

    fallback = Cache(namespace="market-overview", ttl_seconds=30)
    fallback._redis = UnavailableAsyncRedis()
    await fallback.aset("memory-key", {"ok": True}, ttl=max_ttl * 10)
    assert fallback._memory.ttl <= max_ttl
    _, expires_at = fallback._memory.cache[fallback._key("memory-key")]
    assert expires_at - time.monotonic() <= max_ttl + 1


def test_namespace_max_ttl_env_override_and_constructor(monkeypatch):
    monkeypatch.setenv("CACHE_MAX_TTL_MARKET_OVERVIEW", "45")
    cache = Cache(namespace="market-overview", ttl_seconds=30)
    assert cache.max_ttl_seconds == 45
    assert cache._effective_ttl(999) == 45

    monkeypatch.setenv("CACHE_MAX_TTL_MARKET_OVERVIEW", "not-a-number")
    invalid = Cache(namespace="market-overview", ttl_seconds=30)
    assert invalid.max_ttl_seconds == cache_module.NAMESPACE_MAX_TTL_SECONDS["market-overview"]

    explicit = Cache(namespace="market-overview", ttl_seconds=30, max_ttl_seconds=60)
    assert explicit.max_ttl_seconds == 60
    assert explicit._effective_ttl(999) == 60


def test_unknown_namespace_safe_default_clamps_ttl(monkeypatch):
    monkeypatch.delenv("CACHE_MAX_TTL_CUSTOM_NAMESPACE", raising=False)
    cache = Cache(namespace="custom-namespace", ttl_seconds=30)
    safe_max = cache_module.DEFAULT_MAX_TTL_SECONDS
    assert cache.max_ttl_seconds == safe_max
    assert cache._effective_ttl(safe_max * 10) == safe_max
