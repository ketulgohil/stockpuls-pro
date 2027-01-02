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


def _conservation_mode_enabled() -> bool:
    if os.getenv("CACHE_CONSERVATION_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    from core.db_usage import conservation_policy
    return conservation_policy()["level"] in {"conservation", "aggressive", "suspend_optional"}


def _conservation_ttl_multiplier() -> float:
    if os.getenv("CACHE_CONSERVATION_MODE", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        from core.db_usage import conservation_ttl_multiplier
        return conservation_ttl_multiplier()
    try:
        value = float(os.getenv("CACHE_CONSERVATION_TTL_MULTIPLIER", "4"))
        return value if 1.0 <= value <= 100.0 else 4.0
    except ValueError:
        return 4.0


_REDIS_BUDGET_CACHE_LOCK = threading.Lock()
_REDIS_BUDGET_CACHE: tuple[float, bool] = (0.0, True)


def _redis_optional_writes_allowed() -> bool:
    """Lightweight TTL-cached (30s) in-memory check; zero Redis or Neon commands.

    Returns False when Upstash Redis enters target critical conservation (>=90%
    of target) or hard-quota critical/restricted state. Never used to skip
    invalidations, deletes, locks, or safety counters.
    """
    global _REDIS_BUDGET_CACHE
    now = time.monotonic()
    with _REDIS_BUDGET_CACHE_LOCK:
        cached_at, cached_allowed = _REDIS_BUDGET_CACHE
        if now - cached_at < 30.0:
            return cached_allowed
    allowed = True
    try:
        from core.resources.budget_manager import get_budget_manager
        from core.resources.policy import WorkloadClass, get_policy_engine
        from core.resources.providers import load_provider_config
        from core.resources.usage_tracker import get_resource_tracker

        cfg = load_provider_config()
        if cfg.uses_upstash:
            cmds = float(get_resource_tracker().snapshot().get("redis", {}).get("commands_total", 0) or 0)
            if cmds > 0:
                forecast = get_budget_manager().forecast_or_none(
                    "upstash_redis", cmds, measurement_source="app_estimated"
                )
                if forecast is not None:
                    decision = get_policy_engine().decide("upstash_redis", WorkloadClass.P3_DEFERRABLE, forecast)
                    allowed = bool(decision.allowed)
        else:
            # Local Redis is never throttled by Upstash monthly command quotas;
            # only respect local Redis memory pressure when critical.
            from core.resources.local_monitor import get_local_resource_monitor
            snap = get_local_resource_monitor().snapshot()
            if snap.get("component_states", {}).get("redis_memory") == "critical":
                allowed = False
    except Exception:
        allowed = True
    with _REDIS_BUDGET_CACHE_LOCK:
        _REDIS_BUDGET_CACHE = (now, allowed)
    return allowed


def _reset_redis_budget_gate_cache_for_tests() -> None:
    global _REDIS_BUDGET_CACHE
    with _REDIS_BUDGET_CACHE_LOCK:
        _REDIS_BUDGET_CACHE = (0.0, True)


def _record_redis_cmd(command: str, component: str = "cache_async", *, failed: bool = False, is_lua: bool = False) -> None:
    try:
        from core.resources.usage_tracker import get_resource_tracker
        get_resource_tracker().record_redis_command(command, component=component, failed=failed, is_lua=is_lua)
    except Exception:
        pass


def _record_cache_metric(name: str) -> None:
    with _metrics_lock:
        cache_metrics[name] += 1
        if name == "redis_hits":
            cache_metrics["hits"] += 1
    try:
        from core.resources.usage_tracker import get_resource_tracker
        tracker = get_resource_tracker()
        if name in {"hits", "redis_hits"}:
            tracker.record_redis_cache_event("hit")
        elif name == "misses":
            tracker.record_redis_cache_event("miss")
        elif name == "fallbacks":
            tracker.record_redis_cache_event("fallback")
    except Exception:
        pass


def record_db_query(_operation: str, result_bytes: int = 0) -> None:
    """Count a query not already observed by an engine listener."""
    from core.db_usage import record_query
    record_query(result_bytes)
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
    from core.db_usage import record_result_bytes
    record_result_bytes(result_bytes)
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
DEFAULT_MAX_TTL_SECONDS = 3600
NAMESPACE_MAX_TTL_SECONDS = {
    "stock": 3600,
    "indicator": 3600,
    "price": 300,
    "market-sessions": 3600,
    "market-overview": 300,
    "market-movers": 300,
    "market-pulse": 300,
    "market-breadth": 300,
    "dashboard-macro": 300,
    "dashboard-signals": 600,
    "dashboard-stock-detail": 600,
    "scanner-universe": 86400,
    "scanner-daily": 1800,
    "scanner-orb": 300,
    "alert-rules": 300,
    "alert-clock": 60,
    "backtest-results": 86400,
}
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


def _max_ttl_env_name(namespace: str) -> str:
    normalized = "".join(char if char.isalnum() else "_" for char in namespace.upper())
    return f"CACHE_MAX_TTL_{normalized}"


def _resolve_max_ttl(namespace: str, explicit: Optional[int] = None) -> int:
    """Resolve per-namespace max TTL: explicit arg > env override > namespace default."""
    if explicit is not None:
        try:
            value = int(explicit)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    if namespace:
        for env_name in (_max_ttl_env_name(namespace), f"CACHE_MAX_TTL_{namespace.upper()}"):
            raw = os.getenv(env_name)
            if raw:
                try:
                    value = int(float(raw))
                    if value > 0:
                        return value
                except (TypeError, ValueError):
                    pass
    return int(NAMESPACE_MAX_TTL_SECONDS.get(namespace, DEFAULT_MAX_TTL_SECONDS))


def _prefix_pattern(prefix: str) -> str:
    return "".join(f"\\{char}" if char in "\\*?[]" else char for char in prefix) + "*"


# ---------------------------------------------------------------------------
# Redis Async Cache Backend
# ---------------------------------------------------------------------------
_DEFAULT_PING_INTERVAL_SECONDS = 300.0
def _resolve_ping_interval(explicit: Optional[float]) -> float:
    if explicit is not None:
        return max(1.0, float(explicit))
    try:
        raw = os.getenv("REDIS_PING_INTERVAL_SECONDS", str(_DEFAULT_PING_INTERVAL_SECONDS))
        return max(30.0, min(3600.0, float(raw)))
    except (TypeError, ValueError):
        return _DEFAULT_PING_INTERVAL_SECONDS


def _jitter_ttl(ttl: Optional[int], max_ttl: Optional[int] = None) -> Optional[int]:
    """Add bounded positive jitter (up to +10%) for TTLs >= 60s to avoid synchronized expirations."""
    if ttl is None or ttl <= 0:
        return ttl
    base = int(ttl)
    if base < 60:
        return base
    import random
    jittered = base + random.randint(0, max(1, base // 10))
    if max_ttl is not None and max_ttl > 0:
        return min(jittered, int(max_ttl))
    return jittered


class _SharedAsyncRedisEntry:
    """Centralized owner for one loop-scoped async Redis client shared across namespaces."""

    __slots__ = ("url", "client", "lock", "last_ping_at", "consumers")

    def __init__(self, url: str) -> None:
        self.url = url
        self.client: Any = None
        self.lock = asyncio.Lock()
        self.last_ping_at: float = 0.0
        self.consumers: set[int] = set()


_SHARED_ASYNC_POOLS: dict[tuple[int, str], _SharedAsyncRedisEntry] = {}
_SHARED_ASYNC_POOLS_LOCK = threading.Lock()


def _get_shared_async_entry(loop: asyncio.AbstractEventLoop, url: str) -> _SharedAsyncRedisEntry:
    pool_key = (id(loop), url)
    with _SHARED_ASYNC_POOLS_LOCK:
        entry = _SHARED_ASYNC_POOLS.get(pool_key)
        if entry is None:
            entry = _SharedAsyncRedisEntry(url)
            _SHARED_ASYNC_POOLS[pool_key] = entry
        return entry


class RedisCache:
    """Async Redis cache with JSON serialization, shared pool, and TTL support."""

    def __init__(self, url: str = REDIS_URL, default_ttl: int = DEFAULT_TTL, ping_interval_seconds: Optional[float] = None):
        self.url = url
        self.default_ttl = default_ttl
        self.ping_interval_seconds = _resolve_ping_interval(ping_interval_seconds)
        self._client: Optional["redis.Redis"] = None
        self._shared_entry: Optional[_SharedAsyncRedisEntry] = None
        self._uses_shared_pool = False
        self._connected = False
        self._last_ping_at: float = 0.0
        self._next_connect_at = 0.0
        self._failures = 0
        self._connect_lock = asyncio.Lock()

    def _touch_activity(self) -> None:
        now = time.monotonic()
        self._last_ping_at = now
        if self._shared_entry is not None:
            self._shared_entry.last_ping_at = now

    def _unavailable(self) -> None:
        self._connected = False
        self._failures += 1
        _record_cache_metric("redis_errors")
        self._next_connect_at = time.monotonic() + min(60.0, 2 ** min(self._failures, 6))

    async def _disconnect(self, failed_client: Any = None) -> None:
        client = failed_client if failed_client is not None else self._client
        if failed_client is not None and self._client is not None and self._client is not failed_client:
            # Stale failure from an obsolete client; never tear down the active client.
            return
        self._client = None
        entry = self._shared_entry
        self._shared_entry = None
        self._uses_shared_pool = False
        self._unavailable()
        should_close = False
        if entry is not None:
            async with entry.lock:
                entry.consumers.discard(id(self))
                if client is not None and entry.client is client:
                    entry.client = None
                    entry.last_ping_at = 0.0
                    should_close = True
        elif client is not None:
            should_close = True
        if should_close and client is not None:
            try:
                await client.aclose()
            except Exception:
                logger.warning("Redis cache connection cleanup failed")

    async def _ensure_connected(self) -> bool:
        """Lazy connection to Redis using a loop-shared, refcounted client and shared activity timer."""
        if not REDIS_AVAILABLE or not self.url or os.getenv("REDIS_ENABLED", "true").lower() != "true":
            return False
        now = time.monotonic()
        if now < self._next_connect_at:
            return False
        if self._connected and self._client is not None:
            entry = self._shared_entry
            if entry is not None and entry.client is not self._client:
                # Shared client was replaced/evicted after another consumer's failure.
                self._client = None
                self._connected = False
            else:
                last_seen = max(self._last_ping_at, entry.last_ping_at if entry is not None else 0.0)
                if now - last_seen < self.ping_interval_seconds:
                    return True
                try:
                    await self._client.ping()
                    _record_redis_cmd("PING", "cache_async")
                    self._touch_activity()
                    return True
                except Exception:
                    _record_redis_cmd("PING", "cache_async", failed=True)
                    await self._disconnect(self._client)
                    logger.warning("Redis cache health check failed; using local fallback")
                    return False

        from core.resources.redis_manager import validate_redis_url
        validation = validate_redis_url(self.url)
        if not validation.valid:
            await self._disconnect()
            logger.warning("Redis cache URL rejected (reason=%s); using local fallback", validation.reason)
            return False

        loop = asyncio.get_running_loop()
        entry = _get_shared_async_entry(loop, self.url)
        async with entry.lock:
            if time.monotonic() < self._next_connect_at:
                return False
            if entry.client is None:
                client = None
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
                    await client.ping()
                    _record_redis_cmd("PING", "cache_async")
                    entry.client = client
                    entry.last_ping_at = time.monotonic()
                    try:
                        from core.resources.usage_tracker import get_resource_tracker
                        get_resource_tracker().record_redis_connection(failed=False)
                    except Exception:
                        pass
                except Exception:
                    if client is not None:
                        try:
                            await client.aclose()
                        except Exception:
                            pass
                    _record_redis_cmd("PING", "cache_async", failed=True)
                    try:
                        from core.resources.usage_tracker import get_resource_tracker
                        get_resource_tracker().record_redis_connection(failed=True)
                    except Exception:
                        pass
                    self._unavailable()
                    logger.warning("Redis cache unavailable; using local fallback")
                    return False
            entry.consumers.add(id(self))
            self._shared_entry = entry
            self._client = entry.client
            self._uses_shared_pool = True
            self._connected = True
            self._failures = 0
            self._last_ping_at = entry.last_ping_at
            logger.info("Redis cache connected")
            return True

    async def get(self, key: str) -> Optional[Any]:
        _, value = await self.lookup(key)
        return value

    async def lookup(self, key: str) -> tuple[bool, Any]:
        """Distinguish an authoritative miss from a failed Redis command."""
        if not await self._ensure_connected():
            return False, None
        try:
            data = await self._client.get(key)
            self._touch_activity()
            _record_redis_cmd("GET", "cache_async")
        except Exception:
            _record_redis_cmd("GET", "cache_async", failed=True)
            await self._disconnect()
            logger.warning("Redis GET failed; using local fallback")
            return False, None
        if data is None:
            return True, None
        try:
            return True, json.loads(data)
        except (TypeError, ValueError):
            logger.warning("Malformed JSON in async Redis cache; treating as miss")
            return True, None

    async def capture_write_epoch(self, epoch_key: str) -> tuple[bool, Optional[str]]:
        """Capture the namespace write epoch before source retrieval."""
        if not await self._ensure_connected():
            return False, None
        try:
            epoch = await self._client.eval(
                _GET_WRITE_EPOCH, 1, epoch_key, uuid4().hex, _EPOCH_TTL,
            )
            _record_redis_cmd("EVAL", "cache_async", is_lua=True)
            if not isinstance(epoch, str) or not epoch:
                return False, None
            return True, epoch
        except Exception:
            _record_redis_cmd("EVAL", "cache_async", failed=True, is_lua=True)
            await self._disconnect()
            logger.warning("Redis epoch capture failed; using local fallback")
            return False, None

    async def set(
        self, key: str, value: Any, ttl: Optional[int] = None, *,
        epoch_key: Optional[str] = None, epoch: Optional[str] = None,
        is_current: Optional[Callable[[], bool]] = None,
        max_ttl: Optional[int] = None,
    ) -> Optional[bool]:
        """Return None if fenced, False if unavailable, or True if committed."""
        if not await self._ensure_connected():
            return False
        try:
            encoded = json.dumps(value)
        except (TypeError, ValueError):
            logger.warning("Non-JSON-serializable value skipped for async Redis cache write")
            return None
        try:
            client = self._client
            if epoch_key is not None:
                if epoch is None:
                    return None
                if is_current is not None and not is_current():
                    return None
                written = await client.eval(_FENCED_SET, 2, key, epoch_key, epoch, encoded, _jitter_ttl(ttl or self.default_ttl, max_ttl))
                self._touch_activity()
                _record_redis_cmd("EVAL", "cache_async", is_lua=True)
                return True if written else None
            await client.set(key, encoded, ex=_jitter_ttl(ttl or self.default_ttl, max_ttl))
            self._touch_activity()
            _record_redis_cmd("SET", "cache_async")
            return True
        except Exception:
            _record_redis_cmd("EVAL" if epoch_key is not None else "SET", "cache_async", failed=True, is_lua=epoch_key is not None)
            await self._disconnect()
            logger.warning("Redis SET failed; using local fallback")
            return False

    async def delete(self, key: str, *, epoch_key: Optional[str] = None) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            if epoch_key is not None:
                await self._client.eval(_FENCED_DELETE, 2, key, epoch_key)
                _record_redis_cmd("EVAL", "cache_async", is_lua=True)
            else:
                await self._client.delete(key)
                _record_redis_cmd("DEL", "cache_async")
            return True
        except Exception:
            _record_redis_cmd("EVAL" if epoch_key is not None else "DEL", "cache_async", failed=True, is_lua=epoch_key is not None)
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
                _record_redis_cmd("DEL", "cache_async")
            cursor = 0
            while True:
                cursor, keys = await self._client.scan(cursor=cursor, match=_prefix_pattern(prefix), count=200)
                _record_redis_cmd("SCAN", "cache_async")
                if keys:
                    await self._client.delete(*keys)
                    _record_redis_cmd("DEL", "cache_async")
                if cursor == 0:
                    break
            self._touch_activity()
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis namespace invalidation failed")
            return False

    async def publish_invalidation(self, channel: str, message: str) -> int:
        if not await self._ensure_connected():
            return 0
        try:
            result = await self._client.publish(channel, message)
            _record_redis_cmd("PUBLISH", "cache_async")
            self._touch_activity()
            return result
        except Exception:
            _record_cache_metric("redis_errors")
            _record_redis_cmd("PUBLISH", "cache_async", failed=True)
            logger.warning("Redis cache notification failed")
            return 0

    async def clear(self) -> bool:
        """Refuse global FLUSHDB on shared Redis; use clear_prefix(prefix) instead."""
        logger.warning("Refusing global Redis FLUSHDB; use clear_prefix(namespace) for isolated invalidation.")
        return False

    async def close(self):
        client, self._client = self._client, None
        entry, self._shared_entry = self._shared_entry, None
        uses_shared = self._uses_shared_pool
        self._uses_shared_pool = False
        self._connected = False
        if uses_shared and entry is not None:
            should_close = False
            async with entry.lock:
                entry.consumers.discard(id(self))
                if not entry.consumers and entry.client is not None:
                    client = entry.client
                    entry.client = None
                    entry.last_ping_at = 0.0
                    should_close = True
            if should_close and client is not None:
                with _SHARED_ASYNC_POOLS_LOCK:
                    _SHARED_ASYNC_POOLS.pop((id(asyncio.get_running_loop()), entry.url), None)
                await client.aclose()
        elif client is not None:
            await client.aclose()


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
            _record_redis_cmd("PUBLISH", "wakeup")
            return True
        except Exception:
            _record_redis_cmd("PUBLISH", "wakeup", failed=True)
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


class _FillGeneration:
    """A cache fill generation captured before source-data retrieval."""

    __slots__ = ("cache_key", "version", "clear_generation", "epoch", "shared_allowed")

    def __init__(
        self,
        cache_key: str,
        version: _KeyVersion,
        clear_generation: int,
        epoch: Optional[str],
        shared_allowed: bool,
    ):
        self.cache_key = cache_key
        self.version = version
        self.clear_generation = clear_generation
        self.epoch = epoch
        self.shared_allowed = shared_allowed


class Cache:
    """
    Unified cache that uses Redis when available, otherwise falls back to memory.
    Provides both sync (for legacy) and async (for FastAPI) interfaces.
    """

    def __init__(
        self,
        ttl_seconds: int = DEFAULT_TTL,
        namespace: str = "",
        max_size: int = 10_000,
        max_ttl_seconds: Optional[int] = None,
    ):
        self.ttl = ttl_seconds
        self.namespace = namespace
        self.max_ttl_seconds = _resolve_max_ttl(namespace, max_ttl_seconds)
        configured_prefix = os.getenv("REDIS_KEY_PREFIX", "").strip(":")
        environment = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
        self.key_prefix = configured_prefix or (f"stockpulse:{environment}" if REDIS_URL else "")
        self._redis = RedisCache(default_ttl=ttl_seconds)
        self._memory = MemoryCache(ttl_seconds=self._effective_ttl(ttl_seconds), max_size=max_size)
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

    def _effective_ttl(self, ttl: Optional[int] = None) -> Optional[int]:
        """Return the bounded TTL; conservation mode extends but never exceeds namespace max."""
        base = self.ttl if ttl is None else ttl
        if base is None or base <= 0:
            return base
        effective = int(base)
        if _conservation_mode_enabled():
            effective = max(effective, int(round(base * _conservation_ttl_multiplier())))
        max_ttl = getattr(self, "max_ttl_seconds", None)
        if max_ttl is not None and max_ttl > 0:
            effective = min(effective, int(max_ttl))
        return effective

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
        if self._sync_client is not None:
            return self._sync_client
        from core.resources.redis_manager import get_shared_sync_redis_client
        return get_shared_sync_redis_client(REDIS_URL)

    def _sync_failure(self, failed_client=None, exc: Optional[BaseException] = None):
        with self._sync_lock:
            if failed_client is not None and self._sync_client is not None and self._sync_client is not failed_client:
                _record_cache_metric("redis_errors")
                return
            client, self._sync_client = self._sync_client, None
            if client is not None:
                self._sync_next_connect_at = time.monotonic() + 5
        _record_cache_metric("redis_errors")
        now = time.monotonic()
        last_warn = getattr(self, "_last_sync_warn_at", 0.0)
        if now - last_warn >= 30.0:
            self._last_sync_warn_at = now
            logger.warning("Redis sync cache unavailable; using local fallback")
        if client is not None:
            try:
                client.close()
            except Exception:
                logger.warning("Redis sync cache connection cleanup failed")
        elif failed_client is not None:
            try:
                from core.resources.redis_manager import record_shared_sync_failure
                record_shared_sync_failure(exc or ConnectionError("redis sync failure"), failed_client)
            except Exception:
                pass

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
        clear_generation: Optional[int] = None,
    ) -> None:
        with self._state_lock:
            if written is None or self._versions.get(cache_key) is not version:
                return
            if clear_generation is not None and self._clear_generation != clear_generation:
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

    def _generation_is_current_locked(self, generation: _FillGeneration) -> bool:
        return (
            self._clear_generation == generation.clear_generation
            and self._versions.get(generation.cache_key) is generation.version
        )

    def _backend_uses_epoch(self) -> bool:
        return isinstance(self._redis, RedisCache) or callable(getattr(self._redis, "eval", None))

    async def capture_generation(self, key: str) -> _FillGeneration:
        """Capture local version + Redis write epoch BEFORE source retrieval."""
        cache_key = self._key(key)
        with self._state_lock:
            blocked = self._block_shared
            pending = self._pending.get(cache_key)
        if pending is not None and not blocked:
            await self._invalidate_redis_async(cache_key, pending)
        with self._state_lock:
            version = self._current_version(cache_key)
            clear_generation = self._clear_generation
            blocked = self._block_shared
            pending = self._pending.get(cache_key)
        shared_allowed = not blocked and pending is None
        epoch = None
        if shared_allowed and isinstance(self._redis, RedisCache):
            shared_allowed, epoch = await self._redis.capture_write_epoch(self._epoch_key)
        elif shared_allowed and self._backend_uses_epoch():
            try:
                captured = await self._redis.eval(
                    _GET_WRITE_EPOCH, 1, self._epoch_key, uuid4().hex, _EPOCH_TTL,
                )
            except Exception:
                _record_cache_metric("redis_errors")
                shared_allowed = False
            else:
                if isinstance(captured, str) and captured:
                    epoch = captured
                else:
                    shared_allowed = False
        return _FillGeneration(cache_key, version, clear_generation, epoch, shared_allowed)

    def capture_generation_sync(self, key: str) -> _FillGeneration:
        """Capture local version + sync Redis write epoch BEFORE source retrieval."""
        cache_key = self._key(key)
        with self._state_lock:
            blocked = self._block_shared
            pending = self._pending.get(cache_key)
        if pending is not None and not blocked:
            client = self._sync_redis()
            if client is not None:
                self._invalidate_redis_sync(client, cache_key, pending)
        with self._state_lock:
            version = self._current_version(cache_key)
            clear_generation = self._clear_generation
            blocked = self._block_shared
            pending = self._pending.get(cache_key)
        shared_allowed = not blocked and pending is None
        epoch = None
        if shared_allowed:
            client = self._sync_redis()
            if client is None:
                shared_allowed = False
            else:
                try:
                    epoch = client.eval(
                        _GET_WRITE_EPOCH, 1, self._epoch_key, uuid4().hex, _EPOCH_TTL,
                    )
                    _record_redis_cmd("EVAL", "cache_sync", is_lua=True)
                    if not isinstance(epoch, str) or not epoch:
                        shared_allowed = False
                        epoch = None
                except Exception as exc:
                    _record_redis_cmd("EVAL", "cache_sync", failed=True, is_lua=True)
                    self._sync_failure(client, exc)
                    shared_allowed = False
                    epoch = None
                else:
                    if self._sync_client is None and epoch is not None:
                        from core.resources.redis_manager import record_shared_sync_success
                        record_shared_sync_success(client)
        return _FillGeneration(cache_key, version, clear_generation, epoch, shared_allowed)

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
            _record_redis_cmd("EVAL", "cache_sync", is_lua=True)
            if self._sync_client is None:
                from core.resources.redis_manager import record_shared_sync_success
                record_shared_sync_success(client)
        except Exception as exc:
            _record_redis_cmd("EVAL", "cache_sync", failed=True, is_lua=True)
            self._sync_failure(client, exc)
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
                _record_redis_cmd("GET", "cache_sync")
                if self._sync_client is None:
                    from core.resources.redis_manager import record_shared_sync_success
                    record_shared_sync_success(client)
            except Exception as exc:
                _record_redis_cmd("GET", "cache_sync", failed=True)
                self._sync_failure(client, exc)
            else:
                if data is None:
                    return self._read_result(cache_key, version, True, None)
                try:
                    decoded = json.loads(data)
                except (TypeError, ValueError):
                    logger.warning("Malformed JSON in Redis cache; treating as miss")
                    return self._read_result(cache_key, version, True, None)
                return self._read_result(cache_key, version, True, decoded)
        return self._read_result(cache_key, version, False)

    def set(self, key: str, value: Any, *, generation: Optional[_FillGeneration] = None):
        cache_key = self._key(key)
        if generation is None:
            generation = self.capture_generation_sync(key)
        if generation.cache_key != cache_key:
            return
        with self._state_lock:
            if not self._generation_is_current_locked(generation):
                return
            blocked = self._block_shared
            pending = self._pending.get(cache_key)
        version = generation.version
        written = False
        effective_ttl = self._effective_ttl()
        if generation.shared_allowed and not blocked and pending is None:
            client = self._sync_redis()
            if client is not None:
                try:
                    encoded = json.dumps(value)
                except (TypeError, ValueError):
                    logger.warning("Non-JSON-serializable value skipped for Redis cache write")
                    encoded = None
                if encoded is not None:
                    try:
                        with self._state_lock:
                            if not self._generation_is_current_locked(generation):
                                return
                        if not self._can_write_shared(cache_key, version):
                            return
                        committed = client.eval(
                            _FENCED_SET, 2, cache_key, self._epoch_key,
                            generation.epoch, encoded, effective_ttl,
                        )
                        _record_redis_cmd("EVAL", "cache_sync", is_lua=True)
                        if self._sync_client is None:
                            from core.resources.redis_manager import record_shared_sync_success
                            record_shared_sync_success(client)
                        written = True if committed else None
                    except Exception as exc:
                        _record_redis_cmd("EVAL", "cache_sync", failed=True, is_lua=True)
                        self._sync_failure(client, exc)
        if generation.shared_allowed and generation.epoch is not None and not written:
            written = None
        self._write_result(
            cache_key, version, written, value, effective_ttl, generation.clear_generation,
        )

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
                if self._backend_uses_epoch() and isinstance(value, str):
                    try:
                        value = json.loads(value)
                    except (TypeError, ValueError):
                        pass
                available = value is not None or getattr(self._redis, "_connected", False)
            return self._read_result(cache_key, version, available, value)
        return self._read_result(cache_key, version, False)

    async def aset(
        self, key: str, value: Any, ttl: Optional[int] = None, *,
        generation: Optional[_FillGeneration] = None,
    ):
        await self._aset(key, value, ttl, generation=generation)

    async def _aset(
        self, key: str, value: Any, ttl: Optional[int],
        version: Optional[_KeyVersion] = None,
        generation: Optional[_FillGeneration] = None,
    ):
        cache_key = self._key(key)
        if generation is None:
            generation = await self.capture_generation(key)
        if generation.cache_key != cache_key:
            return
        with self._state_lock:
            if not self._generation_is_current_locked(generation):
                return
            if version is not None and version is not generation.version:
                return
            blocked = self._block_shared
            pending = self._pending.get(cache_key)
        current = generation.version
        written = False
        effective_ttl = self._effective_ttl(ttl or self.ttl)
        if generation.shared_allowed and not blocked and pending is None:
            if isinstance(self._redis, RedisCache):
                written = await self._redis.set(
                    cache_key, value, effective_ttl, epoch_key=self._epoch_key,
                    epoch=generation.epoch,
                    is_current=lambda: self._can_write_shared(cache_key, current),
                    max_ttl=self.max_ttl_seconds,
                )
            elif self._backend_uses_epoch():
                try:
                    if not self._can_write_shared(cache_key, current):
                        return
                    committed = await self._redis.eval(
                        _FENCED_SET, 2, cache_key, self._epoch_key,
                        generation.epoch, json.dumps(value), effective_ttl,
                    )
                    written = True if committed else None
                except Exception:
                    _record_cache_metric("redis_errors")
                    logger.warning("Redis SET failed; using local fallback")
                    written = False
            else:
                written = await self._redis.set(cache_key, value, effective_ttl)
        if generation.shared_allowed and generation.epoch is not None and not written:
            written = None
        self._write_result(
            cache_key, current, written, value, effective_ttl, generation.clear_generation,
        )

    async def aget_or_set(self, key: str, fetch: Callable[[], Any], ttl: Optional[int] = None) -> Any:
        """Coalesce concurrent misses for one process; never cache failed fetches."""
        cache_key = self._key(key)
        optional_redis_allowed = _redis_optional_writes_allowed()
        if not optional_redis_allowed:
            # During Redis conservation, reuse bounded, version-fenced L1 cache
            # so repeated reads never hammer Neon or issue optional Redis commands.
            with self._state_lock:
                local_hit = self._memory.get(cache_key)
            if local_hit is not None:
                _record_cache_metric("hits")
                return local_hit
        else:
            value = await self.aget(key)
            if value is not None:
                return value
        flight = (asyncio.get_running_loop(), cache_key)

        async def fill():
            # Race-safe local memory recheck without issuing a second Redis GET.
            with self._state_lock:
                local_hit = self._memory.get(flight[1])
            if local_hit is not None:
                return local_hit
            if not _redis_optional_writes_allowed():
                with self._state_lock:
                    version = self._current_version(cache_key)
                    clear_generation = self._clear_generation
                result = await fetch()
                if result is not None:
                    effective_ttl = self._effective_ttl(ttl or self.ttl)
                    with self._state_lock:
                        if (
                            self._clear_generation == clear_generation
                            and self._versions.get(cache_key) is version
                        ):
                            self._memory.set(cache_key, result, effective_ttl)
                return result
            generation = await self.capture_generation(key)
            result = await fetch()
            if result is not None:
                await self._aset(key, result, ttl, generation=generation)
            return result

        def remove(done: asyncio.Task):
            with self._state_lock:
                if self._flights.get(flight) is done:
                    del self._flights[flight]

        with self._state_lock:
            task = self._flights.get(flight)
            if task is None:
                task = asyncio.create_task(fill())
                self._flights[flight] = task
                task.add_done_callback(remove)
        return await asyncio.shield(task)

    async def _invalidate_redis_async(self, cache_key: str, version: int) -> bool:
        if isinstance(self._redis, RedisCache):
            deleted = await self._redis.delete(cache_key, epoch_key=self._epoch_key)
        elif self._backend_uses_epoch():
            try:
                await self._redis.eval(_FENCED_DELETE, 2, cache_key, self._epoch_key)
                deleted = True
            except Exception:
                _record_cache_metric("redis_errors")
                logger.warning("Redis DELETE failed; local entries invalidated")
                deleted = False
        else:
            deleted = await self._redis.delete(cache_key)
        if not deleted and (self._backend_uses_epoch() or not getattr(self._redis, "_connected", False)):
            return False
        ready = self._finish_invalidation(cache_key, version)
        if self.namespace:
            publisher = getattr(self._redis, "publish_invalidation", None)
            if callable(publisher):
                await publisher(self.notification_channel("invalidate"), self._invalidation_message(cache_key))
            else:
                publish = getattr(self._redis, "publish", None)
                if callable(publish):
                    result = publish(self.notification_channel("invalidate"), self._invalidation_message(cache_key))
                    if asyncio.iscoroutine(result):
                        await result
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
                if self._backend_uses_epoch():
                    delete = getattr(self._redis, "delete", None)
                    if callable(delete):
                        try:
                            result = delete(self._epoch_key)
                            if asyncio.iscoroutine(result):
                                await result
                        except Exception:
                            _record_cache_metric("redis_errors")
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
            generation = cache_instance.capture_generation_sync(key)
            result = func(*args, **kwargs)
            if result is not None:
                cache_instance.set(key, result, generation=generation)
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
            generation = await cache_instance.capture_generation(key)
            result = await func(*args, **kwargs)
            if result is not None:
                await cache_instance.aset(key, result, generation=generation)
            return result
        return wrapper
    return decorator
