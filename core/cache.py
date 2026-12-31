"""Distributed cache layer with Redis backend and in-memory fallback."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import logging
import os
import threading
import time
from functools import wraps
from typing import Any, Callable, Optional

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
cache_metrics = {"hits": 0, "misses": 0, "fallbacks": 0, "redis_errors": 0}
_metrics_lock = threading.Lock()


def _record_cache_metric(name: str) -> None:
    with _metrics_lock:
        cache_metrics[name] += 1

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL") or os.getenv("CACHE_REDIS_URL")
DEFAULT_TTL = 300  # 5 minutes


def _positive_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        return value if 0 < value < 300 else default
    except ValueError:
        return default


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
        if not await self._ensure_connected():
            return None
        try:
            data = await self._client.get(key)
            if data:
                return json.loads(data)
        except Exception:
            await self._disconnect()
            logger.warning("Redis GET failed; using local fallback")
        return None

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            await self._client.set(key, json.dumps(value), ex=ttl or self.default_ttl)
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis SET failed; using local fallback")
            return False

    async def delete(self, key: str) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            await self._client.delete(key)
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis DELETE failed; local entries invalidated")
            return False

    async def clear_prefix(self, prefix: str) -> bool:
        """Delete only keys matching ``prefix*`` via SCAN (avoids global FLUSHDB)."""
        if not await self._ensure_connected():
            return False
        try:
            cursor = 0
            while True:
                cursor, keys = await self._client.scan(cursor=cursor, match=f"{prefix}*", count=200)
                if keys:
                    await self._client.delete(*keys)
                if cursor == 0:
                    break
            return True
        except Exception:
            await self._disconnect()
            logger.warning("Redis namespace invalidation failed")
            return False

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
# In-Memory Fallback Cache (bounded LRU + TTL)
# ---------------------------------------------------------------------------
class MemoryCache:
    """Bounded in-memory LRU cache with TTL - used when Redis is unavailable."""

    def __init__(self, ttl_seconds: int = DEFAULT_TTL, max_size: int = 10_000):
        self.cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self.ttl = ttl_seconds
        self.max_size = max(1, int(max_size))

    def get(self, key: str) -> Optional[Any]:
        if key in self.cache:
            value, expires_at = self.cache[key]
            if time.monotonic() < expires_at:
                self.cache.move_to_end(key)
                return value
            del self.cache[key]
        return None

    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = (value, time.monotonic() + (self.ttl if ttl is None else ttl))
        while len(self.cache) > self.max_size:
            self.cache.popitem(last=False)

    def delete(self, key: str) -> bool:
        if key in self.cache:
            del self.cache[key]
            return True
        return False

    def clear_prefix(self, prefix: str) -> int:
        keys = [k for k in self.cache if k.startswith(prefix)]
        for k in keys:
            del self.cache[k]
        return len(keys)

    def clear(self):
        self.cache.clear()

    def cleanup(self):
        current_time = time.monotonic()
        expired = [k for k, (_, expires_at) in self.cache.items() if current_time >= expires_at]
        for k in expired:
            del self.cache[k]


def _run_sync_if_no_loop(coro):
    """Run coroutine synchronously only when no asyncio event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Close unawaited coroutine cleanly to avoid RuntimeWarning inside an active loop.
    coro.close()
    return None


