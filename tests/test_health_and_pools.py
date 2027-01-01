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
