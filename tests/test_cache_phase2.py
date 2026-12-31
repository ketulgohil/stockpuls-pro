from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import threading
from threading import Barrier

import pytest

from core.cache import Cache, MemoryCache, RedisCache, cache_metrics, db_metrics, record_db_query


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
    start = Barrier(8)

    def writer(offset):
        start.wait(timeout=5)
        for index in range(500):
            key = f"{(index + offset) % 64}"
            cache.set(key, index)
            cache.get(key)
            if index % 7 == 0:
                cache.delete(key)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(writer, range(8)))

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
        def eval(self, script, numkeys, key, *_args):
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


@pytest.mark.asyncio
async def test_invalidation_fences_a_redis_set_already_in_flight():
    class PausedClient:
        def __init__(self):
            self.values = {}
            self.started = asyncio.Event()
            self.execute = asyncio.Event()
            self.executed = asyncio.Event()
            self.reply = asyncio.Event()

        async def get(self, key):
            return self.values.get(key)

        async def set(self, key, value, **kwargs):
            return await self.write(key, value)

        async def delete(self, key):
            return int(self.values.pop(key, None) is not None)

        async def publish(self, channel, message):
            return 0

        async def eval(self, script, numkeys, *args):
            if numkeys == 1:
                epoch_key, new_epoch, _ttl = args
                return self.values.setdefault(epoch_key, new_epoch)
            key, epoch_key, *write_args = args
            if not write_args:
                self.values.pop(epoch_key, None)
                return await self.delete(key)
            epoch, value, _ttl = write_args
            return await self.write(key, value, (epoch_key, epoch))

        async def write(self, key, value, guard=None):
            paused = value == '"stale"'
            if paused:
                self.started.set()
                await self.execute.wait()
            allowed = guard is None or self.values.get(guard[0]) == guard[1]
            if allowed:
                self.values[key] = value
            if paused:
                self.executed.set()
                await self.reply.wait()
            return int(allowed)

    client = PausedClient()
    cache = Cache(namespace="phase2")
    cache._redis = RedisCache()
    cache._redis._client = client

    async def connected():
        return True

    cache._redis._ensure_connected = connected
    old = asyncio.create_task(cache.aset("key", "stale"))
    try:
        await asyncio.wait_for(client.started.wait(), 1)
        await cache.invalidate_async("key")
        await cache.aset("key", "fresh")
        client.execute.set()
        await asyncio.wait_for(client.executed.wait(), 1)
        assert await cache.aget("key") == "fresh"
    finally:
        client.execute.set()
        client.reply.set()
        await old
    assert await cache.aget("key") == "fresh"


@pytest.mark.asyncio
async def test_successful_clear_reenables_redis_and_retains_a_newer_failed_delete():
    class PausedClear(ConnectedRedis):
        def __init__(self):
            super().__init__()
            self.scanned = asyncio.Event()
            self.finish = asyncio.Event()
            self.fail_delete = False

        async def clear_prefix(self, prefix):
            await super().clear_prefix(prefix)
            self.scanned.set()
            await self.finish.wait()
            return True

        async def delete(self, key):
            if self.fail_delete:
                self._connected = False
                return False
            return await super().delete(key)

    cache = Cache(namespace="phase2")
    backend = cache._redis = PausedClear()
    clear = asyncio.create_task(cache.aclear())
    try:
        await asyncio.wait_for(backend.scanned.wait(), 1)
        backend.values[cache._key("stale")] = "written during scan"
        backend.fail_delete = True
        await cache.invalidate_async("stale")
    finally:
        backend.finish.set()
        await clear

    backend._connected = True
    backend.fail_delete = False
    backend.values[cache._key("fresh")] = "redis value"
    assert await cache.aget("fresh") == "redis value"
    assert await cache.aget("stale") is None
    assert cache._key("stale") not in backend.values


def test_application_state_read_records_bytes_without_counting_query_twice(monkeypatch):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from core.state_store import load_state
    from db import database
    from db.models import AppStateRecord
    from main import count_db_query

    engine = create_engine("sqlite://")
    try:
        AppStateRecord.__table__.create(engine)
        session_factory = sessionmaker(engine)
        monkeypatch.setattr(database, "sync_session_factory", session_factory)
        monkeypatch.setenv("STOCKPULSE_STATE_STORE", "db")
        payload = {"label": "café", "count": 3}
        with session_factory.begin() as session:
            session.add(AppStateRecord(namespace="data_json", key="phase2", payload_json=payload))
        event.listen(engine, "after_cursor_execute", count_db_query)

        before = dict(db_metrics)
        assert load_state("phase2") == payload
        assert db_metrics["queries"] - before["queries"] == 1
        estimated_bytes = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
        assert db_metrics["result_bytes"] - before["result_bytes"] == estimated_bytes
    finally:
        engine.dispose()


# --- Task 5: Restart, Redis outage, and concurrent invalidation regressions ---


