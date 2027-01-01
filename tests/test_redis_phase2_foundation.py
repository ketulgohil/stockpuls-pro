"""Phase 2 tests: Redis URL validation, error classification, circuit breaker,
and db_usage command amplification benchmark (idle flush skips Redis completely).
"""

from __future__ import annotations

import ssl

from core.db_usage import UsageTracker
from core.resources.redis_manager import (
    CircuitBreaker,
    classify_redis_error,
    validate_redis_url,
)


def test_validate_redis_url_enforces_tls_for_upstash():
    insecure = validate_redis_url("redis://default:secret@sample.upstash.io:6379")
    assert insecure.valid is False
    assert insecure.reason == "upstash_requires_tls"

    secure = validate_redis_url("rediss://default:secret@sample.upstash.io:6379")
    assert secure.valid is True
    assert secure.is_tls is True
    assert secure.is_upstash is True

    local = validate_redis_url("redis://localhost:6379/0")
    assert local.valid is True
    assert local.is_upstash is False

    missing = validate_redis_url("")
    assert missing.valid is False
    assert missing.reason == "missing_url"


def test_classify_redis_error_categories():
    assert classify_redis_error(Exception("WRONGPASS invalid username-password")) == "auth"
    assert classify_redis_error(ssl.SSLError("certificate verify failed")) == "tls"
    assert classify_redis_error(OSError("nodename nor servname provided")) == "dns"
    assert classify_redis_error(TimeoutError("socket timed out")) == "timeout"
    assert classify_redis_error(Exception("max requests limit exceeded")) == "rate_limit"
    assert classify_redis_error(ConnectionError("connection reset by peer")) == "connection"


def test_circuit_breaker_opens_and_recovers():
    breaker = CircuitBreaker("test", base_delay=0.5, max_delay=4.0, log_interval_seconds=60.0)
    assert breaker.is_open() is False
    assert breaker.record_failure(TimeoutError("timed out")) == "timeout"
    assert breaker.is_open() is True
    snap = breaker.snapshot()
    assert snap["failures"] == 1
    assert snap["last_error_class"] == "timeout"
    breaker.record_success()
    assert breaker.is_open() is False
    assert breaker.snapshot()["failures"] == 0


def test_usage_tracker_skips_redis_when_no_pending_deltas(tmp_path):
    """Benchmark: 100 idle flush cycles must execute 0 Redis EVAL commands."""
    calls = []

    class CountingRedis:
        def eval(self, _script, numkeys, *args):
            calls.append((numkeys, args))
            return [0] * (numkeys * 3)

    tracker = UsageTracker(path=str(tmp_path / "db_usage.json"), redis_client=CountingRedis())
    for _ in range(100):
        tracker.flush()
    assert len(calls) == 0

    # Recording 500 queries locally still produces 0 Redis calls until flush().
    for _ in range(500):
        tracker.record_local(queries=1, result_bytes=100)
    assert len(calls) == 0

    # One batched flush sends the aggregated delta instead of 500 per-query writes.
    tracker.flush()
    assert len(calls) <= 2  # >=99.6% reduction vs 500 per-query writes!
