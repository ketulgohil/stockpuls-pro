"""Request-scoped, durable and provider-level database usage telemetry."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import queue
import tempfile
import threading
import time
from typing import Any, Callable
import uuid

logger = logging.getLogger(__name__)


class RequestUsage:
    def __init__(self):
        self.queries = 0
        self.result_bytes = 0
        self.lock = threading.Lock()

    def add_query(self, result_bytes: int = 0):
        with self.lock:
            self.queries += 1
            self.result_bytes += max(0, int(result_bytes or 0))

    def add_bytes(self, result_bytes: int):
        with self.lock:
            self.result_bytes += max(0, int(result_bytes or 0))

    def snapshot(self):
        with self.lock:
            return {"queries": self.queries, "result_bytes": self.result_bytes}


_request_usage: ContextVar[RequestUsage | None] = ContextVar("db_request_usage", default=None)
_request_metrics_lock = threading.Lock()
_request_metrics = {"requests": 0, "queries_sum": 0, "queries_count": 0, "queries_max": 0,
                    "result_bytes_sum": 0, "result_bytes_count": 0, "result_bytes_max": 0}


def start_request():
    usage = RequestUsage()
    return _request_usage.set(usage)


def end_request(token) -> dict[str, int]:
    usage = _request_usage.get()
    result = usage.snapshot() if usage is not None else {"queries": 0, "result_bytes": 0}
    _request_usage.reset(token)
    with _request_metrics_lock:
        _request_metrics["requests"] += 1
        for name, value in (("queries", result["queries"]), ("result_bytes", result["result_bytes"])):
            _request_metrics[f"{name}_sum"] += value
            _request_metrics[f"{name}_count"] += 1
            _request_metrics[f"{name}_max"] = max(_request_metrics[f"{name}_max"], value)
    try:
        tracker = _get_tracker()
        tracker.record_local(requests=1)
        _enqueue_telemetry_persist(tracker)
    except Exception:
        logger.debug("Telemetry end_request failed; continuing HTTP response")
    return result


def record_query(result_bytes: int = 0):
    usage = _request_usage.get()
    if usage is not None:
        usage.add_query(result_bytes)
    try:
        tracker = _get_tracker()
        tracker.record_local(queries=1, result_bytes=max(0, int(result_bytes or 0)))
        _enqueue_telemetry_persist(tracker)
    except Exception:
        pass


def record_result_bytes(result_bytes: int):
    amount = max(0, int(result_bytes or 0))
    usage = _request_usage.get()
    if usage is not None:
        usage.add_bytes(amount)
    try:
        tracker = _get_tracker()
        tracker.record_local(result_bytes=amount)
        _enqueue_telemetry_persist(tracker)
    except Exception:
        pass


def request_metrics_snapshot():
    with _request_metrics_lock:
        return dict(_request_metrics)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class UsageTracker:
    _FIELDS = ("queries", "result_bytes", "requests")
    _REDIS_RECONCILE_AND_INCREMENT = """