# ---------------------------------------------------------------------------
# Unified Cache Interface (sync + async)
# ---------------------------------------------------------------------------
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
        self._use_redis = False
        self._flights: dict[str, asyncio.Task] = {}
        self._sync_client = None
        self._sync_next_connect_at = 0.0

    def _key(self, key: str) -> str:
        return ":".join(part for part in (self.key_prefix, self.namespace, key) if part)

    def _sync_redis(self):
        try:
            asyncio.get_running_loop()
            return None  # Legacy synchronous callers must not block an ASGI loop.
        except RuntimeError:
            pass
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

    def _sync_failure(self):
        client, self._sync_client = self._sync_client, None
        self._sync_next_connect_at = time.monotonic() + 5
        _record_cache_metric("redis_errors")
        logger.warning("Redis sync cache unavailable; using local fallback")
        if client is not None:
            try:
                client.close()
            except Exception:
                logger.warning("Redis sync cache connection cleanup failed")

    # ---- Sync interface (for backward compatibility) ----
    def get(self, key: str) -> Optional[Any]:
        client = self._sync_redis()
        if client is not None:
            try:
                data = client.get(self._key(key))
                value = json.loads(data) if data is not None else None
                _record_cache_metric("hits" if value is not None else "misses")
                return value
            except Exception:
                self._sync_failure()
        _record_cache_metric("fallbacks")
        value = self._memory.get(self._key(key)) if os.getenv("CACHE_FALLBACK_ENABLED", "true").lower() == "true" else None
        _record_cache_metric("hits" if value is not None else "misses")
        return value

    def set(self, key: str, value: Any):
        client = self._sync_redis()
        if client is not None:
            try:
                client.set(self._key(key), json.dumps(value), ex=self.ttl)
            except Exception:
                self._sync_failure()
        if os.getenv("CACHE_FALLBACK_ENABLED", "true").lower() == "true":
            self._memory.set(self._key(key), value)

    def delete(self, key: str) -> bool:
        deleted_redis = False
        client = self._sync_redis()
        if client is not None:
            try:
                deleted_redis = bool(client.delete(self._key(key)))
            except Exception:
                self._sync_failure()
        return bool(self._memory.delete(self._key(key)) or deleted_redis)

    def clear(self):
        client = self._sync_redis() if self.namespace else None
        if client is not None:
            try:
                for key in client.scan_iter(match=f"{self._key('')}:*", count=200):
                    client.delete(key)
            except Exception:
                self._sync_failure()
        if self.namespace:
            self._memory.clear_prefix(f"{self._key('')}:")
        else:
            self._memory.clear()

    def cleanup(self):
        self._memory.cleanup()

    async def aget(self, key: str) -> Optional[Any]:
        val = await self._redis.get(self._key(key))
        if val is not None:
            self._use_redis = True
            _record_cache_metric("hits")
            return val
        # A distributed miss must not resurrect a locally cached value that
        # another process has invalidated.
        if getattr(self._redis, "_connected", False):
            _record_cache_metric("misses")
            return None
        _record_cache_metric("fallbacks")
        if os.getenv("CACHE_FALLBACK_ENABLED", "true").lower() != "true":
            _record_cache_metric("misses")
            return None
        val = self._memory.get(self._key(key))
        _record_cache_metric("hits" if val is not None else "misses")
        return val

    async def aset(self, key: str, value: Any, ttl: Optional[int] = None):
        if await self._redis.set(self._key(key), value, ttl or self.ttl):
            self._use_redis = True
        if os.getenv("CACHE_FALLBACK_ENABLED", "true").lower() == "true":
            self._memory.set(self._key(key), value, ttl)

    async def aget_or_set(self, key: str, fetch: Callable[[], Any], ttl: Optional[int] = None) -> Any:
        """Coalesce concurrent misses for one process; never cache failed fetches."""
        value = await self.aget(key)
        if value is not None:
            return value
        cache_key = self._key(key)
        task = self._flights.get(cache_key)
        if task is None:
            async def fill():
                cached_value = await self.aget(key)
                if cached_value is not None:
                    return cached_value
                result = await fetch()
                if result is not None:
                    await self.aset(key, result, ttl)
                return result

            task = asyncio.create_task(fill())
            self._flights[cache_key] = task
            task.add_done_callback(
                lambda done: self._flights.pop(cache_key, None)
                if self._flights.get(cache_key) is done else None
            )
        return await asyncio.shield(task)

    async def adelete(self, key: str) -> bool:
        deleted_redis = await self._redis.delete(self._key(key))
        deleted_mem = self._memory.delete(self._key(key))
        return bool(deleted_redis or deleted_mem)

    async def aclear(self):
        if self.namespace and hasattr(self._redis, "clear_prefix"):
            await self._redis.clear_prefix(f"{self._key('')}:")
            self._memory.clear_prefix(f"{self._key('')}:")
        else:
            logger.warning("Cache.aclear() without namespace clears local memory only; refusing global Redis flush.")
            self._memory.clear()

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
