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
