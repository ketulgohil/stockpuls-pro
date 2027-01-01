"""P0 Production Availability, Event-Loop Blocking & Redis Resilience tests."""

from __future__ import annotations

import threading
import time

from fastapi.testclient import TestClient

import main
from core import cache as cache_mod, db_usage
from core.cache import Cache
from core.resources import redis_manager


def test_record_local_and_http_stay_fast_while_flush_lock_is_blocked():
    """Simulate a stalled Redis/disk flush holding `tracker.lock` for 0.4s.

    Previously `record_local()` acquired the SAME `self.lock`, freezing every
    HTTP request (including `/health` and `/`). Now it completes in <5ms.
    """
    tracker = db_usage._get_tracker()
    lock_acquired = threading.Event()
    release_lock = threading.Event()

    def stall_flush():
        with tracker.lock:
            lock_acquired.set()
            release_lock.wait(timeout=2.0)

    stall_thread = threading.Thread(target=stall_flush, daemon=True)
    stall_thread.start()
    assert lock_acquired.wait(timeout=1.0)

    try:
        t0 = time.perf_counter()
        tracker.record_local(requests=1, queries=2, result_bytes=512)
        record_ms = (time.perf_counter() - t0) * 1000.0
        assert record_ms < 50.0, f"record_local blocked for {record_ms:.2f}ms while flush lock held"

        client = TestClient(main.app)
        # Warm up once
        assert client.get("/health").status_code == 200

        timings = []
        for _ in range(8):
            s = time.perf_counter()
            r = client.get("/health")
            timings.append((time.perf_counter() - s) * 1000.0)
            assert r.status_code == 200

        # Non-bypassed route (hits metrics_middleware -> end_request -> record_local)
        s = time.perf_counter()
        r_status = client.get("/api/market/status")
        status_ms = (time.perf_counter() - s) * 1000.0
        assert r_status.status_code == 200
        assert status_ms < 150.0, f"/api/market/status blocked for {status_ms:.2f}ms"

        timings.sort()
        p95 = timings[int(len(timings) * 0.95)]
        assert p95 < 100.0, f"/health p95 was {p95:.2f}ms during blocked telemetry flush"
    finally:
        release_lock.set()
        stall_thread.join(timeout=2.0)


def test_malformed_json_and_unserializable_values_never_trip_breaker(monkeypatch):
    class _FakeRedis:
        def get(self, _key):
            return "{corrupt-json"

        def eval(self, *_args):
            return "epoch-1"

        def close(self):
            pass

    monkeypatch.setattr(cache_mod, "REDIS_URL", "rediss://default:x@sample.upstash.io:6379")
    monkeypatch.setattr(redis_manager, "get_shared_sync_redis_client", lambda _url=None: _FakeRedis())
    redis_manager._SHARED_SYNC_BREAKER.record_success()

    c = Cache(ttl_seconds=60, namespace="p0-serial")
    assert c.get("bad") is None
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["failures"] == 0

    # Unserializable value (set) must skip without tripping breaker.
    c.set("bad-write", {"unserializable": object()})
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["failures"] == 0


def test_classify_redis_error_covers_production_failure_modes():
    class ResponseError(Exception):
        pass

    class BusyLoadingError(Exception):
        pass

    class ReadOnlyError(Exception):
        pass

    assert redis_manager.classify_redis_error(TypeError("not JSON serializable")) == "serialization"
    assert redis_manager.classify_redis_error(ValueError("bad json")) == "serialization"
    assert redis_manager.classify_redis_error(ResponseError("ERR max requests limit exceeded")) == "rate_limit"
    assert redis_manager.classify_redis_error(ResponseError("ERR running script")) == "lua"
    assert redis_manager.classify_redis_error(ResponseError("NOPERM access denied")) == "auth"
    assert redis_manager.classify_redis_error(BusyLoadingError("loading")) == "busy_loading"
    assert redis_manager.classify_redis_error(ReadOnlyError("read only")) == "readonly"
    assert redis_manager.classify_redis_error(ResponseError("ERR unknown command")) == "response_error"