local fields = {'queries', 'result_bytes', 'requests'}
local result = {}
local operation = ARGV[2 * #KEYS * #fields + 1] or ''
local apply_delta = true
if operation ~= '' then
  apply_delta = redis.call('HSETNX', KEYS[1], '__db_usage_op:' .. operation, '1') == 1
end
for period = 1, #KEYS do
  for field = 1, #fields do
    local index = (period - 1) * #fields + field
    local raw_current = redis.call('HGET', KEYS[period], fields[field])
    local current = tonumber(raw_current or '0')
    local checkpoint = tonumber(ARGV[index])
    local delta = tonumber(ARGV[#KEYS * #fields + index])
    local value = math.max(current, checkpoint)
    if apply_delta then
      value = value + delta
    end
    if raw_current == false or value ~= current then
      redis.call('HSET', KEYS[period], fields[field], value)
    end
    result[index] = value
  end
  if operation ~= '' and apply_delta then
    local ttl = (period == 1) and 3888000 or 34560000
    if redis.call('TTL', KEYS[period]) < 0 then
      redis.call('EXPIRE', KEYS[period], ttl)
    end
  end
end
return result
"""

    def __init__(self, path: str | None = None, clock: Callable[[], datetime] | None = None,
                 redis_client=None):
        self.path = Path(path or os.getenv("DB_USAGE_PATH", "data/db_usage.json"))
        self.clock = clock or _now
        self.redis_client = redis_client
        self.lock = threading.RLock()
        # Short-lived, I/O-free lock strictly for request-path in-memory pending deltas.
        # NEVER hold `_pending_lock` during Redis, filesystem, or network I/O.
        self._pending_lock = threading.Lock()
        self.last_flush = 0.0
        self._dirty_periods: set[tuple[str, str]] = set()
        self._pending_local: dict[tuple[str, str], dict[str, int]] = {}
        self._inflight: list[tuple[str, tuple[tuple[str, str], ...], dict[str, int]]] = []
        self._inflight_totals: dict[tuple[str, str], dict[str, int]] = {}
        self.data: dict[str, Any] = {"daily": {}, "monthly": {}}
        try:
            self.data = json.loads(self.path.read_text())
            version = self.data.get("_checkpoint_version")
            if version is not None and version != 1:
                logger.warning("Unsupported database usage checkpoint version; retaining readable totals")
            self.data.setdefault("daily", {})
            self.data.setdefault("monthly", {})
        except (OSError, ValueError, TypeError):
            pass
        self._visible_data = json.loads(json.dumps(self.data))
        if isinstance(self.data.get("_resource_monthly"), dict):
            try:
                from core.resources.usage_tracker import get_resource_tracker
                get_resource_tracker().restore_monthly_state(self.data["_resource_monthly"])
            except Exception:
                pass

    @contextmanager
    def _file_lock(self):
        """Serialize fallback/checkpoint read-modify-write across processes."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(f".{self.path.name}.lock")
        with lock_path.open("a") as lock_file:
            try:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _redis(self):
        if self.redis_client is not None:
            return self.redis_client
        try:
            from core import cache
            if not cache.REDIS_URL or os.getenv("REDIS_ENABLED", "true").lower() != "true":
                return None
            if cache.redis_sync is None:
                return None
            from core.resources.redis_manager import get_shared_sync_redis_client
            client = get_shared_sync_redis_client(cache.REDIS_URL)
            if client is not None:
                return client
            return None
        except Exception:
            return None

    @staticmethod
    def _redis_key(period, key):
        configured_prefix = os.getenv("REDIS_KEY_PREFIX", "").strip(":")
        environment = (
            os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development"
        ).strip().lower()
        prefix = configured_prefix or f"stockpulse:{environment}"
        return f"{prefix}:db-usage:v1:{period}:{key}"

    def _redis_apply(self, client, periods, delta, operation_id="", checkpoints=None):
        keys = [self._redis_key(period, key) for period, key in periods]
        provided_checkpoints = checkpoints is not None
        checkpoints = checkpoints or []
        increments = []
        for period, key in periods:
            entry = self.data[period].get(key, {})
            if not provided_checkpoints:
                checkpoints.extend(int(entry.get(field, 0)) for field in self._FIELDS)
            increments.extend(int(delta.get(field, 0)) for field in self._FIELDS)
        try:
            from core.resources.usage_tracker import get_resource_tracker
            get_resource_tracker().record_redis_command(
                "EVAL", component="usage_tracker", is_lua=True,
            )
        except Exception:
            pass
        result = client.eval(self._REDIS_RECONCILE_AND_INCREMENT, len(keys),
                             *keys, *checkpoints, *increments, operation_id)
        if self.redis_client is None:
            try:
                from core.resources.redis_manager import record_shared_sync_success
                record_shared_sync_success(client)
            except Exception:
                pass
        if result and isinstance(result[0], dict):
            totals = result
        else:
            values = [int(value) for value in result]
            totals = [
                dict(zip(self._FIELDS, values[index:index + len(self._FIELDS)]))
                for index in range(0, len(values), len(self._FIELDS))
            ]
        for (period, key), entry in zip(periods, totals):
            self.data[period][key] = {field: int(entry[field]) for field in self._FIELDS}

    def _replay_file_operations(self, client, *, file_locked=False):
        """Replay file-only deltas before applying any absolute checkpoint to Redis."""
        with (nullcontext() if file_locked else self._file_lock()):
            try:
                shared = json.loads(self.path.read_text())
            except (OSError, ValueError, TypeError):
                return
            operations = shared.get("_usage_operations", {})
            for operation in operations.values():
                if not isinstance(operation, dict) or not {"periods", "delta"} <= operation.keys():
                    raise ValueError("Legacy usage operation has no replayable delta")
            baseline = {
                period: {
                    key: {field: int(entry.get(field, 0)) for field in self._FIELDS}
                    for key, entry in shared.get(period, {}).items()
                }
                for period in ("daily", "monthly")
            }
            for operation in operations.values():
                for period, key in operation["periods"]:
                    entry = baseline.get(period, {}).get(key)
                    if entry is not None:
                        for field, amount in operation["delta"].items():
                            entry[field] -= int(amount)
            current_day, _ = self._period()
            days = {current_day}
            days.update(
                key for period, key in self._dirty_periods if period == "daily"
            )
            for operation in operations.values():
                days.update(
                    key for period, key in operation["periods"]
                    if period == "daily"
                )
            for day in sorted(days & baseline["daily"].keys()):
                daily = baseline["daily"][day]
                month = day[:7]
                monthly = baseline["monthly"].get(month, {})
                checkpoints = [
                    *(daily.get(field, 0) for field in self._FIELDS),
                    *(monthly.get(field, 0) for field in self._FIELDS),
                ]
                if any(value < 0 for value in checkpoints):
                    raise ValueError("Usage journal exceeds durable checkpoint")
                self._redis_apply(
                    client, (("daily", day), ("monthly", month)), {},
                    checkpoints=checkpoints,
                )
            for operation_id, operation in operations.items():
                periods = tuple(tuple(period) for period in operation["periods"])
                self._redis_apply(
                    client, periods, operation["delta"], operation_id,
                    checkpoints=[0] * (len(periods) * len(self._FIELDS)),
                )
            # Keep the journal until the next durable checkpoint contains the
            # replayed totals; Redis operation IDs make replay harmless.

    def _apply_deltas(
        self, periods, delta, *, operation_id=None, checkpoints=None,
        local_includes_delta=False,
    ):
        normalized_periods = tuple(periods)
        self._dirty_periods.update(normalized_periods)
        operation_id = operation_id or uuid.uuid4().hex
        if checkpoints is None:
            checkpoints = []
            for period, key in normalized_periods:
                entry = self.data[period].get(key, {})
                checkpoints.extend(int(entry.get(field, 0)) for field in self._FIELDS)
        client = self._redis()
        if client is not None:
            try:
                self._replay_file_operations(client)
                self._redis_apply(
                    client, normalized_periods, delta, operation_id, checkpoints,
                )
                return True
            except Exception as exc:
                if self.redis_client is None:
                    try:
                        from core.resources.redis_manager import record_shared_sync_failure
                        record_shared_sync_failure(exc, client)
                    except Exception:
                        pass
                else:
                    self.redis_client = None
                try:
                    from core.resources.usage_tracker import get_resource_tracker
                    get_resource_tracker().record_redis_command(
                        "EVAL", component="usage_tracker", failed=True, is_lua=True,
                    )
                except Exception:
                    pass
                logger.warning("Database usage Redis atomic update failed; using file checkpoint")
        return self._file_apply(
            normalized_periods, delta, operation_id,
            merge_local=not local_includes_delta,
        )

    def _file_apply(self, periods, delta, operation_id, *, merge_local):
        """Apply one uniquely identified delta to the durable file."""
        try:
            with self._file_lock():
                try:
                    shared = json.loads(self.path.read_text())
                except (OSError, ValueError, TypeError):
                    shared = {}
                for section in ("daily", "monthly"):
                    shared.setdefault(section, {})
                operations = shared.setdefault("_usage_operations", {})
                if operation_id in operations:
                    self.data = shared
                    return True
                for period, key in periods:
                    entry = self._entry(shared[period], key)
                    if merge_local:
                        local_entry = self.data.get(period, {}).get(key, {})
                        for field in self._FIELDS:
                            entry[field] = max(
                                int(entry.get(field, 0)),
                                int(local_entry.get(field, 0)),
                            )
                    for field, amount in delta.items():
                        entry[field] += int(amount)
                operations[operation_id] = {
                    "periods": [list(period) for period in periods],
                    "delta": dict(delta),
                }
                shared.setdefault("neon_provider", self.data.get("neon_provider", {}))
                previous_data = self.data
                self.data = shared
                if self._flush_locked(file_locked=True):
                    return True
                self.data = previous_data
                return False
        except OSError:
            return False

    def _period(self):
        current = self.clock().astimezone(timezone.utc)
        return current.strftime("%Y-%m-%d"), current.strftime("%Y-%m")

    def _entry(self, bucket, key):
        return bucket.setdefault(key, {"queries": 0, "result_bytes": 0, "requests": 0})

    def add(self, queries=0, result_bytes=0):
        with self.lock:
            day, month = self._period()
            self._apply_deltas((("daily", day), ("monthly", month)),
                               {"queries": queries, "result_bytes": result_bytes})
            self._publish_visible()
            self._flush_if_due()

    def add_request(self, usage):
        with self.lock:
            day, month = self._period()
            self._apply_deltas((("daily", day), ("monthly", month)), {"requests": 1})
            self._publish_visible()
            self._flush_if_due()

    def record_local(self, queries=0, result_bytes=0, requests=0):
        """O(1) non-blocking counter update; never touches I/O or `self.lock`."""
        day, month = self._period()
        q = int(queries or 0)
        b = int(result_bytes or 0)
        r = int(requests or 0)
        with self._pending_lock:
            self._dirty_periods.add(("daily", day))
            self._dirty_periods.add(("monthly", month))
            for pending_key in (("daily", day), ("monthly", month)):
                bucket = self._pending_local.get(pending_key)
                if bucket is None:
                    bucket = {"queries": 0, "result_bytes": 0, "requests": 0}
                    self._pending_local[pending_key] = bucket
                bucket["queries"] += q
                bucket["result_bytes"] += b
                bucket["requests"] += r

    def _flush_if_due(self):
        try:
            interval = max(0.0, float(os.getenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "180")))
        except ValueError:
            interval = 180.0
        if time.monotonic() - self.last_flush >= interval:
            self.flush()

    def _flush_locked(self, file_locked=False):
        file_lock = None
        if not file_locked:
            try:
                file_lock = self._file_lock()
                file_lock.__enter__()
            except OSError:
                file_lock = None
        client = None if file_locked else self._redis()
        redis_reconciled = False
        has_file_operations = False
        if file_lock is not None:
            try:
                shared_preview = json.loads(self.path.read_text())
                has_file_operations = bool(shared_preview.get("_usage_operations"))
            except (OSError, ValueError, TypeError):
                has_file_operations = False
        with self._pending_lock:
            reconciled_dirty = set(self._dirty_periods)
        if client is not None and file_lock is not None and (reconciled_dirty or has_file_operations):
            try:
                self._replay_file_operations(client, file_locked=True)
                current_day, current_month = self._period()
                self._redis_apply(
                    client, (("daily", current_day), ("monthly", current_month)), {},
                )
                for period, key in sorted(reconciled_dirty):
                    if period == "daily" and key != current_day:
                        self._redis_apply(
                            client, (("daily", key), ("monthly", key[:7])), {},
                        )
                redis_reconciled = True
            except Exception as exc:
                logger.warning("Database usage Redis checkpoint read failed; preserving local checkpoint")
                if self.redis_client is None:
                    try:
                        from core.resources.redis_manager import record_shared_sync_failure
                        record_shared_sync_failure(exc, client)
                    except Exception:
                        pass
                else:
                    self.redis_client = None
                client = None
        elif client is not None and file_lock is not None:
            # No pending deltas and no file-only operations to replay: skip Redis completely.
            redis_reconciled = True
        if file_lock is not None:
            try:
                try:
                    shared = json.loads(self.path.read_text())
                except (OSError, ValueError, TypeError):
                    shared = {}
                for section in ("daily", "monthly"):
                    shared.setdefault(section, {})
                    for key, entry in self.data[section].items():
                        prior = shared[section].get(key, {})
                        entry = {field: max(int(entry.get(field, 0)), int(prior.get(field, 0)))
                                 for field in self._FIELDS}
                        shared[section][key] = entry
                if redis_reconciled:
                    shared.pop("_usage_operations", None)
                if "neon_provider" in self.data:
                    local_provider = self.data["neon_provider"]
                    shared_provider = shared.get("neon_provider")
                    if not isinstance(shared_provider, dict):
                        shared["neon_provider"] = local_provider
                    elif not isinstance(local_provider, dict):
                        pass
                    else:
                        local_observed = local_provider.get("observed_at")
                        shared_observed = shared_provider.get("observed_at")
                        # A tracker may have been loaded before another process
                        # refreshed Neon. Never let that stale process replace
                        # the newer durable provider observation.
                        if (
                            shared_observed is None
                            or (
                                local_observed is not None
                                and str(local_observed) > str(shared_observed)
                            )
                        ):
                            shared["neon_provider"] = local_provider
                self.data = shared
            except Exception:
                file_lock.__exit__(None, None, None)
                raise
        for section, keep in (("daily", 35), ("monthly", 13)):
            keys = sorted(self.data[section])
            self.data[section] = {key: self.data[section][key] for key in keys[-keep:]}
        temp_path = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            checkpoint = dict(self.data)
            checkpoint["_checkpoint_version"] = 1
            try:
                from core.resources.usage_tracker import get_resource_tracker, merge_monthly_states
                rt = get_resource_tracker()
                local_rm = rt.export_monthly_state()
                shared_rm = self.data.get("_resource_monthly")
                merged_rm = merge_monthly_states(local_rm, shared_rm)
                checkpoint["_resource_monthly"] = merged_rm
                # Immediately update this worker's peer view so live quota checks see combined totals.
                rt.restore_monthly_state(merged_rm)
            except Exception:
                pass
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent,
                                             prefix=f".{self.path.name}.", delete=False) as temp:
                temp_path = temp.name
                json.dump(checkpoint, temp, sort_keys=True)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp_path, self.path)
            self.last_flush = time.monotonic()
            if redis_reconciled:
                with self._pending_lock:
                    # Only clear periods captured before reconciliation so concurrently
                    # dirtied periods are never accidentally dropped.
                    self._dirty_periods -= reconciled_dirty
            if not self._inflight and not self._pending_local:
                self._publish_visible()
            return True
        except OSError:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
            logger.warning("Database usage tracker flush failed")
            return False
        finally:
            if file_lock is not None:
                file_lock.__exit__(None, None, None)

    def flush(self):
        # Acquire persistence lock FIRST (request-path `record_local` never touches
        # `self.lock`), then atomically move `_pending_local` -> `_inflight_totals`
        # and `self._inflight` so `_publish_visible` can never wipe another flush's batch.
        with self.lock:
            with self._pending_lock:
                drained_pending = self._pending_local
                self._pending_local = {}
                for key, delta in drained_pending.items():
                    bucket = self._inflight_totals.setdefault(key, {f: 0 for f in self._FIELDS})
                    for field in self._FIELDS:
                        bucket[field] += int(delta.get(field, 0))
            if drained_pending:
                grouped: dict[tuple[int, ...], list[tuple[str, str]]] = {}
                for period, pending in drained_pending.items():
                    delta_key = tuple(pending.get(field, 0) for field in self._FIELDS)
                    grouped.setdefault(delta_key, []).append(period)
                for delta_key, periods in grouped.items():
                    delta = dict(zip(self._FIELDS, delta_key))
                    for offset in range(0, len(periods), 2):
                        period_batch = periods[offset:offset + 2]
                        self._inflight.append(
                            (uuid.uuid4().hex, tuple(period_batch), delta)
                        )
            for operation in list(self._inflight):
                operation_id, periods, delta = operation
                if self._apply_deltas(periods, delta, operation_id=operation_id):
                    self._inflight.remove(operation)
                else:
                    break
            self._flush_locked()
            self._publish_visible()

    def _publish_visible(self):
        inflight = [
            (period, delta)
            for _, periods, delta in self._inflight for period in periods
        ]
        data = json.loads(json.dumps(self.data))
        for (period, key), delta in inflight:
            entry = self._entry(data[period], key)
            for field, amount in delta.items():
                entry[field] += int(amount)
        # Swap visible base + clear inflight totals atomically under `_pending_lock`
        # while holding `self.lock` so totals never dip or double-count.
        with self._pending_lock:
            self._visible_data = data
            self._inflight_totals = {}

    def snapshot(self):
        # Non-destructive: read `_visible_data` + `_pending_local` + `_inflight_totals`
        # atomically under `_pending_lock` without blocking on `self.lock` or mutating state.
        with self._pending_lock:
            data = json.loads(json.dumps(self._visible_data))
            for source in (self._pending_local, self._inflight_totals):
                for (period, key), delta in source.items():
                    entry = self._entry(data[period], key)
                    for field in self._FIELDS:
                        entry[field] += int(delta.get(field, 0))
        return data

    def current_snapshot(self):
        day, month = self._period()
        with self._pending_lock:
            data = self._visible_data
            day_entry = dict(data["daily"].get(day, {}))
            month_entry = dict(data["monthly"].get(month, {}))
            for source in (self._pending_local, self._inflight_totals):
                for key, target in ((("daily", day), day_entry), (("monthly", month), month_entry)):
                    pending = source.get(key)
                    if pending:
                        for field in self._FIELDS:
                            target[field] = int(target.get(field, 0)) + int(pending.get(field, 0))
        return {"day": day_entry, "month": month_entry}


