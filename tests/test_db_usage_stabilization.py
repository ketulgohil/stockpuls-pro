"""Regression coverage for request-scoped and durable database usage telemetry."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import copy_context
from datetime import datetime, timezone
import json
import threading
import time

import pytest


def test_request_usage_counts_queries_and_result_bytes_without_global_double_count(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage
    from core.cache import record_db_query, record_db_result_bytes

    db_usage.reset_for_tests()
    token = db_usage.start_request()
    record_db_query("engine", result_bytes=7)
    record_db_result_bytes(11)
    usage = db_usage.end_request(token)

    assert usage == {"queries": 1, "result_bytes": 18}
    assert db_usage.request_metrics_snapshot()["queries_sum"] == 1
    assert db_usage.request_metrics_snapshot()["requests"] == 1


def test_context_request_usage_propagates_into_threadpool_and_isolated_between_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage
    from core.cache import record_db_query

    db_usage.reset_for_tests()
    with ThreadPoolExecutor(max_workers=1) as pool:
        token = db_usage.start_request()
        pool.submit(copy_context().run, record_db_query, "sync-endpoint").result()
        first = db_usage.end_request(token)
        token = db_usage.start_request()
        second = db_usage.end_request(token)
    assert first["queries"] == 1
    assert second["queries"] == 0
    assert db_usage.request_metrics_snapshot()["queries_sum"] == 1


def test_durable_usage_reloads_and_rolls_over_utc_day_and_month(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage
    from core.cache import record_db_query

    db_usage.reset_for_tests()
    db_usage.set_usage_clock_for_tests(datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc))
    record_db_query("one", result_bytes=5)
    db_usage.flush_usage()
    reloaded = db_usage.UsageTracker(path=str(tmp_path / "usage.json"))
    assert reloaded.snapshot()["daily"]["2026-01-31"]["queries"] == 1
    assert reloaded.snapshot()["monthly"]["2026-01"]["result_bytes"] == 5
    db_usage.set_usage_clock_for_tests(datetime(2026, 2, 1, 0, 1, tzinfo=timezone.utc))
    record_db_query("two", result_bytes=9)
    db_usage.flush_usage()
    data = json.loads((tmp_path / "usage.json").read_text())
    assert data["daily"]["2026-02-01"]["queries"] == 1
    assert data["monthly"]["2026-02"]["result_bytes"] == 9
    db_usage.set_usage_clock_for_tests(None)


def test_durable_usage_updates_are_thread_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage
    from core.cache import record_db_query

    db_usage.reset_for_tests()
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: record_db_query("parallel"), range(200)))
    db_usage.flush_usage()
    assert db_usage.usage_snapshot()["day"]["queries"] == 200


def test_usage_counters_coordinate_trackers_and_restore_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage

    class SharedRedis:
        def __init__(self):
            self.values = {}
            self.lock = threading.Lock()
            self.fail_before = False
            self.fail_after = False
            self.evaluations = 0

        def eval(self, _script, numkeys, *args):
            with self.lock:
                self.evaluations += 1
                if self.fail_before:
                    self.fail_before = False
                    raise ConnectionError("offline before execution")
                keys = args[:numkeys]
                checkpoint = args[numkeys:numkeys + 6]
                delta = args[numkeys + 6:numkeys + 12]
                results = []
                for period_index, key in enumerate(keys):
                    values = self.values.setdefault(key, {})
                    result = {}
                    for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                        checkpoint_value = int(checkpoint[period_index * 3 + field_index])
                        delta_value = int(delta[period_index * 3 + field_index])
                        values[field] = max(int(values.get(field, 0)), checkpoint_value) + delta_value
                        result[field] = values[field]
                    results.append(result)
                if self.fail_after:
                    self.fail_after = False
                    raise ConnectionError("reply lost after execution")
                return results

    redis = SharedRedis()
    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    first = db_usage.UsageTracker(path=str(tmp_path / "usage.json"), clock=lambda: now,
                                  redis_client=redis)
    second = db_usage.UsageTracker(path=str(tmp_path / "usage.json"), clock=lambda: now,
                                   redis_client=redis)
    first.add(queries=2, result_bytes=7)
    second.add(queries=3, result_bytes=11)
    first.add_request({})
    second.add_request({})
    first.flush()
    assert first.current_snapshot()["day"] == {
        "queries": 5, "result_bytes": 18, "requests": 2,
    }
    assert first.current_snapshot()["month"] == {
        "queries": 5, "result_bytes": 18, "requests": 2,
    }
    first.flush()
    reloaded = db_usage.UsageTracker(path=str(tmp_path / "usage.json"), clock=lambda: now,
                                     redis_client=redis)
    assert reloaded.current_snapshot()["day"] == {
        "queries": 5, "result_bytes": 18, "requests": 2,
    }
    assert reloaded.current_snapshot()["month"] == {
        "queries": 5, "result_bytes": 18, "requests": 2,
    }
    assert redis.evaluations >= 8


def test_usage_counter_file_fallback_coordinates_trackers(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage

    path = str(tmp_path / "fallback.json")
    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    first = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=None)
    second = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=None)
    first.add(queries=2, result_bytes=7)
    second.add(queries=3, result_bytes=11)
    first.add_request({})
    second.add_request({})
    restored = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=None).current_snapshot()
    assert restored["day"] == {
        "queries": 5, "result_bytes": 18, "requests": 2,
    }
    assert restored["month"] == restored["day"]


def test_configured_redis_outage_fallback_reconciles_on_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage

    class RedisFake:
        def __init__(self):
            self.values = {}
            self.lock = threading.Lock()
            self.fail = True
            self.evaluations = 0

        def eval(self, _script, numkeys, *args):
            self.evaluations += 1
            if self.fail:
                raise ConnectionError("offline")
            with self.lock:
                keys = args[:numkeys]
                checkpoint, delta = args[numkeys:numkeys + 6], args[numkeys + 6:numkeys + 12]
                results = []
                for period_index, key in enumerate(keys):
                    values = self.values.setdefault(key, {})
                    current = {}
                    for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                        index = period_index * 3 + field_index
                        values[field] = max(values.get(field, 0), int(checkpoint[index])) + int(delta[index])
                        current[field] = values[field]
                    results.append(current)
                return results

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    redis = RedisFake()
    tracker = db_usage.UsageTracker(path=str(tmp_path / "outage.json"),
                                    clock=lambda: now, redis_client=redis)
    tracker.add(queries=2, result_bytes=9)
    tracker.add_request({})
    redis.fail = False
    tracker.redis_client = redis
    tracker.flush()
    snapshot = tracker.current_snapshot()
    assert snapshot["day"] == {"queries": 2, "result_bytes": 9, "requests": 1}
    assert snapshot["month"] == snapshot["day"]
    assert redis.evaluations >= 2


def test_redis_applied_but_reply_lost_is_not_counted_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage

    class LostReplyRedis:
        def __init__(self):
            self.values = {}
            self.lock = threading.Lock()
            self.lose_reply = False
            self.evaluations = 0
            self.applied = set()

        def eval(self, _script, numkeys, *args):
            with self.lock:
                self.evaluations += 1
                keys = args[:numkeys]
                checkpoint, delta = args[numkeys:numkeys + 6], args[numkeys + 6:numkeys + 12]
                operation = args[numkeys + 12]
                apply = operation not in self.applied
                if operation:
                    self.applied.add(operation)
                output = []
                for p, key in enumerate(keys):
                    current = self.values.setdefault(key, {})
                    result = {}
                    for f, field in enumerate(("queries", "result_bytes", "requests")):
                        index = p * 3 + f
                        current[field] = max(current.get(field, 0), int(checkpoint[index])) + (
                            int(delta[index]) if apply else 0
                        )
                        result[field] = current[field]
                    output.append(result)
                if self.lose_reply:
                    self.lose_reply = False
                    raise ConnectionError("reply lost")
                return output

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    redis = LostReplyRedis()
    path = str(tmp_path / "lost-reply.json")
    tracker = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    redis.lose_reply = True
    tracker.add(queries=2, result_bytes=9)
    tracker.redis_client = redis
    tracker.flush()
    snapshot = tracker.current_snapshot()
    assert snapshot["day"] == {"queries": 2, "result_bytes": 9, "requests": 0}
    assert snapshot["month"] == snapshot["day"]
    assert redis.evaluations >= 2


def test_stale_tracker_cannot_overwrite_newer_provider_checkpoint(tmp_path, monkeypatch):
    path = tmp_path / "provider-race.json"
    monkeypatch.setenv("DB_USAGE_PATH", str(path))
    from core import db_usage

    first = db_usage.UsageTracker(path=str(path))
    first.data["neon_provider"] = {
        "provider_bytes": 950,
        "observed_at": "2026-06-07T12:00:00+00:00",
    }
    first.flush()

    stale = db_usage.UsageTracker(path=str(path))
    current = db_usage.UsageTracker(path=str(path))
    current.data["neon_provider"] = {
        "provider_bytes": 975,
        "observed_at": "2026-06-07T12:01:00+00:00",
    }
    current.flush()

    stale.add(queries=1)
    persisted = json.loads(path.read_text())
    assert persisted["neon_provider"] == {
        "provider_bytes": 975,
        "observed_at": "2026-06-07T12:01:00+00:00",
    }


def test_redis_increment_survives_later_outage_file_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "999")
    from core import db_usage

    class RedisFake:
        def __init__(self):
            self.values = {}
            self.fail = False

        def eval(self, _script, numkeys, *args):
            if self.fail:
                raise ConnectionError("offline")
            keys = args[:numkeys]
            checkpoint = args[numkeys:numkeys + 6]
            delta = args[numkeys + 6:numkeys + 12]
            result = []
            for period_index, key in enumerate(keys):
                values = self.values.setdefault(key, {})
                entry = {}
                for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                    index = period_index * 3 + field_index
                    values[field] = (
                        max(int(values.get(field, 0)), int(checkpoint[index]))
                        + int(delta[index])
                    )
                    entry[field] = values[field]
                result.append(entry)
            return result

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    path = str(tmp_path / "redis-fallback.json")
    redis = RedisFake()
    tracker = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    tracker.last_flush = db_usage.time.monotonic()

    tracker.add(queries=2, result_bytes=9)
    assert not (tmp_path / "redis-fallback.json").exists()

    redis.fail = True
    tracker.add(queries=3, result_bytes=11)

    persisted = json.loads((tmp_path / "redis-fallback.json").read_text())
    expected = {"queries": 5, "result_bytes": 20, "requests": 0}
    assert persisted["daily"]["2026-06-07"] == expected
    assert persisted["monthly"]["2026-06"] == expected

    redis.fail = False
    tracker.redis_client = redis
    assert tracker.current_snapshot()["day"] == expected
    tracker.flush()
    recovered = json.loads((tmp_path / "redis-fallback.json").read_text())
    assert recovered["daily"]["2026-06-07"] == expected
    assert recovered["monthly"]["2026-06"] == expected


def test_usage_redis_keys_are_environment_isolated(tmp_path, monkeypatch):
    from core import db_usage

    tracker = db_usage.UsageTracker(path=str(tmp_path / "usage.json"), redis_client=None)
    monkeypatch.setenv("REDIS_KEY_PREFIX", "stockpulse:staging")
    staging_key = tracker._redis_key("daily", "2026-06-07")
    monkeypatch.setenv("REDIS_KEY_PREFIX", "stockpulse:production")
    production_key = tracker._redis_key("daily", "2026-06-07")

    assert staging_key == "stockpulse:staging:db-usage:v1:daily:2026-06-07"
    assert production_key == "stockpulse:production:db-usage:v1:daily:2026-06-07"
    assert staging_key != production_key


def test_conservation_policy_never_refreshes_provider_on_request_path(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    from core import db_usage

    db_usage.reset_for_tests()
    refresh_called = False

    def fail_refresh():
        nonlocal refresh_called
        refresh_called = True
        raise AssertionError("provider refresh must run only in the worker")

    monkeypatch.setattr(db_usage._neon_monitor, "refresh", fail_refresh)
    assert db_usage.conservation_policy()["level"] == "normal"
    assert refresh_called is False


def test_request_telemetry_only_updates_local_state_and_enqueues_persistence(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage

    db_usage.reset_for_tests()
    tracker = db_usage._get_tracker()
    enqueued = []
    monkeypatch.setattr(db_usage, "_enqueue_telemetry_persist", enqueued.append)
    monkeypatch.setattr(
        tracker,
        "_apply_deltas",
        lambda *_args: pytest.fail("request telemetry must not perform persistence"),
    )

    db_usage.record_query(17)
    db_usage.record_result_bytes(5)

    assert enqueued == [tracker, tracker]
    assert db_usage.usage_snapshot()["day"]["queries"] == 1
    assert db_usage.usage_snapshot()["day"]["result_bytes"] == 22


def test_pending_deltas_combine_workers_and_recover_after_partial_redis_failure(tmp_path):
    from core import db_usage

    class PendingDeltaRedis:
        def __init__(self):
            self.values = {}
            self.applied = set()
            self.fail_after_apply = False
            self.lock = threading.Lock()

        def eval(self, _script, numkeys, *args):
            with self.lock:
                keys = args[:numkeys]
                checkpoint = args[numkeys:numkeys + 6]
                delta = args[numkeys + 6:numkeys + 12]
                operation = args[numkeys + 12] if len(args) > numkeys + 12 else ""
                first_application = operation not in self.applied
                if operation:
                    self.applied.add(operation)
                results = []
                for period_index, key in enumerate(keys):
                    values = self.values.setdefault(key, {})
                    entry = {}
                    for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                        index = period_index * 3 + field_index
                        current = max(
                            int(values.get(field, 0)), int(checkpoint[index])
                        )
                        if first_application:
                            current += int(delta[index])
                        values[field] = current
                        entry[field] = current
                    results.append(entry)
                if self.fail_after_apply:
                    self.fail_after_apply = False
                    raise ConnectionError("reply lost after atomic apply")
                return results

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    path = str(tmp_path / "pending-deltas.json")
    redis = PendingDeltaRedis()
    first = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    second = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)

    first.record_local(queries=10)
    second.record_local(queries=20)
    first.flush()
    second.flush()

    assert redis.values[first._redis_key("daily", "2026-06-07")]["queries"] == 30

    redis.fail_after_apply = True
    third = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    third.record_local(queries=5)
    third.flush()
    third.redis_client = redis
    third.flush()

    assert redis.values[third._redis_key("daily", "2026-06-07")]["queries"] == 35
    persisted = json.loads((tmp_path / "pending-deltas.json").read_text())
    assert persisted["daily"]["2026-06-07"]["queries"] == 35


def test_snapshot_does_not_reapply_pending_queries_or_contact_redis(tmp_path):
    from core import db_usage

    class Redis:
        def __init__(self):
            self.values = {}
            self.operations = set()
            self.calls = 0

        def eval(self, _script, numkeys, *args):
            self.calls += 1
            keys = args[:numkeys]
            increments = args[numkeys + 6:numkeys + 12]
            operation = args[numkeys + 12]
            apply = operation not in self.operations
            if operation:
                self.operations.add(operation)
            result = []
            for index, key in enumerate(keys):
                values = self.values.setdefault(key, {})
                for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                    if apply:
                        values[field] = values.get(field, 0) + int(
                            increments[index * 3 + field_index]
                        )
                result.append(dict(values))
            return result

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    redis = Redis()
    tracker = db_usage.UsageTracker(
        path=str(tmp_path / "usage.json"), clock=lambda: now, redis_client=redis,
    )
    tracker.record_local(queries=10)
    assert tracker.current_snapshot()["day"]["queries"] == 10
    assert redis.calls == 0
    tracker.flush()
    assert tracker.current_snapshot()["day"]["queries"] == 10
    assert redis.values[tracker._redis_key("daily", "2026-06-07")]["queries"] == 10


def test_pending_operation_retries_with_same_id_when_redis_reply_and_file_fail(
    tmp_path, monkeypatch
):
    from core import db_usage

    class Redis:
        def __init__(self):
            self.values = {}
            self.operations = set()
            self.lose_reply = True

        def eval(self, _script, numkeys, *args):
            operation = args[numkeys + 12]
            apply = operation not in self.operations
            if operation:
                self.operations.add(operation)
            results = []
            for index, key in enumerate(args[:numkeys]):
                values = self.values.setdefault(key, {})
                for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                    values[field] = max(
                        values.get(field, 0),
                        int(args[numkeys + index * 3 + field_index]),
                    ) + (
                        int(args[numkeys + 6 + index * 3 + field_index])
                        if apply else 0
                    )
                results.append(dict(values))
            if self.lose_reply:
                self.lose_reply = False
                raise ConnectionError("reply lost after applying operation")
            return results

    redis = Redis()
    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    tracker = db_usage.UsageTracker(
        path=str(tmp_path / "usage.json"), clock=lambda: now, redis_client=redis,
    )
    tracker.record_local(queries=10)

    @contextmanager
    def unavailable_file():
        raise OSError("checkpoint unavailable")
        yield

    original_lock = tracker._file_lock
    monkeypatch.setattr(tracker, "_file_lock", unavailable_file)
    tracker.flush()
    assert tracker.current_snapshot()["day"]["queries"] == 10
    monkeypatch.setattr(tracker, "_file_lock", original_lock)
    tracker.redis_client = redis
    tracker.flush()
    assert redis.values[tracker._redis_key("daily", "2026-06-07")]["queries"] == 10
    assert tracker.current_snapshot()["day"]["queries"] == 10


@pytest.mark.parametrize("flush_order", [("healthy", "outage"), ("outage", "healthy")])
def test_healthy_and_outage_workers_reconcile_without_losing_deltas(
    tmp_path, flush_order
):
    from core import db_usage

    class Redis:
        def __init__(self):
            self.values = {}
            self.operations = set()
            self.offline = False

        def eval(self, _script, numkeys, *args):
            if self.offline:
                raise ConnectionError("Redis unavailable")
            keys = args[:numkeys]
            increments = args[numkeys + 6:numkeys + 12]
            operation = args[numkeys + 12]
            apply = operation not in self.operations
            if operation:
                self.operations.add(operation)
            result = []
            for index, key in enumerate(keys):
                values = self.values.setdefault(key, {})
                for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                    if apply:
                        values[field] = values.get(field, 0) + int(
                            increments[index * 3 + field_index]
                        )
                result.append(dict(values))
            return result

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    path = str(tmp_path / "usage.json")
    redis = Redis()
    healthy = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    outage = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    healthy.record_local(queries=10)
    healthy.flush()
    redis.offline = True
    outage.record_local(queries=20)
    outage.flush()
    redis.offline = False
    outage.redis_client = redis
    trackers = {"healthy": healthy, "outage": outage}
    for name in flush_order:
        trackers[name].flush()
    for tracker in (healthy, outage):
        tracker.flush()
    assert redis.values[healthy._redis_key("daily", "2026-06-07")]["queries"] == 30
    assert json.loads((tmp_path / "usage.json").read_text())["daily"]["2026-06-07"]["queries"] == 30


def test_file_checkpoint_baseline_and_pending_replay_survive_redis_reset(tmp_path):
    from core import db_usage

    class Redis:
        def __init__(self):
            self.values = {}
            self.applied = set()
            self.offline = False

        def eval(self, _script, numkeys, *args):
            if self.offline:
                raise ConnectionError("offline")
            operation = args[numkeys + 12]
            apply = operation not in self.applied
            if operation:
                self.applied.add(operation)
            result = []
            for index, key in enumerate(args[:numkeys]):
                fields = self.values.setdefault(key, {})
                for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                    fields[field] = max(
                        fields.get(field, 0),
                        int(args[numkeys + index * 3 + field_index]),
                    ) + (
                        int(args[numkeys + 6 + index * 3 + field_index])
                        if apply else 0
                    )
                result.append(dict(fields))
            return result

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    redis = Redis()
    path = str(tmp_path / "usage.json")
    healthy = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    healthy.record_local(queries=10)
    healthy.flush()
    outage = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    redis.offline = True
    outage.record_local(queries=20)
    outage.flush()
    redis.values.clear()
    redis.applied.clear()
    redis.offline = False
    outage.redis_client = redis
    outage.flush()
    assert redis.values[outage._redis_key("daily", "2026-06-07")]["queries"] == 30
    assert json.loads((tmp_path / "usage.json").read_text())["daily"]["2026-06-07"]["queries"] == 30


def test_conservation_policy_does_not_call_redis(tmp_path, monkeypatch):
    from core import db_usage

    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_DAILY_RESULT_BYTES_QUOTA", "100")
    db_usage.reset_for_tests()
    tracker = db_usage._get_tracker()
    tracker.record_local(result_bytes=80)

    class NoNetwork:
        def eval(self, *_args):
            pytest.fail("policy snapshot contacted Redis")

    tracker.redis_client = NoNetwork()
    assert db_usage.conservation_policy()["level"] == "conservation"


def test_policy_returns_local_usage_while_background_redis_flush_is_blocked(
    tmp_path, monkeypatch
):
    from core import db_usage

    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_DAILY_RESULT_BYTES_QUOTA", "100")
    db_usage.reset_for_tests()
    tracker = db_usage._get_tracker()
    started = threading.Event()
    release = threading.Event()

    class SlowRedis:
        def eval(self, _script, numkeys, *args):
            started.set()
            release.wait(timeout=2)
            return [{"queries": 0, "result_bytes": 80, "requests": 0}] * numkeys

    tracker.redis_client = SlowRedis()
    tracker.record_local(result_bytes=80)
    worker = threading.Thread(target=tracker.flush)
    worker.start()
    assert started.wait(timeout=1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        policy = pool.submit(db_usage.conservation_policy)
        time.sleep(0.05)
        completed_before_redis = policy.done()
        release.set()
        result = policy.result(timeout=2)
    worker.join(timeout=2)
    assert completed_before_redis
    assert result["level"] == "conservation"


def test_healthy_direct_write_then_mixed_file_outage_keeps_all_operations(tmp_path):
    from core import db_usage

    class Redis:
        def __init__(self):
            self.values = {}
            self.operations = set()
            self.offline = False

        def eval(self, _script, numkeys, *args):
            if self.offline:
                raise ConnectionError("offline")
            operation = args[numkeys + 12]
            apply = operation not in self.operations
            if operation:
                self.operations.add(operation)
            result = []
            for index, key in enumerate(args[:numkeys]):
                entry = self.values.setdefault(key, {})
                for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                    entry[field] = max(
                        entry.get(field, 0),
                        int(args[numkeys + index * 3 + field_index]),
                    ) + (
                        int(args[numkeys + 6 + index * 3 + field_index])
                        if apply else 0
                    )
                result.append(dict(entry))
            return result

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    path = str(tmp_path / "usage.json")
    redis = Redis()
    a = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    b = db_usage.UsageTracker(path=path, clock=lambda: now, redis_client=redis)
    a.last_flush = db_usage.time.monotonic()
    a.add(queries=10)
    redis.offline = True
    b.add(queries=20)
    a.add(queries=3)
    redis.offline = False
    a.redis_client = redis
    b.redis_client = redis
    b.flush()
    a.flush()
    assert redis.values[a._redis_key("daily", "2026-06-07")]["queries"] == 33
    assert json.loads((tmp_path / "usage.json").read_text())["daily"]["2026-06-07"]["queries"] == 33


def test_neon_refresh_does_not_hold_policy_lock_during_slow_provider_fetch(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    from core import db_usage

    db_usage.reset_for_tests()
    monitor = db_usage._neon_monitor
    with monitor.lock:
        monitor.cached = 100
        monitor.cached_at = db_usage.time.monotonic()
    started = threading.Event()
    release = threading.Event()

    def slow_fetch():
        started.set()
        release.wait(timeout=2)
        return 100

    monkeypatch.setattr(monitor, "_fetch", slow_fetch)
    refresh_thread = threading.Thread(target=monitor.refresh)
    refresh_thread.start()
    assert started.wait(timeout=1)

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(db_usage.conservation_policy) for _ in range(5)]
        time.sleep(0.1)
        policies_finished_before_provider = all(future.done() for future in futures)
        release.set()
        policies = [future.result(timeout=2) for future in futures]
    refresh_thread.join(timeout=2)

    assert policies_finished_before_provider
    assert all(policy["ratio"] == pytest.approx(0.1) for policy in policies)


def test_telemetry_worker_accounts_each_queue_item_and_flushes_without_new_activity(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0.05")
    from core import db_usage

    tracker = db_usage.UsageTracker(path=str(tmp_path / "queue.json"))
    calls = []
    original_flush = tracker._flush_locked

    def counted_flush(*args, **kwargs):
        calls.append(True)
        return original_flush(*args, **kwargs)

    monkeypatch.setattr(tracker, "_flush_locked", counted_flush)
    tracker.last_flush = db_usage.time.monotonic()
    tracker.record_local(queries=1)
    db_usage._enqueue_telemetry_persist(tracker)
    db_usage._enqueue_telemetry_persist(tracker)

    deadline = db_usage.time.monotonic() + 2
    while db_usage.time.monotonic() < deadline and (
        db_usage._telemetry_queue.unfinished_tasks
        or not calls
        or not (tmp_path / "queue.json").exists()
    ):
        time.sleep(0.02)

    assert db_usage._telemetry_queue.unfinished_tasks == 0
    assert calls
    assert json.loads((tmp_path / "queue.json").read_text())["daily"][
        datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ]["queries"] == 1


def test_shutdown_flush_and_utc_rollover_persist_all_pending_periods(tmp_path):
    from core import db_usage

    first_time = datetime(2026, 6, 30, 23, 59, tzinfo=timezone.utc)
    second_time = datetime(2026, 7, 1, 0, 1, tzinfo=timezone.utc)
    current = [first_time]
    tracker = db_usage.UsageTracker(
        path=str(tmp_path / "rollover.json"),
        clock=lambda: current[0],
        redis_client=None,
    )
    tracker.record_local(queries=3)
    current[0] = second_time
    tracker.record_local(queries=2)
    tracker.flush()

    persisted = json.loads((tmp_path / "rollover.json").read_text())
    assert persisted["daily"]["2026-06-30"]["queries"] == 3
    assert persisted["daily"]["2026-07-01"]["queries"] == 2
    assert persisted["monthly"]["2026-06"]["queries"] == 3
    assert persisted["monthly"]["2026-07"]["queries"] == 2


class _RolloverRedis:
    """Model the dynamic argument layout while requiring a dynamic Lua script."""

    def __init__(self):
        self.values = {}
        self.operations = set()
        self.calls = []
        self.offline = False

    def eval(self, script, numkeys, *args):
        if self.offline:
            raise ConnectionError("Redis offline")
        assert "for period = 1, #KEYS do" in script
        assert "ARGV[2 * #KEYS * #fields + 1]" in script
        assert "ARGV[#KEYS * #fields + index]" in script
        keys = args[:numkeys]
        width = 3 * numkeys
        checkpoints = args[numkeys:numkeys + width]
        increments = args[numkeys + width:numkeys + 2 * width]
        operation = args[numkeys + 2 * width]
        assert len(args) == numkeys + 2 * width + 1
        apply = not operation or operation not in self.operations
        if operation:
            self.operations.add(operation)
        result = []
        for position, key in enumerate(keys):
            values = self.values.setdefault(key, {})
            for field_index, field in enumerate(("queries", "result_bytes", "requests")):
                index = position * 3 + field_index
                values[field] = max(
                    values.get(field, 0), int(checkpoints[index])
                ) + (int(increments[index]) if apply else 0)
                result.append(values[field])
        self.calls.append((numkeys, operation))
        return result


@pytest.mark.parametrize(
    ("before", "after", "expected_months"),
    [
        (datetime(2026, 6, 7, 23, 59, tzinfo=timezone.utc),
         datetime(2026, 6, 8, 0, 1, tzinfo=timezone.utc), {"2026-06": 5}),
        (datetime(2026, 6, 30, 23, 59, tzinfo=timezone.utc),
         datetime(2026, 7, 1, 0, 1, tzinfo=timezone.utc),
         {"2026-06": 3, "2026-07": 2}),
    ],
)
def test_redis_pending_rollover_with_single_key_batch(
    tmp_path, before, after, expected_months
):
    from core import db_usage

    redis = _RolloverRedis()
    current = [before]
    tracker = db_usage.UsageTracker(
        path=str(tmp_path / "usage.json"), clock=lambda: current[0],
        redis_client=redis,
    )
    tracker.record_local(queries=3)
    current[0] = after
    tracker.record_local(queries=2)
    tracker.flush()
    day_before, day_after = before.strftime("%Y-%m-%d"), after.strftime("%Y-%m-%d")
    assert redis.values[tracker._redis_key("daily", day_before)]["queries"] == 3
    assert redis.values[tracker._redis_key("daily", day_after)]["queries"] == 2
    for month, expected in expected_months.items():
        assert redis.values[tracker._redis_key("monthly", month)]["queries"] == expected
    if before.month == after.month:
        assert any(count == 1 and operation for count, operation in redis.calls)


@pytest.mark.parametrize(
    ("before_day", "after_day", "monthly"),
    [
        ("2026-06-07", "2026-06-08", {"2026-06": 5}),
        ("2026-06-30", "2026-07-01", {"2026-06": 3, "2026-07": 2}),
    ],
)
def test_replay_persisted_rollover_journal(tmp_path, before_day, after_day, monthly):
    from core import db_usage

    before = datetime.fromisoformat(before_day + "T23:59:00+00:00")
    after = datetime.fromisoformat(after_day + "T00:01:00+00:00")
    current = [before]
    path = tmp_path / "usage.json"
    redis = _RolloverRedis()
    redis.offline = True
    offline = db_usage.UsageTracker(
        path=str(path), clock=lambda: current[0], redis_client=redis,
    )
    offline.record_local(queries=3)
    current[0] = after
    offline.record_local(queries=2)
    offline.flush()
    journal = json.loads(path.read_text())["_usage_operations"]
    if before.month == after.month:
        assert any(len(operation["periods"]) == 1 for operation in journal.values())
    redis.offline = False
    recovered = db_usage.UsageTracker(
        path=str(path), clock=lambda: current[0], redis_client=redis,
    )
    recovered.flush()
    recovered.flush()
    assert redis.values[recovered._redis_key("daily", before_day)]["queries"] == 3
    assert redis.values[recovered._redis_key("daily", after_day)]["queries"] == 2
    for month, expected in monthly.items():
        assert redis.values[recovered._redis_key("monthly", month)]["queries"] == expected
    assert not json.loads(path.read_text()).get("_usage_operations")


def test_concurrent_trackers_keep_daily_and_monthly_totals(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage

    class AtomicRedis:
        def __init__(self):
            self.values = {}
            self.lock = threading.Lock()
            self.evaluations = 0

        def eval(self, _script, numkeys, *args):
            with self.lock:
                self.evaluations += 1
                keys = args[:numkeys]
                checkpoint, delta = args[numkeys:numkeys + 6], args[numkeys + 6:numkeys + 12]
                result = []
                for p, key in enumerate(keys):
                    values = self.values.setdefault(key, {})
                    current = {}
                    for f, field in enumerate(("queries", "result_bytes", "requests")):
                        index = p * 3 + f
                        values[field] = max(values.get(field, 0), int(checkpoint[index])) + int(delta[index])
                        current[field] = values[field]
                    result.append(current)
                return result

    now = datetime(2026, 6, 7, 12, tzinfo=timezone.utc)
    redis = AtomicRedis()
    trackers = [db_usage.UsageTracker(path=str(tmp_path / "parallel.json"),
                                      clock=lambda: now, redis_client=redis) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: trackers[i % 2].add(queries=1, result_bytes=3), range(100)))
        list(pool.map(lambda i: trackers[i % 2].add_request({}), range(100)))
    for tracker in trackers:
        tracker.flush()
    snapshot = trackers[0].current_snapshot()
    expected = {"queries": 100, "result_bytes": 300, "requests": 100}
    assert snapshot["day"] == expected
    assert snapshot["month"] == expected
    assert redis.evaluations >= 200


def test_tracker_directory_creation_failure_does_not_break_recording(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage
    from core.cache import record_db_query, record_db_result_bytes

    db_usage.reset_for_tests()
    tracker = db_usage._get_tracker()
    from pathlib import Path
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("denied")))
    token = db_usage.start_request()
    record_db_query("sync", result_bytes=4)
    record_db_result_bytes(5)
    result = db_usage.end_request(token)

    assert result == {"queries": 1, "result_bytes": 9}
    assert db_usage.request_metrics_snapshot()["queries_sum"] == 1


def test_neon_provider_parsing_and_safe_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core.db_usage import NeonQuotaMonitor
    from core import db_usage

    db_usage.reset_for_tests()

    monkeypatch.setenv("NEON_API_KEY", "secret-value")
    monkeypatch.setenv("NEON_PROJECT_ID", "project-1")
    monitor = NeonQuotaMonitor(fetcher=lambda **kwargs: {
        "projects": [{"consumption": {"public_network_transfer_bytes": 100,
                                      "private_network_transfer_bytes": 25}}]
    })
    assert monitor.snapshot(refresh=True)["provider_bytes"] == 125
    nested = NeonQuotaMonitor._parse({"projects": [{"metrics": [
        {"metric": "public_network_transfer_bytes", "values": [{"value": 40}]},
        {"metric": "private_network_transfer_bytes", "values": [{"value": 3}]},
    ]}]})
    assert nested == 43
    failed = NeonQuotaMonitor(
        fetcher=lambda **kwargs: (_ for _ in ()).throw(RuntimeError("secret-value"))
    ).snapshot(refresh=True)
    assert failed["provider_bytes"] == 125
    assert failed["stale"] is True
    assert failed["error"] == "provider_unavailable"
    class FailedResponse:
        status_code = 503

        def json(self):
            return {"public_network_transfer_bytes": 123}

    failed_response = NeonQuotaMonitor(
        fetcher=lambda **kwargs: FailedResponse()
    ).snapshot(refresh=True)
    assert failed_response["provider_bytes"] == 125
    assert failed_response["error"] == "provider_unavailable"
    monkeypatch.delenv("NEON_API_KEY")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "999")
    db_usage.reset_for_tests()
    retained = NeonQuotaMonitor().snapshot(refresh=True)
    assert retained["provider_bytes"] == 125
    assert retained["stale"] is True


def test_neon_provider_retains_sample_after_refresh_failure_and_keeps_policy_conservative(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("NEON_API_KEY", "test-key")
    monkeypatch.setenv("NEON_PROJECT_ID", "project-1")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    from core import db_usage

    db_usage.reset_for_tests()
    responses = iter([{"public_network_transfer_bytes": 950},
                      RuntimeError("provider unavailable")])

    def fetcher(**_kwargs):
        value = next(responses)
        if isinstance(value, Exception):
            raise value
        return value

    monitor = db_usage.NeonQuotaMonitor(fetcher=fetcher)
    assert monitor.snapshot(refresh=True)["provider_bytes"] == 950
    retained = monitor.snapshot(refresh=True)
    assert retained["provider_bytes"] == 950
    assert retained["stale"] is True
    assert retained["error"] == "provider_unavailable"
    with monitor.lock:
        db_usage._neon_monitor.cached = monitor.cached
        db_usage._neon_monitor.cached_at = monitor.cached_at
    assert db_usage.conservation_policy()["level"] == "suspend_optional"


def test_neon_provider_expiry_does_not_discard_last_known_sample(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("NEON_API_KEY", "test-key")
    monkeypatch.setenv("NEON_PROJECT_ID", "project-1")
    monkeypatch.setenv("NEON_QUOTA_REFRESH_SECONDS", "10")
    from core import db_usage

    db_usage.reset_for_tests()
    clock = [100.0]
    monkeypatch.setattr(db_usage.time, "monotonic", lambda: clock[0])
    monitor = db_usage.NeonQuotaMonitor(
        fetcher=lambda **_kwargs: {"public_network_transfer_bytes": 950}
    )
    assert monitor.snapshot(refresh=True)["provider_bytes"] == 950
    monitor.fetcher = lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("offline"))
    clock[0] = 111.0
    retained = monitor.snapshot()
    assert retained["provider_bytes"] == 950
    assert retained["stale"] is True


def test_neon_provider_successful_refresh_replaces_and_persists_observation(tmp_path, monkeypatch):
    path = tmp_path / "usage.json"
    monkeypatch.setenv("DB_USAGE_PATH", str(path))
    monkeypatch.setenv("NEON_API_KEY", "test-key")
    monkeypatch.setenv("NEON_PROJECT_ID", "project-1")
    from core import db_usage

    db_usage.reset_for_tests()
    observed = iter([{"public_network_transfer_bytes": 950},
                     {"public_network_transfer_bytes": 975}])
    monitor = db_usage.NeonQuotaMonitor(fetcher=lambda **_kwargs: next(observed))
    first = monitor.snapshot(refresh=True)
    second = monitor.snapshot(refresh=True)
    assert second["provider_bytes"] == 975
    assert second["observed_at"] != first["observed_at"]
    assert json.loads(path.read_text())["neon_provider"]["provider_bytes"] == 975


def test_neon_provider_checkpoint_failure_preserves_prior_durable_sample_and_policy(
    tmp_path, monkeypatch
):
    path = tmp_path / "usage.json"
    monkeypatch.setenv("DB_USAGE_PATH", str(path))
    monkeypatch.setenv("NEON_API_KEY", "test-key")
    monkeypatch.setenv("NEON_PROJECT_ID", "project-1")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    from core import db_usage

    db_usage.reset_for_tests()
    initial = db_usage.NeonQuotaMonitor(
        fetcher=lambda **_kwargs: {"public_network_transfer_bytes": 950}
    )
    assert initial.refresh()["provider_bytes"] == 950

    monitor = db_usage.NeonQuotaMonitor(
        fetcher=lambda **_kwargs: {"public_network_transfer_bytes": 100}
    )
    monkeypatch.setattr(
        db_usage.os, "replace",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("checkpoint unavailable")),
    )
    failed_refresh = monitor.refresh()

    assert failed_refresh["provider_bytes"] == 950
    assert failed_refresh["stale"] is True
    assert failed_refresh["error"] == "checkpoint_persistence_failed"
    assert json.loads(path.read_text())["neon_provider"]["provider_bytes"] == 950

    reloaded_tracker = db_usage.UsageTracker(path=str(path))
    monkeypatch.setattr(db_usage, "_tracker", reloaded_tracker)
    reloaded_monitor = db_usage.NeonQuotaMonitor()
    monkeypatch.setattr(db_usage, "_neon_monitor", reloaded_monitor)
    assert reloaded_monitor.snapshot()["provider_bytes"] == 950
    assert db_usage.conservation_policy()["level"] == "suspend_optional"


@pytest.mark.asyncio
async def test_metrics_endpoint_exposes_request_and_durable_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    import core.auth as auth
    monkeypatch.setattr(auth, "_API_KEY", "test-key")
    from fastapi.testclient import TestClient
    import main

    response = TestClient(main.app).get("/metrics", headers={"X-API-Key": "test-key"})
    assert response.status_code == 200
    assert "http_request_db_queries_sum" in response.text
    assert "db_usage_day_queries" in response.text
    assert "db_conservation_level{level=" in response.text
    assert "db_usage_ratio" in response.text
    from starlette.requests import Request
    from starlette.responses import Response
    from core.cache import record_db_query
    request = Request({"type": "http", "method": "GET", "path": "/synthetic",
                       "headers": [], "query_string": b"", "server": ("test", 80),
                       "scheme": "http", "client": ("test", 1), "root_path": ""})
    from core.db_usage import request_metrics_snapshot
    before = request_metrics_snapshot()

    async def endpoint(_request):
        record_db_query("synthetic-engine-query")
        return Response("ok")

    await main.metrics_middleware(request, endpoint)
    updated = (await main.metrics()).body.decode()
    after = request_metrics_snapshot()
    assert after["queries_sum"] == before["queries_sum"] + 1
    assert after["queries_count"] == before["queries_count"] + 1
    assert f"http_request_db_queries_sum {after['queries_sum']}\n" in updated


def test_sync_fastapi_route_records_request_usage_in_threadpool(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    import core.auth as auth
    monkeypatch.setattr(auth, "_API_KEY", "test-key")
    from fastapi.testclient import TestClient
    import main
    from core.db_usage import request_metrics_snapshot
    from core.cache import record_db_query

    def sync_route():
        from core.db_usage import _request_usage
        usage = _request_usage.get()
        assert usage is not None
        record_db_query("sync-route")
        return {"usage": usage.snapshot()}

    main.app.add_api_route("/_test_db_usage_sync_route", sync_route)
    test_route = main.app.router.routes.pop()
    main.app.router.routes.insert(0, test_route)
    before = request_metrics_snapshot()
    try:
        response = TestClient(main.app).get("/_test_db_usage_sync_route")
    finally:
        main.app.router.routes[:] = [
            route for route in main.app.router.routes
            if getattr(route, "path", None) != "/_test_db_usage_sync_route"
        ]

    assert response.status_code == 200
    after = request_metrics_snapshot()
    assert response.json()["usage"] == {"queries": 1, "result_bytes": 0}
    assert after["requests"] == before["requests"] + 1


@pytest.mark.parametrize(
    ("ratio", "level"),
    [(0.59, "normal"), (0.60, "warning"), (0.80, "conservation"),
     (0.90, "aggressive"), (0.95, "suspend_optional")],
)
def test_conservation_policy_thresholds_and_warning_once_per_level_day(
    tmp_path, monkeypatch, caplog, ratio, level
):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    monkeypatch.delenv("NEON_API_KEY", raising=False)
    from core import db_usage

    db_usage.reset_for_tests()
    db_usage.record_query(int(ratio * 1000))
    policy = db_usage.conservation_policy()
    assert policy["level"] == level
    assert policy["ratio"] == pytest.approx(ratio)
    if ratio >= 0.60:
        db_usage.conservation_policy()
        warnings = [record for record in caplog.records
                    if "Database usage conservation threshold" in record.message]
        assert len(warnings) == 1


def test_daily_quota_uses_conservative_max_ratio(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("DB_DAILY_RESULT_BYTES_QUOTA", "100")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "10000")
    monkeypatch.delenv("NEON_API_KEY", raising=False)
    from core import db_usage

    db_usage.reset_for_tests()
    db_usage.record_query(800)
    policy = db_usage.conservation_policy()
    assert policy["ratio"] == pytest.approx(8.0)
    assert policy["level"] == "suspend_optional"


def test_conservation_policy_prefers_fresh_provider_transfer_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    monkeypatch.delenv("NEON_API_KEY", raising=False)
    from core import db_usage

    db_usage.reset_for_tests()
    db_usage.record_query(950)
    with db_usage._neon_monitor.lock:
        db_usage._neon_monitor.cached = 100
        db_usage._neon_monitor.cached_at = db_usage.time.monotonic()
    assert db_usage.conservation_policy() == {"level": "normal", "ratio": 0.1}


def test_automatic_cache_conservation_and_namespace_clamp(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    monkeypatch.delenv("NEON_API_KEY", raising=False)
    monkeypatch.delenv("CACHE_CONSERVATION_MODE", raising=False)
    from core import db_usage
    from core.cache import Cache

    db_usage.reset_for_tests()
    cache = Cache(ttl_seconds=100, namespace="indicator", max_ttl_seconds=500)
    db_usage.record_query(800)
    assert cache._effective_ttl() == 400
    db_usage.record_query(100)
    assert cache._effective_ttl() == 500
    monkeypatch.setenv("CACHE_CONSERVATION_MODE", "true")
    assert cache._effective_ttl() == 400


def test_optional_background_policy_reduces_and_suspends_then_recovers(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    monkeypatch.delenv("NEON_API_KEY", raising=False)
    from core import db_usage

    db_usage.reset_for_tests()
    assert db_usage.optional_background_interval(10) == 10
    db_usage.record_query(900)
    assert db_usage.optional_background_interval(10) >= 80
    assert db_usage.should_run_optional_background()
    db_usage.record_query(50)
    assert not db_usage.should_run_optional_background()
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "recovered-usage.json"))
    db_usage.reset_for_tests()
    assert db_usage.should_run_optional_background()


def test_95_percent_conservation_keeps_isolated_paper_execution_available(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "1000")
    monkeypatch.delenv("NEON_API_KEY", raising=False)
    from core import db_usage
    from core.intraday.paper_trading import PaperTradingDesk

    db_usage.reset_for_tests()
    db_usage.record_query(950)
    assert db_usage.conservation_policy()["level"] == "suspend_optional"

    desk = PaperTradingDesk(storage_file=str(tmp_path / "paper.json"))
    position = desk.execute_buy("SAFE", 1, 90, 110, entry_price=100)
    closed = desk.close_position(position["id"], exit_price=101)
    assert closed["status"] == "CLOSED"
    assert (tmp_path / "paper.json").exists()