def test_record_shared_sync_failure_ignores_serialization_and_stale_clients():
    redis_manager._SHARED_SYNC_BREAKER.record_success()
    err_class = redis_manager.record_shared_sync_failure(TypeError("bad payload"))
    assert err_class == "serialization"
    assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"

    sentinel_new = object()
    sentinel_old = object()
    with redis_manager._SHARED_SYNC_LOCK:
        prev_client = redis_manager._SHARED_SYNC_CLIENT
        redis_manager._SHARED_SYNC_CLIENT = sentinel_new
    try:
        redis_manager.record_shared_sync_failure(TimeoutError("old timeout"), failed_client=sentinel_old)
        with redis_manager._SHARED_SYNC_LOCK:
            assert redis_manager._SHARED_SYNC_CLIENT is sentinel_new
    finally:
        with redis_manager._SHARED_SYNC_LOCK:
            redis_manager._SHARED_SYNC_CLIENT = prev_client
        redis_manager._SHARED_SYNC_BREAKER.record_success()


def test_telemetry_failure_never_breaks_http_response(monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated telemetry failure")

    monkeypatch.setattr(db_usage._get_tracker(), "record_local", boom)
    client = TestClient(main.app)
    resp = client.get("/api/market/status")
    assert resp.status_code == 200


def test_homepage_serves_without_redis_or_neon():
    redis_manager._SHARED_SYNC_BREAKER.record_failure(TimeoutError("redis down"))
    try:
        client = TestClient(main.app)
        resp = client.get("/")
        # 200 when frontend/dist exists, 503 if not built locally — never hangs or 500s.
        assert resp.status_code in (200, 503)
        assert client.get("/health").status_code == 200
    finally:
        redis_manager._SHARED_SYNC_BREAKER.record_success()


def test_neon_refresh_blocked_persistence_never_blocks_policy_or_snapshot(monkeypatch):
    """`conservation_policy()` and `provider_snapshot()` must never wait on flush I/O."""
    monitor = db_usage._neon_monitor
    entered_flush = threading.Event()
    release_flush = threading.Event()
    tracker = db_usage._get_tracker()

    def slow_flush(*_args, **_kwargs):
        entered_flush.set()
        release_flush.wait(timeout=2.0)
        return True

    monkeypatch.setattr(monitor, "_fetch", lambda: 123_456)
    monkeypatch.setattr(tracker, "_flush_locked", slow_flush)

    t = threading.Thread(target=monitor.refresh, daemon=True)
    t.start()
    assert entered_flush.wait(timeout=1.0)
    try:
        t0 = time.perf_counter()
        _ = db_usage.provider_snapshot()
        _ = db_usage.conservation_policy()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 50.0, f"policy/snapshot blocked for {elapsed_ms:.2f}ms"
    finally:
        release_flush.set()
        t.join(timeout=2.0)


def test_stale_client_failure_and_success_do_not_corrupt_active_breaker():
    active = object()
    obsolete = object()
    with redis_manager._SHARED_SYNC_LOCK:
        prev = redis_manager._SHARED_SYNC_CLIENT
        redis_manager._SHARED_SYNC_CLIENT = active
    try:
        redis_manager._SHARED_SYNC_BREAKER.record_success()
        redis_manager.record_shared_sync_failure(TimeoutError("old err"), failed_client=obsolete)
        assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"
        assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["failures"] == 0

        # Active client fails -> breaker opens; obsolete success must NOT close it.
        redis_manager.record_shared_sync_failure(TimeoutError("active err"), failed_client=active)
        assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "open"
        with redis_manager._SHARED_SYNC_LOCK:
            redis_manager._SHARED_SYNC_CLIENT = active
        redis_manager.record_shared_sync_success(client=obsolete)
        assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "open"
    finally:
        with redis_manager._SHARED_SYNC_LOCK:
            redis_manager._SHARED_SYNC_CLIENT = prev
        redis_manager._SHARED_SYNC_BREAKER.record_success()


def test_snapshot_includes_pending_and_inflight_totals(tmp_path):
    tracker = db_usage.UsageTracker(path=str(tmp_path / "u.json"))
    tracker.record_local(queries=7, result_bytes=700, requests=3)
    snap = tracker.snapshot()
    day, _ = tracker._period()
    assert snap["daily"][day]["queries"] == 7
    assert snap["daily"][day]["result_bytes"] == 700
    assert snap["daily"][day]["requests"] == 3


def test_async_redis_cache_serialization_and_epoch_accounting():
    import asyncio
    from core.cache import RedisCache
    from core.resources.usage_tracker import get_resource_tracker

    class _FakeAsyncClient:
        def __init__(self):
            self.closed = False

        async def get(self, _k):
            return "{bad-json"

        async def eval(self, *_args):
            return "epoch-abc"

        async def aclose(self):
            self.closed = True

    rc = RedisCache(url="rediss://default:x@sample.upstash.io:6379")
    rc._client = _FakeAsyncClient()
    rc._connected = True
    rc._last_ping_at = time.monotonic()

    async def run():
        ok, val = await rc.lookup("k")
        assert ok is True and val is None
        assert rc._connected is True  # malformed JSON must NOT disconnect Redis

        res = await rc.set("k", {"bad": object()})
        assert res is None
        assert rc._connected is True  # unserializable value must NOT disconnect Redis

        before = get_resource_tracker().snapshot()["redis"]["lua_executions"]
        e_ok, epoch = await rc.capture_write_epoch("ep")
        assert e_ok is True and epoch == "epoch-abc"
        after = get_resource_tracker().snapshot()["redis"]["lua_executions"]
        assert after == before + 1

    asyncio.run(run())


def test_obsolete_client_rejected_when_shared_client_is_none():
    obsolete = object()
    with redis_manager._SHARED_SYNC_LOCK:
        prev = redis_manager._SHARED_SYNC_CLIENT
        redis_manager._SHARED_SYNC_CLIENT = None
    try:
        # Circuit open + shared client None: obsolete success MUST NOT close breaker.
        redis_manager._SHARED_SYNC_BREAKER.record_failure(TimeoutError("down"))
        redis_manager.record_shared_sync_success(client=obsolete)
        assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "open"

        # Circuit closed + shared client None: obsolete failure MUST NOT open breaker.
        redis_manager._SHARED_SYNC_BREAKER.record_success()
        redis_manager.record_shared_sync_failure(TimeoutError("stale"), failed_client=obsolete)
        assert redis_manager._SHARED_SYNC_BREAKER.snapshot()["state"] == "closed"
    finally:
        with redis_manager._SHARED_SYNC_LOCK:
            redis_manager._SHARED_SYNC_CLIENT = prev
        redis_manager._SHARED_SYNC_BREAKER.record_success()


def test_concurrent_flush_record_snapshot_never_dips_or_double_counts(tmp_path):
    tracker = db_usage.UsageTracker(path=str(tmp_path / "conc.json"))
    day, _ = tracker._period()
    observed = []
    errors = []

    def writer():
        try:
            for _ in range(100):
                tracker.record_local(queries=1, result_bytes=10, requests=1)
        except Exception as exc:
            errors.append(exc)

    def flusher():
        try:
            for _ in range(10):
                tracker.flush()
                time.sleep(0.002)
        except Exception as exc:
            errors.append(exc)

    def reader():
        try:
            for _ in range(50):
                snap = tracker.snapshot()
                observed.append(snap["daily"].get(day, {}).get("queries", 0))
        except Exception as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=writer),
        threading.Thread(target=flusher),
        threading.Thread(target=flusher),
        threading.Thread(target=reader),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    assert not errors
    # Strictly non-decreasing across every concurrent snapshot.
    assert observed == sorted(observed), f"Snapshot dipped: {observed}"
    # Exact final total with zero lost or double-counted queries.
    assert tracker.snapshot()["daily"][day]["queries"] == 100
    assert tracker.current_snapshot()["day"]["queries"] == 100


def test_sync_capture_write_epoch_accounts_lua_command(monkeypatch):
    from core.resources.usage_tracker import get_resource_tracker

    class _EpochRedis:
        def eval(self, *_args):
            return "epoch-sync-1"

        def close(self):
            pass

    monkeypatch.setattr(cache_mod, "REDIS_URL", "rediss://default:x@sample.upstash.io:6379")
    monkeypatch.setattr(redis_manager, "get_shared_sync_redis_client", lambda _url=None: _EpochRedis())
    redis_manager._SHARED_SYNC_BREAKER.record_success()

    c = Cache(ttl_seconds=60, namespace="epoch-sync-test")
    before = get_resource_tracker().snapshot()["redis"]["lua_executions"]
    gen = c.capture_generation_sync("k")
    after = get_resource_tracker().snapshot()["redis"]["lua_executions"]
    assert gen.epoch == "epoch-sync-1"
    assert after == before + 1