_tracker_lock = threading.Lock()
_tracker: UsageTracker | None = None
_test_clock: Callable[[], datetime] | None = None
_telemetry_queue: queue.Queue[UsageTracker] = queue.Queue(maxsize=2048)
_telemetry_worker_lock = threading.Lock()
_telemetry_flush_lock = threading.Lock()
_telemetry_worker_started = False


def _telemetry_worker():
    trackers = set()
    while True:
        batch = []
        try:
            batch.append(_telemetry_queue.get(timeout=0.05))
            while True:
                try:
                    batch.append(_telemetry_queue.get_nowait())
                except queue.Empty:
                    break
            trackers.update(batch)
        except queue.Empty:
            pass
        try:
            with _telemetry_flush_lock:
                for pending in trackers:
                    pending._flush_if_due()
        except Exception:
            logger.warning("Background database usage persistence failed", exc_info=True)
        finally:
            for _ in batch:
                _telemetry_queue.task_done()


def _enqueue_telemetry_persist(tracker: UsageTracker):
    global _telemetry_worker_started
    with _telemetry_worker_lock:
        if not _telemetry_worker_started:
            threading.Thread(
                target=_telemetry_worker,
                name="db-usage-telemetry",
                daemon=True,
            ).start()
            _telemetry_worker_started = True
    try:
        _telemetry_queue.put_nowait(tracker)
    except queue.Full:
        logger.warning("Database usage telemetry queue is full; retaining local totals")


