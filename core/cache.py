"""Distributed cache layer with Redis backend and in-memory fallback."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import logging
import os
import queue
import threading
import time
from functools import wraps
from hashlib import sha256
from typing import Any, Callable, Optional
from uuid import uuid4
from weakref import WeakValueDictionary

try:
    import redis as redis_sync
    import redis.asyncio as redis
    from redis.asyncio.retry import Retry
    from redis.retry import Retry as SyncRetry
    from redis.backoff import ExponentialBackoff
    from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    redis = None
    redis_sync = None

logger = logging.getLogger(__name__)
cache_metrics = {"hits": 0, "misses": 0, "fallbacks": 0, "redis_errors": 0, "redis_hits": 0}
db_metrics = {"queries": 0, "result_bytes": 0}
_metrics_lock = threading.Lock()

# Warning thresholds (configurable via env vars, read dynamically)
_warning_logged_queries = set()
_warning_logged_bytes = set()


def _get_query_warning_threshold() -> int:
    return int(os.getenv("CACHE_QUERY_WARNING_THRESHOLD", "50"))


def _get_result_bytes_warning_threshold() -> int:
    return int(os.getenv("CACHE_RESULT_BYTES_WARNING_THRESHOLD", "524288"))  # 512KB


def _record_cache_metric(name: str) -> None:
    with _metrics_lock:
        cache_metrics[name] += 1
        if name == "redis_hits":
            cache_metrics["hits"] += 1


def _check_query_warning(operation: str) -> None:
    """Log warning if query count exceeds threshold for this operation."""
    query_count = db_metrics["queries"]
    if query_count >= _QUERY_WARNING_THRESHOLD and operation not in _warning_logged_queries:
        _warning_logged_queries.add(operation)
        logger.warning(
            "Query count threshold exceeded: operation=%s queries=%d threshold=%d",
            operation, query_count, _QUERY_WARNING_THRESHOLD
        )


def _check_result_bytes_warning(operation: str, result_bytes: int) -> None:
    """Log warning if result bytes exceed threshold for this operation."""
    total_bytes = db_metrics["result_bytes"]
    if total_bytes >= _RESULT_BYTES_WARNING_THRESHOLD and operation not in _warning_logged_bytes:
        _warning_logged_bytes.add(operation)
        logger.warning(
            "Result bytes threshold exceeded: operation=%s total_bytes=%d threshold=%d",
            operation, total_bytes, _RESULT_BYTES_WARNING_THRESHOLD
        )


def record_db_query(_operation: str, result_bytes: int = 0) -> None:
    """Count a query not already observed by an engine listener."""
    with _metrics_lock:
        db_metrics["queries"] += 1
        db_metrics["result_bytes"] += max(0, result_bytes)
        query_count = db_metrics["queries"]
        total_bytes = db_metrics["result_bytes"]
    
    # Log warnings outside the lock
    query_threshold = _get_query_warning_threshold()
    bytes_threshold = _get_result_bytes_warning_threshold()
    
    if query_count >= query_threshold and _operation not in _warning_logged_queries:
        _warning_logged_queries.add(_operation)
        logger.warning(
            "Query count threshold exceeded: operation=%s queries=%d threshold=%d",
            _operation, query_count, query_threshold
        )
    if total_bytes >= bytes_threshold and _operation not in _warning_logged_bytes:
        _warning_logged_bytes.add(_operation)
        logger.warning(
            "Result bytes threshold exceeded: operation=%s total_bytes=%d threshold=%d",
            _operation, total_bytes, bytes_threshold
        )


def record_db_result_bytes(result_bytes: int, operation: str = "unknown") -> None:
    """Report an estimate for a materialized result without recounting its query."""
    with _metrics_lock:
        db_metrics["result_bytes"] += max(0, result_bytes)
        total_bytes = db_metrics["result_bytes"]
    
    bytes_threshold = _get_result_bytes_warning_threshold()
    if total_bytes >= bytes_threshold and operation not in _warning_logged_bytes:
        _warning_logged_bytes.add(operation)
        logger.warning(
            "Result bytes threshold exceeded: operation=%s total_bytes=%d threshold=%d",
            operation, total_bytes, bytes_threshold
        )


def metrics_snapshot() -> tuple[dict[str, int], dict[str, int]]:
    with _metrics_lock:
        return dict(cache_metrics), dict(db_metrics)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL") or os.getenv("CACHE_REDIS_URL")
DEFAULT_TTL = 300  # 5 minutes
_EPOCH_TTL = 300
_GET_WRITE_EPOCH = """
local epoch = redis.call('GET', KEYS[1])
if epoch then return epoch end
local now = redis.call('TIME')
epoch = ARGV[1] .. ':' .. now[1] .. ':' .. now[2]
redis.call('SET', KEYS[1], epoch, 'EX', ARGV[2])
return epoch
"""
_FENCED_SET = """
if redis.call('GET', KEYS[2]) ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
return 1
"""
_FENCED_DELETE = """
redis.call('DEL', KEYS[2])
return redis.call('DEL', KEYS[1])
"""


def _positive_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        return value if 0 < value < 300 else default
    except ValueError:
        return default


def _prefix_pattern(prefix: str) -> str:
    return "".join(f"\\{char}" if char in "\\*?[]" else char for char in prefix) + "*"


# ---------------------------------------------------------------------------
# Redis Async Cache Backend
# ---------------------------------------------------------------------------
class RedisCache:
    """Async Redis cache with JSON serialization and TTL support."""

    def __init__(self, url: str = REDIS_URL, default_ttl: int = DEFAULT_TTL, ping_interval_seconds: float = 30.0):
        self.url = url
        self.default_ttl = default_ttl
        self.ping_interval_seconds = float(ping_interval_seconds)
        self._client: Optional["redis.Redis"] = None
        self._connected = False
        self._last_ping_at: float = 0.0
        self._next_connect_at = 0.0
        self._failures = 0
        self._connect_lock = asyncio.Lock()

    def _unavailable(self) -> None:
        self._connected = False
        self._failures += 1
        _record_cache_metric("redis_errors")
        self._next_connect_at = time.monotonic() + min(60.0, 2 ** min(self._failures, 6))

    async def _disconnect(self) -> None:
        client, self._client = self._client, None
        self._unavailable()
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                logger.warning("Redis cache connection cleanup failed")

    async def _ensure_connected(self) -> bool:
        """Lazy connection to Redis with bounded periodic health pings."""
        if not REDIS_AVAILABLE or not self.url or os.getenv("REDIS_ENABLED", "true").lower() != "true":
            return False
        now = time.monotonic()
        if now < self._next_connect_at:
            return False
        if self._connected and self._client:
            if now - self._last_ping_at < self.ping_interval_seconds:
                return True
            try:
                await self._client.ping()
                self._last_ping_at = now
                return True
            except Exception:
                await self._disconnect()
                logger.warning("Redis cache health check failed; using local fallback")
                return False

        async with self._connect_lock:
            if self._connected and self._client:
                return True
            if time.monotonic() < self._next_connect_at:
                return False
            try:
                retry = Retry(ExponentialBackoff(cap=0.25), 1)
                client = redis.from_url(
                    self.url,
                    decode_responses=True,
                    socket_connect_timeout=_positive_env("REDIS_CONNECT_TIMEOUT", 3),
                    socket_timeout=_positive_env("REDIS_SOCKET_TIMEOUT", 3),
                    max_connections=int(_positive_env("REDIS_MAX_CONNECTIONS", 10)),
                    retry=retry,
                    retry_on_error=[RedisConnectionError, RedisTimeoutError],
                )
                self._client = client
                await client.ping()
                self._connected = True
                self._failures = 0
                self._last_ping_at = time.monotonic()
                logger.info("Redis cache connected")
                return True
            except Exception:
                await self._disconnect()
                logger.warning("Redis cache unavailable; using local fallback")
                return False

    async def get(self, key: str) -> Optional[Any]:
        _, value = await self.lookup(key)
        return value

    async def lookup(self, key: str) -> tuple[bool, Any]:
        """Distinguish an authoritative miss from a failed Redis command."""
        if not await self._ensure_connected():
            return False, None
        try:
            data = await self._client.get(key)
            return True, json.loads(data) if data is not None else None
        except Exception:
            await self._disconnect()
            logger.warning("Redis GET failed; using local fallback")
            return False, None

    async def set(
        self, key: str, value: Any, ttl: Optional[int] = None, *,
        epoch_key: Optional[str] = None, is_current: Optional[Callable[[], bool]] = None,
    ) -> Optional[bool]:
        """Return None if fenced, False if unavailable, or True if committed."""
        if not await self._ensure_connected():
            return False
        try:
            client = self._client
            encoded = json.dumps(value)
            if epoch_key is not None:
                epoch = await client.eval(_GET_WRITE_EPOCH, 1, epoch_key, uuid4().hex, _EPOCH_TTL)
                if is_current is not None and not is_current():
                    return None
                written = await client.eval(_FENCED_SET, 2, key, epoch_key, epoch, encoded, ttl or self.default_ttl)
                return True if written else None
            await client.set(key, encoded, ex=ttl or self.default_ttl)
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis SET failed; using local fallback")
            return False

    async def delete(self, key: str, *, epoch_key: Optional[str] = None) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            if epoch_key is not None:
                await self._client.eval(_FENCED_DELETE, 2, key, epoch_key)
            else:
                await self._client.delete(key)
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis DELETE failed; local entries invalidated")
            return False

    async def clear_prefix(self, prefix: str, *, epoch_key: Optional[str] = None) -> bool:
        """Delete only keys matching ``prefix*`` via SCAN (avoids global FLUSHDB)."""
        if not await self._ensure_connected():
            return False
        try:
            if epoch_key is not None:
                await self._client.delete(epoch_key)
            cursor = 0
            while True:
                cursor, keys = await self._client.scan(cursor=cursor, match=_prefix_pattern(prefix), count=200)
                if keys:
                    await self._client.delete(*keys)
                if cursor == 0:
                    break
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis namespace invalidation failed")
            return False

    async def publish_invalidation(self, channel: str, message: str) -> int:
        if not await self._ensure_connected():
            return 0
        try:
            return await self._client.publish(channel, message)
        except Exception:
            _record_cache_metric("redis_errors")
            logger.warning("Redis cache notification failed")
            return 0

    async def clear(self) -> bool:
        """Refuse global FLUSHDB on shared Redis; use clear_prefix(prefix) instead."""
        logger.warning("Refusing global Redis FLUSHDB; use clear_prefix(namespace) for isolated invalidation.")
        return False

    async def close(self):
        if self._client:
            client, self._client = self._client, None
            await client.aclose()
        self._connected = False


# ---------------------------------------------------------------------------
# Best-effort Redis wake-up notifications (never authoritative)
# ---------------------------------------------------------------------------
_WAKEUP_LOCAL_LOCK = threading.Lock()
_WAKEUP_LOCAL_LISTENERS: dict[str, set["queue.Queue"]] = {}
_DEFAULT_WAKEUP = None
_DEFAULT_WAKEUP_LOCK = threading.Lock()


def wakeup_channel(topic: str) -> str:
    """Return an environment-namespaced wake-up channel for ``topic``."""
    configured_prefix = os.getenv("REDIS_KEY_PREFIX", "").strip(":")
    environment = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
    prefix = configured_prefix or f"stockpulse:{environment}"
    return f"{prefix}:wakeup:{str(topic).strip(':')}"


class RedisWakeup:
    """Best-effort pub/sub wake-up hints with bounded, non-spinning fallback waits.

    ``wait`` only signals that work *may* be available; callers must always read
    durable state from PostgreSQL. Redis failures degrade to local/bounded waits
    and never raise or hang past ``timeout``.
    """

    def __init__(
        self,
        url: Optional[str] = None,
        *,
        client: Any = None,
        enabled: Optional[bool] = None,
        connect_timeout: Optional[float] = None,
        socket_timeout: Optional[float] = None,
    ):
        self.url = url if url is not None else (os.getenv("REDIS_URL") or os.getenv("CACHE_REDIS_URL"))
        self.enabled = enabled
        self._connect_timeout = float(connect_timeout if connect_timeout is not None else _positive_env("REDIS_CONNECT_TIMEOUT", 3))
        self._socket_timeout = float(socket_timeout if socket_timeout is not None else _positive_env("REDIS_SOCKET_TIMEOUT", 3))
        self._client = client
        self._owns_client = client is None
        self._client_lock = threading.Lock()
        self._next_connect_at = 0.0
        self._failures = 0

    def _redis_enabled(self) -> bool:
        if self.enabled is False:
            return False
        if self.enabled is not True and os.getenv("REDIS_ENABLED", "true").lower() != "true":
            return False
        return self._client is not None or bool(REDIS_AVAILABLE and self.url)

    def _circuit_open(self) -> bool:
        return time.monotonic() < self._next_connect_at

    def _get_client(self):
        if not self._redis_enabled():
            return None
        with self._client_lock:
            if time.monotonic() < self._next_connect_at:
                return None
            if self._client is not None:
                return self._client
            try:
                client = redis_sync.Redis.from_url(
                    self.url,
                    decode_responses=True,
                    socket_connect_timeout=self._connect_timeout,
                    socket_timeout=self._socket_timeout,
                    max_connections=int(_positive_env("REDIS_MAX_CONNECTIONS", 10)),
                    retry=SyncRetry(ExponentialBackoff(cap=0.1), 1),
                    retry_on_error=[RedisConnectionError, RedisTimeoutError],
                )
                self._client = client
                return client
            except Exception:
                self._mark_unavailable_locked()
                logger.warning("Redis wake-up client unavailable; using fallback waits")
                return None

    def _mark_unavailable(self) -> None:
        with self._client_lock:
            self._mark_unavailable_locked()

    def _mark_unavailable_locked(self) -> None:
        self._failures += 1
        self._next_connect_at = time.monotonic() + min(30.0, float(2 ** min(self._failures, 4)))
        _record_cache_metric("redis_errors")

    def publish_local(self, channel: str, payload: Any = "1") -> int:
        """Notify same-process waiters on ``channel`` without Redis."""
        with _WAKEUP_LOCAL_LOCK:
            listeners = list(_WAKEUP_LOCAL_LISTENERS.get(channel, ()))
        for listener in listeners:
            try:
                listener.put_nowait(payload)
            except Exception:
                pass
        return len(listeners)

    def publish(self, channel: str, payload: Any = "1") -> bool:
        """Publish a best-effort wake-up hint; True iff Redis accepted it."""
        # In-process wake-ups still help local workers, but never gate durability.
        self.publish_local(channel, payload)
        client = self._get_client()
        if client is None:
            return False
        try:
            if payload is None:
                message: Any = "1"
            elif isinstance(payload, (str, bytes)):
                message = payload
            else:
                message = json.dumps(payload, default=str, separators=(",", ":"))
            client.publish(channel, message)
            return True
        except Exception:
            self._mark_unavailable()
            logger.warning("Redis wake-up publish failed; fallback polling remains active")
            return False

    async def apublish(self, channel: str, payload: Any = "1") -> bool:
        """Async wrapper for :meth:`publish` that never blocks the event loop."""
        return await asyncio.to_thread(self.publish, channel, payload)

    def wait(self, channel: str, timeout: float, *, stop_event: Optional[threading.Event] = None) -> bool:
        """Block up to ``timeout`` seconds for a wake-up on ``channel``.

        Returns True if a wake-up arrived, False on timeout/stop/unavailability.
        """
        duration = max(0.0, float(timeout if timeout is not None else 0.0))
        deadline = time.monotonic() + duration
        local_q: "queue.Queue" = queue.Queue()

        with _WAKEUP_LOCAL_LOCK:
            _WAKEUP_LOCAL_LISTENERS.setdefault(channel, set()).add(local_q)

        pubsub = None
        subscribed = False

        def close_pubsub():
            nonlocal pubsub, subscribed
            current, pubsub = pubsub, None
            if current is None:
                return
            if subscribed and hasattr(current, "unsubscribe"):
                try:
                    current.unsubscribe(channel)
                except Exception:
                    pass
            subscribed = False
            if hasattr(current, "close"):
                try:
                    current.close()
                except Exception:
                    pass

        try:
            pubsub_failed = False
            while True:
                if stop_event is not None and stop_event.is_set():
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                slice_timeout = min(0.2, remaining)

                if pubsub is None and not pubsub_failed and not self._circuit_open():
                    client = self._get_client()
                    if client is not None and hasattr(client, "pubsub"):
                        try:
                            pubsub = client.pubsub(ignore_subscribe_messages=True)
                            pubsub.subscribe(channel)
                            subscribed = True
                        except Exception:
                            close_pubsub()
                            self._mark_unavailable()
                            pubsub_failed = True

                if pubsub is not None:
                    try:
                        message = pubsub.get_message(timeout=slice_timeout)
                    except Exception:
                        close_pubsub()
                        self._mark_unavailable()
                        pubsub_failed = True
                        continue
                    if message:
                        kind = message.get("type") if isinstance(message, dict) else "message"
                        if kind in (None, "message", "pmessage", b"message", b"pmessage"):
                            return True
                    # Pubsub slice expired without a message: also check local hints.
                    try:
                        local_q.get_nowait()
                        return True
                    except queue.Empty:
                        continue

                # No active Redis pubsub: sleep on local queue without CPU spinning.
                try:
                    local_q.get(timeout=slice_timeout)
                    return True
                except queue.Empty:
                    continue
        finally:
            close_pubsub()
            with _WAKEUP_LOCAL_LOCK:
                listeners = _WAKEUP_LOCAL_LISTENERS.get(channel)
                if listeners is not None:
                    listeners.discard(local_q)
                    if not listeners:
                        _WAKEUP_LOCAL_LISTENERS.pop(channel, None)

    async def wait_async(
        self, channel: str, timeout: float, *, stop_event: Optional[threading.Event] = None,
    ) -> bool:
        """Async wrapper for :meth:`wait` that never blocks the event loop."""
        return await asyncio.to_thread(self.wait, channel, timeout, stop_event=stop_event)

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            client, self._client = self._client, None
            try:
                client.close()
            except Exception:
                logger.warning("Redis wake-up client cleanup failed")


def get_default_wakeup() -> RedisWakeup:
    """Return the shared process-wide :class:`RedisWakeup` instance."""
    global _DEFAULT_WAKEUP
    with _DEFAULT_WAKEUP_LOCK:
        if _DEFAULT_WAKEUP is None:
            _DEFAULT_WAKEUP = RedisWakeup()
        return _DEFAULT_WAKEUP


# ---------------------------------------------------------------------------
# In-Memory Fallback Cache (bounded LRU + TTL)
# ---------------------------------------------------------------------------
class MemoryCache:
    """Bounded in-memory LRU cache with TTL - used when Redis is unavailable."""

    def __init__(self, ttl_seconds: int = DEFAULT_TTL, max_size: int = 10_000):
        self.cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self.ttl = ttl_seconds
        self.max_size = max(1, int(max_size))
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key in self.cache:
                value, expires_at = self.cache[key]
                if time.monotonic() < expires_at:
                    self.cache.move_to_end(key)
                    return value
                del self.cache[key]
        return None

    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        with self._lock:
            self.cache[key] = (value, time.monotonic() + (self.ttl if ttl is None else ttl))
            self.cache.move_to_end(key)
            while len(self.cache) > self.max_size:
                self.cache.popitem(last=False)

    def delete(self, key: str) -> bool:
        with self._lock:
            return self.cache.pop(key, None) is not None

    def clear_prefix(self, prefix: str) -> int:
        with self._lock:
            keys = [k for k in self.cache if k.startswith(prefix)]
            for key in keys:
                del self.cache[key]
            return len(keys)

    def clear(self):
        with self._lock:
            self.cache.clear()

    def cleanup(self):
        with self._lock:
            now = time.monotonic()
            expired = [key for key, (_, expires_at) in self.cache.items() if now >= expires_at]
            for key in expired:
                del self.cache[key]


# ---------------------------------------------------------------------------
# Unified Cache Interface (sync + async)
# ---------------------------------------------------------------------------
class _KeyVersion:
    """An identity token retained only while an operation uses this version."""


class Cache:
    """
    Unified cache that uses Redis when available, otherwise falls back to memory.
    Provides both sync (for legacy) and async (for FastAPI) interfaces.
    """

    def __init__(self, ttl_seconds: int = DEFAULT_TTL, namespace: str = "", max_size: int = 10_000):
        self.ttl = ttl_seconds
        self.namespace = namespace
        configured_prefix = os.getenv("REDIS_KEY_PREFIX", "").strip(":")
        environment = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
        self.key_prefix = configured_prefix or (f"stockpulse:{environment}" if REDIS_URL else "")
        self._redis = RedisCache(default_ttl=ttl_seconds)
        self._memory = MemoryCache(ttl_seconds=ttl_seconds, max_size=max_size)
        self._state_lock = threading.RLock()
        self._flights: dict[tuple[asyncio.AbstractEventLoop, str], asyncio.Task] = {}
        self._versions: WeakValueDictionary[str, _KeyVersion] = WeakValueDictionary()
        self._invalidation_sequence = 0
        self._clear_generation = 0
        self._overflow_sequence = 0
        self._pending: dict[str, int] = {}
        self._block_shared = False
        # This scoped metadata key sits outside the namespace's data scan prefix.
        self._epoch_key = f"{self._key('')}\0cache-write-epoch"
        self._sync_lock = threading.RLock()
        self._sync_client = None
        self._sync_next_connect_at = 0.0

    def _key(self, key: str) -> str:
        return ":".join(part for part in (self.key_prefix, self.namespace, key) if part)

    def notification_channel(self, event: str) -> str:
        if not self.namespace:
            raise ValueError("Cache notifications require a namespace")
        return self._key(f"events:{event}")

    async def publish_wake_async(self) -> int:
        """Nudge listeners; zero subscribers or Redis failure is safe for pollers."""
        return await self._redis.publish_invalidation(self.notification_channel("wake"), "1")

    def _sync_redis(self, *, allow_running_loop: bool = False):
        if not allow_running_loop:
            try:
                asyncio.get_running_loop()
                return None  # Legacy reads and writes must not block an ASGI loop.
            except RuntimeError:
                pass
        with self._sync_lock:
            return self._connect_sync()

    def _connect_sync(self):
        if (
            not REDIS_AVAILABLE or not REDIS_URL
            or os.getenv("REDIS_ENABLED", "true").lower() != "true"
            or time.monotonic() < self._sync_next_connect_at
        ):
            return None
        if self._sync_client is None:
            try:
                self._sync_client = redis_sync.Redis.from_url(
                    REDIS_URL,
                    decode_responses=True,
                    socket_connect_timeout=_positive_env("REDIS_CONNECT_TIMEOUT", 3),
                    socket_timeout=_positive_env("REDIS_SOCKET_TIMEOUT", 3),
                    max_connections=int(_positive_env("REDIS_MAX_CONNECTIONS", 10)),
                    retry=SyncRetry(ExponentialBackoff(cap=0.25), 1),
                    retry_on_error=[RedisConnectionError, RedisTimeoutError],
                )
            except Exception:
                self._sync_failure()
        return self._sync_client

    def _sync_failure(self, failed_client=None):
        with self._sync_lock:
            if failed_client is not None and self._sync_client is not failed_client:
                _record_cache_metric("redis_errors")
                return
            client, self._sync_client = self._sync_client, None
            self._sync_next_connect_at = time.monotonic() + 5
        _record_cache_metric("redis_errors")
        logger.warning("Redis sync cache unavailable; using local fallback")
        if client is not None:
            try:
                client.close()
            except Exception:
                logger.warning("Redis sync cache connection cleanup failed")

    def _begin_invalidation(self, cache_key: str) -> tuple[int, bool]:
        with self._state_lock:
            self._invalidation_sequence += 1
            self._versions.pop(cache_key, None)
            removed = self._memory.delete(cache_key)
            for flight in [flight for flight in self._flights if flight[1] == cache_key]:
                del self._flights[flight]
            if cache_key in self._pending or len(self._pending) < self._memory.max_size:
                self._pending[cache_key] = self._invalidation_sequence
            else:
                # Never drop a tombstone and then trust the stale shared entry.
                self._overflow_sequence = self._invalidation_sequence
                self._block_shared = True
            return self._invalidation_sequence, removed

    def _finish_invalidation(self, cache_key: str, version: int) -> bool:
        with self._state_lock:
            if self._pending.get(cache_key) == version:
                del self._pending[cache_key]
            return not self._block_shared and cache_key not in self._pending

    def _read_result(self, cache_key: str, version: _KeyVersion, available: bool, value: Any = None) -> Any:
        with self._state_lock:
            if self._versions.get(cache_key) is not version:
                # Do not return a value read concurrently with an invalidation.
                value = None
            elif available:
                self._memory.delete(cache_key)
                _record_cache_metric("redis_hits" if value is not None else "misses")
                return value
            else:
                _record_cache_metric("fallbacks")
                if os.getenv("CACHE_FALLBACK_ENABLED", "true").lower() == "true":
                    value = self._memory.get(cache_key)
        _record_cache_metric("hits" if value is not None else "misses")
        return value

    def _write_result(
        self, cache_key: str, version: _KeyVersion, written: Optional[bool], value: Any, ttl: Optional[int],
    ) -> None:
        with self._state_lock:
            if written is None or self._versions.get(cache_key) is not version:
                return
            if written:
                self._memory.delete(cache_key)
            elif os.getenv("CACHE_FALLBACK_ENABLED", "true").lower() == "true":
                self._memory.set(cache_key, value, ttl)

    def _can_write_shared(self, cache_key: str, version: _KeyVersion) -> bool:
        with self._state_lock:
            return not self._block_shared and self._versions.get(cache_key) is version

    def _current_version(self, cache_key: str) -> _KeyVersion:
        """Caller holds the state lock."""
        version = self._versions.get(cache_key)
        if version is None:
            version = self._versions[cache_key] = _KeyVersion()
        return version

    def _shared_state(self, cache_key: str) -> tuple[_KeyVersion, bool, Optional[int]]:
        with self._state_lock:
            return self._current_version(cache_key), self._block_shared, self._pending.get(cache_key)

    def _publish_invalidation_sync(self, client, cache_key: str) -> None:
        if self.namespace:
            try:
                client.publish(self.notification_channel("invalidate"), self._invalidation_message(cache_key))
            except Exception:
                _record_cache_metric("redis_errors")
                logger.warning("Redis cache notification failed")

    def _invalidate_redis_sync(self, client, cache_key: str, version: int) -> tuple[bool, bool]:
        try:
            removed = bool(client.eval(_FENCED_DELETE, 2, cache_key, self._epoch_key))
        except Exception:
            self._sync_failure(client)
            return False, False
        ready = self._finish_invalidation(cache_key, version)
        self._publish_invalidation_sync(client, cache_key)
        return ready, removed

    def _invalidation_message(self, cache_key: str) -> str:
        # A fixed-size key fingerprint and unique version, never a raw key/value.
        return f"{sha256(cache_key.encode()).hexdigest()}:{uuid4().hex}"

    # ---- Sync interface ----
    def get(self, key: str) -> Optional[Any]:
        cache_key = self._key(key)
        version, blocked, pending = self._shared_state(cache_key)
        client = None if blocked else self._sync_redis()
        if client is not None and (pending is None or self._invalidate_redis_sync(client, cache_key, pending)[0]):
            try:
                data = client.get(cache_key)
                return self._read_result(cache_key, version, True, json.loads(data) if data is not None else None)
            except Exception:
                self._sync_failure(client)
        return self._read_result(cache_key, version, False)

    def set(self, key: str, value: Any):
        cache_key = self._key(key)
        version, blocked, pending = self._shared_state(cache_key)
        client = None if blocked else self._sync_redis()
        written = False
        if client is not None and (pending is None or self._invalidate_redis_sync(client, cache_key, pending)[0]):
            try:
                encoded = json.dumps(value)
                epoch = client.eval(_GET_WRITE_EPOCH, 1, self._epoch_key, uuid4().hex, _EPOCH_TTL)
                if not self._can_write_shared(cache_key, version):
                    return
                committed = client.eval(_FENCED_SET, 2, cache_key, self._epoch_key, epoch, encoded, self.ttl)
                written = True if committed else None
            except Exception:
                self._sync_failure(client)
        self._write_result(cache_key, version, written, value, None)

    def invalidate_sync(self, key: str) -> bool:
        """Invalidate immediately using native sync Redis, even from a running loop."""
        cache_key = self._key(key)
        version, removed = self._begin_invalidation(cache_key)
        client = self._sync_redis(allow_running_loop=True)
        if client is not None:
            _, remote_removed = self._invalidate_redis_sync(client, cache_key, version)
            removed |= remote_removed
        return removed

    def delete(self, key: str) -> bool:
        return self.invalidate_sync(key)

    def _begin_clear(self) -> tuple[int, int]:
        with self._state_lock:
            self._clear_generation += 1
            self._versions.clear()
            self._flights.clear()
            self._memory.clear()
            if self.namespace:
                self._block_shared = True
            return self._clear_generation, self._invalidation_sequence

    def _finish_clear(self, generation: int, pending_cutoff: int) -> None:
        with self._state_lock:
            if self._clear_generation == generation:
                self._pending = {key: seq for key, seq in self._pending.items() if seq > pending_cutoff}
                self._block_shared = self._overflow_sequence > pending_cutoff

    def clear(self):
        generation, pending_cutoff = self._begin_clear()
        client = self._sync_redis() if self.namespace else None
        if client is not None:
            try:
                client.delete(self._epoch_key)
                for key in client.scan_iter(match=_prefix_pattern(f"{self._key('')}:"), count=200):
                    client.delete(key)
            except Exception:
                self._sync_failure(client)
            else:
                self._finish_clear(generation, pending_cutoff)

    def cleanup(self):
        self._memory.cleanup()

    async def aget(self, key: str) -> Optional[Any]:
        cache_key = self._key(key)
        version, blocked, pending = self._shared_state(cache_key)
        if not blocked and (pending is None or await self._invalidate_redis_async(cache_key, pending)):
            if hasattr(self._redis, "lookup"):
                available, value = await self._redis.lookup(cache_key)
            else:
                value = await self._redis.get(cache_key)
                available = value is not None or getattr(self._redis, "_connected", False)
            return self._read_result(cache_key, version, available, value)
        return self._read_result(cache_key, version, False)

    async def aset(self, key: str, value: Any, ttl: Optional[int] = None):
        await self._aset(key, value, ttl)

    async def _aset(self, key: str, value: Any, ttl: Optional[int], version: Optional[_KeyVersion] = None):
        cache_key = self._key(key)
        current, blocked, pending = self._shared_state(cache_key)
        if version is not None and version is not current:
            return
        written = False
        if not blocked and (pending is None or await self._invalidate_redis_async(cache_key, pending)):
            if isinstance(self._redis, RedisCache):
                written = await self._redis.set(
                    cache_key, value, ttl or self.ttl, epoch_key=self._epoch_key,
                    is_current=lambda: self._can_write_shared(cache_key, current),
                )
            else:
                written = await self._redis.set(cache_key, value, ttl or self.ttl)
        self._write_result(cache_key, current, written, value, ttl)

    async def aget_or_set(self, key: str, fetch: Callable[[], Any], ttl: Optional[int] = None) -> Any:
        """Coalesce concurrent misses for one process; never cache failed fetches."""
        value = await self.aget(key)
        if value is not None:
            return value
        flight = (asyncio.get_running_loop(), self._key(key))

        async def fill(version: _KeyVersion):
            cached_value = await self.aget(key)
            if cached_value is not None:
                return cached_value
            result = await fetch()
            if result is not None:
                await self._aset(key, result, ttl, version)
            return result

        def remove(done: asyncio.Task):
            with self._state_lock:
                if self._flights.get(flight) is done:
                    del self._flights[flight]

        with self._state_lock:
            task = self._flights.get(flight)
            if task is None:
                task = asyncio.create_task(fill(self._current_version(flight[1])))
                self._flights[flight] = task
                task.add_done_callback(remove)
        return await asyncio.shield(task)

    async def _invalidate_redis_async(self, cache_key: str, version: int) -> bool:
        if isinstance(self._redis, RedisCache):
            deleted = await self._redis.delete(cache_key, epoch_key=self._epoch_key)
        else:
            deleted = await self._redis.delete(cache_key)
        if not deleted and (isinstance(self._redis, RedisCache) or not getattr(self._redis, "_connected", False)):
            return False
        ready = self._finish_invalidation(cache_key, version)
        if self.namespace and hasattr(self._redis, "publish_invalidation"):
            await self._redis.publish_invalidation(self.notification_channel("invalidate"), self._invalidation_message(cache_key))
        return ready

    async def invalidate_async(self, key: str) -> bool:
        cache_key = self._key(key)
        version, removed = self._begin_invalidation(cache_key)
        return await self._invalidate_redis_async(cache_key, version) or removed

    async def adelete(self, key: str) -> bool:
        return await self.invalidate_async(key)

    async def aclear(self):
        generation, pending_cutoff = self._begin_clear()
        if self.namespace and hasattr(self._redis, "clear_prefix"):
            prefix = f"{self._key('')}:"
            if isinstance(self._redis, RedisCache):
                cleared = await self._redis.clear_prefix(prefix, epoch_key=self._epoch_key)
            else:
                cleared = await self._redis.clear_prefix(prefix)
            if cleared:
                self._finish_clear(generation, pending_cutoff)
        else:
            logger.warning("Cache.aclear() without namespace clears local memory only; refusing global Redis flush.")

    async def close(self):
        await self._redis.close()


# ---------------------------------------------------------------------------
# Pre-configured Cache Instances (backward compatible)
# ---------------------------------------------------------------------------
stock_cache = Cache(ttl_seconds=300, namespace="stock")
indicator_cache = Cache(ttl_seconds=600, namespace="indicator")
price_cache = Cache(ttl_seconds=30, namespace="price")


# ---------------------------------------------------------------------------
# Decorators (sync + async)
# ---------------------------------------------------------------------------
def cached(cache_instance: Cache):
    """Sync decorator for backward compatibility."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            key = f"{func.__name__}:{str(args)}:{str(kwargs)}"
            result = cache_instance.get(key)
            if result is not None:
                return result
            result = func(*args, **kwargs)
            if result is not None:
                cache_instance.set(key, result)
            return result
        return wrapper
    return decorator


def async_cached(cache_instance: Cache):
    """Async decorator for FastAPI endpoints."""
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            key = f"{func.__name__}:{str(args)}:{str(kwargs)}"
            result = await cache_instance.aget(key)
            if result is not None:
                return result
            result = await func(*args, **kwargs)
            if result is not None:
                await cache_instance.aset(key, result)
            return result
        return wrapper
    return decorator