class ScriptedRedis:
    """In-process Redis fake with an explicit outage switch."""

    def __init__(self):
        self.values = {}
        self.available = True

    @property
    def _connected(self):
        return self.available

    async def lookup(self, key):
        if not self.available:
            return False, None
        data = self.values.get(key)
        return True, json.loads(data) if data is not None else None

    async def get(self, key):
        _, value = await self.lookup(key)
        return value

    async def set(self, key, value, ttl=None, **kwargs):
        if not self.available:
            return False
        self.values[key] = json.dumps(value)
        return True

    async def delete(self, key, **kwargs):
        if not self.available:
            return False
        self.values.pop(key, None)
        return True

    async def clear_prefix(self, prefix, **kwargs):
        if not self.available:
            return False
        for key in list(self.values):
            if key.startswith(prefix):
                del self.values[key]
        return True

    async def publish_invalidation(self, channel, message):
        return 1 if self.available else 0

    async def close(self):
        return None


@pytest.mark.asyncio
async def test_redis_outage_fallback_and_reconnect_invalidation(monkeypatch):
    monkeypatch.setenv("CACHE_FALLBACK_ENABLED", "true")
    cache = Cache(namespace="phase2-outage")
    backend = cache._redis = ScriptedRedis()

    await cache.aset("stale", {"value": "remote"})
    assert await cache.aget("stale") == {"value": "remote"}

    backend.available = False
    fallback_before = cache_metrics["fallbacks"]
    await cache.aset("local-only", {"value": "local"})
    assert await cache.aget("local-only") == {"value": "local"}
    assert cache_metrics["fallbacks"] > fallback_before

    # Invalidation during the outage keeps a tombstone instead of trusting stale remote data.
    assert await cache.invalidate_async("stale") is False
    assert await cache.aget("stale") is None
    assert cache._key("stale") in backend.values

    backend.available = True
    assert await cache.aget("stale") is None
    assert cache._key("stale") not in backend.values
    # A connected miss discards any local fallback rather than serving it stale.
    assert await cache.aget("local-only") is None


@pytest.mark.asyncio
async def test_restart_does_not_reuse_previous_process_local_fallback():
    backend = ScriptedRedis()
    cache1 = Cache(namespace="phase2-restart")
    cache1._redis = backend
    backend.available = False
    await cache1.aset("key", "local-only")
    assert await cache1.aget("key") == "local-only"

    cache2 = Cache(namespace="phase2-restart")
    cache2._redis = backend
    backend.available = True
    assert await cache2.aget("key") is None


@pytest.mark.asyncio
async def test_concurrent_invalidation_overflow_blocks_shared_access_until_clear():
    class SlowRedis(ScriptedRedis):
        async def delete(self, key, **kwargs):
            await asyncio.sleep(0.05)
            return await super().delete(key, **kwargs)

    cache = Cache(namespace="phase2-overflow", max_size=4)
    backend = cache._redis = SlowRedis()
    for index in range(8):
        await cache.aset(f"key{index}", f"value{index}")

    await asyncio.gather(*[cache.invalidate_async(f"key{index}") for index in range(8)])

    assert cache._block_shared is True
    assert await cache.aget("key0") is None
    await cache.aclear()
    assert cache._block_shared is False


def test_concurrent_sync_invalidation_does_not_corrupt_cache_state(monkeypatch):
    from core import cache as cache_module

    class SharedSyncRedis:
        def __init__(self):
            self.values = {}
            self.lock = threading.Lock()

        def eval(self, script, numkeys, *args):
            with self.lock:
                if numkeys == 1:
                    epoch_key, token, _ttl = args
                    return self.values.setdefault(epoch_key, token)
                if len(args) == 2:
                    key, epoch_key = args
                    self.values.pop(epoch_key, None)
                    return int(self.values.pop(key, None) is not None)
                key, epoch_key, epoch, encoded, _ttl = args
                if self.values.get(epoch_key) != epoch:
                    return 0
                self.values[key] = encoded
                return 1

        def get(self, key):
            with self.lock:
                return self.values.get(key)

        def publish(self, channel, message):
            return 0

        def close(self):
            return None

    monkeypatch.setattr(cache_module, "REDIS_URL", "redis://unused")
    monkeypatch.setenv("REDIS_ENABLED", "true")
    cache = Cache(namespace="phase2-concurrent", max_size=32)
    backend = cache._sync_client = SharedSyncRedis()
    keys = [f"key{index}" for index in range(16)]
    for key in keys:
        cache.set(key, {"key": key})

    def worker(offset):
        for step in range(60):
            key = keys[(step + offset) % len(keys)]
            if step % 3 == 0:
                cache.invalidate_sync(key)
            elif step % 3 == 1:
                cache.set(key, {"key": key, "step": step})
            else:
                cache.get(key)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(8)))

    for key in keys:
        cache.invalidate_sync(key)
    assert not cache._pending
    assert all(cache.get(key) is None for key in keys)
    assert cache._memory.cache == {}
    assert not any(cache._key(key) in backend.values for key in keys)