def _get_tracker():
    global _tracker
    with _tracker_lock:
        if _tracker is None:
            _tracker = UsageTracker(clock=_test_clock)
        return _tracker


def flush_usage():
    trackers = {_get_tracker()}
    with _telemetry_flush_lock:
        while True:
            try:
                trackers.add(_telemetry_queue.get_nowait())
            except queue.Empty:
                break
            else:
                _telemetry_queue.task_done()
        for tracker in trackers:
            tracker.flush()


def usage_snapshot():
    return _get_tracker().current_snapshot()


def reset_for_tests():
    global _tracker
    with _tracker_lock:
        _tracker = UsageTracker(clock=_test_clock)
    with _request_metrics_lock:
        for key in _request_metrics:
            _request_metrics[key] = 0
    with _policy_warning_lock:
        _policy_warning_days.clear()
    with _neon_monitor.lock:
        _neon_monitor.cached = None
        _neon_monitor.cached_at = 0.0
        _neon_monitor.observed_at = None
        _neon_monitor.last_error = None


def set_usage_clock_for_tests(value: datetime | None):
    global _test_clock, _tracker
    _test_clock = (lambda: value) if value is not None else None
    with _tracker_lock:
        _tracker = None


class NeonQuotaMonitor:
    def __init__(self, fetcher: Callable[..., Any] | None = None):
        self.fetcher = fetcher
        self.lock = threading.Lock()
        self.fetch_lock = threading.Lock()
        stored = _get_tracker().snapshot().get("neon_provider", {})
        self.cached = stored.get("provider_bytes")
        self.observed_at = stored.get("observed_at")
        self.billing_period_start = stored.get("billing_period_start")
        self.billing_period_end = stored.get("billing_period_end")
        self.last_error = None
        self.cached_at = 0.0

    def _fetch(self):
        key, project = os.getenv("NEON_API_KEY"), os.getenv("NEON_PROJECT_ID")
        if not key or not project:
            return None
        from_date = _now().replace(day=1).date().isoformat()
        to_date = _now().date().isoformat()
        params = {"project_ids": project, "from": from_date, "to": to_date,
                  "granularity": "month",
                  "metrics": "public_network_transfer_bytes,private_network_transfer_bytes"}
        if self.fetcher:
            response = self.fetcher(url="https://console.neon.tech/api/v2/consumption_history/v2/projects",
                                    params=params, headers={"Authorization": f"Bearer {key}"}, timeout=3)
            if hasattr(response, "raise_for_status"):
                response.raise_for_status()
            elif getattr(response, "status_code", 200) >= 400:
                raise RuntimeError("Neon consumption request failed")
        else:
            import requests
            response = requests.get("https://console.neon.tech/api/v2/consumption_history/v2/projects",
                                    params=params, headers={"Authorization": f"Bearer {key}"}, timeout=3)
            response.raise_for_status()
            response = response.json()
        if hasattr(response, "json"):
            response = response.json()
        return self._parse(response)

    @staticmethod
    def _parse(response):
        names = {"public_network_transfer_bytes", "private_network_transfer_bytes"}
        total = 0
        found = False
        def visit(item):
            nonlocal total, found
            if isinstance(item, dict):
                metric_name = item.get("metric", item.get("name"))
                if metric_name in names:
                    found = True
                    values = item.get("values", item.get("value", item.get("bytes", 0)))
                    if isinstance(values, list):
                        for row in values:
                            if isinstance(row, dict):
                                total += int(row.get("value", row.get("bytes", 0)) or 0)
                            elif isinstance(row, (int, float)):
                                total += int(row)
                    elif isinstance(values, (int, float)):
                        total += int(values)
                for key, value in item.items():
                    if key in names:
                        found = True
                        if isinstance(value, (int, float)):
                            total += int(value)
                        elif isinstance(value, list):
                            for row in value:
                                if isinstance(row, dict):
                                    total += int(row.get("value", row.get("bytes", 0)) or 0)
                    else:
                        visit(value)
            elif isinstance(item, list):
                for value in item:
                    visit(value)
        visit(response)
        return total if found else None

    def _retained_snapshot(self, *, stale: bool, error: str | None = None):
        if self.cached is not None:
            return {
                "provider_bytes": self.cached,
                "observed_at": self.observed_at,
                "billing_period_start": self.billing_period_start,
                "billing_period_end": self.billing_period_end,
                "stale": stale,
                "error": error or self.last_error,
            }
        return self._local_snapshot()

    def refresh(self):
        try:
            from core.resources.providers import load_provider_config
            if not load_provider_config().uses_neon:
                return {"source": "not_applicable", "applicable": False, "stale": False, "provider_bytes": None}
        except Exception:
            pass
        with self.fetch_lock:
            try:
                value = self._fetch()
            except Exception as exc:
                logger.warning("Neon consumption lookup unavailable (%s)", type(exc).__name__)
                with self.lock:
                    self.last_error = "provider_unavailable"
                    return self._retained_snapshot(
                        stale=self.cached is not None,
                        error=self.last_error,
                    )
            if value is None:
                with self.lock:
                    self.last_error = "provider_unavailable"
                    return self._retained_snapshot(
                        stale=self.cached is not None,
                        error=self.last_error,
                    )
            now_utc = _now()
            observed_at = now_utc.isoformat()
            period_start = now_utc.replace(day=1).date().isoformat()
            if now_utc.month == 12:
                next_reset = now_utc.replace(year=now_utc.year + 1, month=1, day=1).date().isoformat()
            else:
                next_reset = now_utc.replace(month=now_utc.month + 1, day=1).date().isoformat()
            configured_reset = os.getenv("NEON_BILLING_RESET_AT", "").strip()
            period_end = configured_reset if configured_reset else next_reset
            tracker = _get_tracker()
            # Persist checkpoint OUTSIDE `self.lock` so `conservation_policy()` and
            # `provider_snapshot()` never block on Redis, filesystem, or network I/O.
            with tracker.lock:
                previous_provider = tracker.data.get("neon_provider")
                tracker.data["neon_provider"] = {
                    "provider_bytes": value,
                    "observed_at": observed_at,
                    "billing_period_start": period_start,
                    "billing_period_end": period_end,
                }
                flushed = tracker._flush_locked()
                if not flushed:
                    if previous_provider is None:
                        tracker.data.pop("neon_provider", None)
                    else:
                        tracker.data["neon_provider"] = previous_provider
            with self.lock:
                if not flushed:
                    self.last_error = "checkpoint_persistence_failed"
                    return self._retained_snapshot(
                        stale=self.cached is not None,
                        error=self.last_error,
                    )
                self.cached, self.cached_at = value, time.monotonic()
                self.observed_at = observed_at
                self.billing_period_start = period_start
                self.billing_period_end = period_end
                self.last_error = None
                return self._retained_snapshot(stale=False)
    def snapshot(self, refresh=False):
        if refresh:
            return self.refresh()
        with self.lock:
            try:
                ttl = max(0.0, float(os.getenv("NEON_QUOTA_REFRESH_SECONDS", "900")))
            except ValueError:
                ttl = 900.0
            stale = self.cached is not None and time.monotonic() - self.cached_at >= ttl
            return self._retained_snapshot(stale=stale)

    @staticmethod
    def _local_snapshot():
        raw_quota = os.getenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES")
        if not raw_quota:
            return None
        try:
            quota = max(0, int(raw_quota))
        except ValueError:
            return None
        local = usage_snapshot()["month"].get("result_bytes", 0)
        return {"provider_bytes": None, "local_month_result_bytes": local, "quota_bytes": quota}


