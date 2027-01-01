"""Phase 4/5 tests: async /health latency, bounded live cache, and DB pool checks."""

from __future__ import annotations

import inspect
import time

from fastapi.testclient import TestClient

import main
from core.cache import MemoryCache


def test_health_is_async_and_fast():
    assert inspect.iscoroutinefunction(main.health)
    client = TestClient(main.app)
    # Warm up TestClient once before measuring steady-state liveness latency.
    assert client.get("/health").status_code == 200
    timings_ms = []
    for _ in range(10):
        t0 = time.perf_counter()
        resp = client.get("/health")
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
    timings_ms.sort()
    p95_ms = timings_ms[int(len(timings_ms) * 0.95)]
    assert p95_ms < 100.0, f"/health p95 was {p95_ms:.2f}ms"


def test_live_price_cache_is_bounded():
    assert isinstance(main._live_price_cache, MemoryCache)
    assert main._live_price_cache.max_size <= 500


def test_default_db_probe_caches_within_ttl(monkeypatch):
    from core import worker_runtime

    calls = 0

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _stmt):
            nonlocal calls
            calls += 1

    class FakeEngine:
        def connect(self):
            return FakeConn()

    monkeypatch.setenv("READY_DB_PROBE_TTL_SECONDS", "30")
    monkeypatch.setattr(worker_runtime, "_DB_PROBE_CACHE", None)
    import db.database
    monkeypatch.setattr(db.database, "sync_engine", FakeEngine())

    assert worker_runtime.default_db_probe() == (True, "ok")
    assert worker_runtime.default_db_probe() == (True, "ok")
    assert worker_runtime.default_db_probe() == (True, "ok")
    assert calls == 1


def test_default_db_probe_single_flight_concurrent(monkeypatch):
    import threading
    import time
    from core import worker_runtime

    calls = 0
    lock = threading.Lock()

    class SlowConn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _stmt):
            nonlocal calls
            time.sleep(0.05)
            with lock:
                calls += 1

    class SlowEngine:
        def connect(self):
            return SlowConn()

    monkeypatch.setenv("READY_DB_PROBE_TTL_SECONDS", "30")
    monkeypatch.setattr(worker_runtime, "_DB_PROBE_CACHE", None)
    import db.database
    monkeypatch.setattr(db.database, "sync_engine", SlowEngine())

    results = []

    def hit():
        results.append(worker_runtime.default_db_probe())

    threads = [threading.Thread(target=hit) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 8
    assert all(r == (True, "ok") for r in results)
    assert calls == 1