_neon_monitor = NeonQuotaMonitor()


async def neon_quota_refresh_loop():
    """Refresh provider telemetry independently of request and policy paths."""
    from core.resources.providers import load_provider_config
    if not load_provider_config().uses_neon:
        return
    while True:
        try:
            raw_interval = float(os.getenv("NEON_QUOTA_REFRESH_SECONDS", "900"))
        except (TypeError, ValueError):
            raw_interval = 900.0
        interval = min(3600.0, max(1.0, raw_interval))
        await asyncio.to_thread(_neon_monitor.refresh)
        await asyncio.sleep(interval)


def provider_snapshot():
    return _neon_monitor.snapshot()


_policy_warning_days: set[tuple[str, str]] = set()
_policy_warning_lock = threading.Lock()
_POLICY_LEVELS = (
    (0.95, "suspend_optional"),
    (0.90, "aggressive"),
    (0.80, "conservation"),
    (0.60, "warning"),
)


def conservation_policy() -> dict[str, Any]:
    """Return the most conservative configured daily/monthly/local usage level."""
    usage = usage_snapshot()
    ratios: list[float] = []
    uses_neon = True
    local_status = "unavailable"
    try:
        from core.resources.providers import load_provider_config
        cfg = load_provider_config()
        uses_neon = cfg.uses_neon
        if cfg.is_self_hosted or cfg.uses_local_db or cfg.uses_local_redis:
            from core.resources.local_monitor import get_local_resource_monitor
            local_status = get_local_resource_monitor().snapshot().get("overall_status", "unavailable")
    except Exception:
        pass

    monthly_quota_raw = os.getenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES") if uses_neon else None
    daily_quota_raw = os.getenv("DB_DAILY_RESULT_BYTES_QUOTA")
    # Policy checks run on request/cache paths, so never initiate a synchronous
    # provider HTTP request here. Use a fresh provider reading when one exists;
    # otherwise local usage remains the conservative available estimate.
    with _neon_monitor.lock:
        # Last-known provider usage remains authoritative for conservative
        # policy even when its freshness window has elapsed.
        provider_bytes = _neon_monitor.cached if uses_neon else None

    try:
        monthly_quota = int(monthly_quota_raw) if monthly_quota_raw else 0
    except (TypeError, ValueError):
        monthly_quota = 0
    if monthly_quota > 0:
        monthly_used = usage["month"].get("result_bytes", 0)
        if provider_bytes is not None:
            monthly_used = provider_bytes
        ratios.append(max(0.0, monthly_used / monthly_quota))

    try:
        daily_quota = int(daily_quota_raw) if daily_quota_raw else 0
    except (TypeError, ValueError):
        daily_quota = 0
    if daily_quota > 0:
        ratios.append(max(0.0, usage["day"].get("result_bytes", 0) / daily_quota))

    ratio = max(ratios, default=0.0)
    level = "normal"
    threshold = None
    for candidate_threshold, candidate_level in _POLICY_LEVELS:
        if ratio >= candidate_threshold:
            level, threshold = candidate_level, candidate_threshold
            break
    if local_status == "critical":
        level = "suspend_optional"
    elif local_status == "warning" and level == "normal":
        level = "conservation"
    if threshold is not None:
        day, _ = _get_tracker()._period()
        key = (day, level)
        with _policy_warning_lock:
            if key not in _policy_warning_days:
                _policy_warning_days.add(key)
                logger.warning(
                    "Database usage conservation threshold reached: level=%s ratio=%.3f threshold=%.2f",
                    level, ratio, threshold,
                )
    return {"level": level, "ratio": ratio}


def conservation_ttl_multiplier() -> float:
    """Multiplier for automatically extended cache entries."""
    level = conservation_policy()["level"]
    default = 8.0 if level in {"aggressive", "suspend_optional"} else 4.0
    name = "CACHE_AGGRESSIVE_TTL_MULTIPLIER" if default == 8.0 else "CACHE_CONSERVATION_TTL_MULTIPLIER"
    try:
        value = float(os.getenv(name, str(default)))
        return value if 1.0 <= value <= 100.0 else default
    except (TypeError, ValueError):
        return default


def should_run_optional_background() -> bool:
    """Whether optional background database work is currently permitted."""
    return conservation_policy()["level"] != "suspend_optional"


def optional_background_interval(base_seconds: float) -> float:
    """Lengthen optional loop polling under aggressive usage; suspend at 95%."""
    policy = conservation_policy()
    if policy["level"] == "suspend_optional":
        try:
            return max(float(base_seconds), float(os.getenv("DB_OPTIONAL_SUSPEND_INTERVAL_SECONDS", "300")))
        except (TypeError, ValueError):
            return max(float(base_seconds), 300.0)
    if policy["level"] == "aggressive":
        try:
            factor = float(os.getenv("DB_OPTIONAL_AGGRESSIVE_INTERVAL_MULTIPLIER", "8"))
            factor = factor if factor >= 1 else 8.0
        except (TypeError, ValueError):
            factor = 8.0
        return float(base_seconds) * factor
    return float(base_seconds)
