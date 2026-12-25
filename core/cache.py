"""Distributed cache layer with Redis backend and in-memory fallback."""
from __future__ import annotations

import json
import logging
import os
import time
from functools import wraps
from typing import Any, Callable, Optional

from core.auth import redact_secret_url

try:
    import redis.asyncio as redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    redis = None

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
REDIS_URL = os.getenv("REDIS_URL") or os.getenv("CACHE_REDIS_URL")
DEFAULT_TTL = 300  # 5 minutes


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

    async def _ensure_connected(self) -> bool:
        """Lazy connection to Redis with bounded periodic health pings."""
        now = time.monotonic()
        if self._connected and self._client:
            if now - self._last_ping_at < self.ping_interval_seconds:
                return True
            try:
                await self._client.ping()
                self._last_ping_at = now
                return True
            except Exception:
                self._connected = False

        if not REDIS_AVAILABLE or not self.url:
            return False

        try:
            self._client = redis.from_url(self.url, decode_responses=True)
            await self._client.ping()
            self._connected = True
            self._last_ping_at = time.monotonic()
            logger.info("Redis cache connected: %s", redact_secret_url(self.url))
            return True
        except Exception as e:
            logger.warning("Redis cache unavailable, falling back to memory: %s", redact_secret_url(str(e)))
            self._connected = False
            self._client = None
            return False

    async def get(self, key: str) -> Optional[Any]:
        if not await self._ensure_connected():
            return None
        try:
            data = await self._client.get(key)
            if data:
                return json.loads(data)
        except Exception as e:
            logger.warning("Redis GET failed for %s: %s", key, e)
        return None

    async def set(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            await self._client.set(key, json.dumps(value), ex=ttl or self.default_ttl)
            return True
        except Exception as e:
            logger.warning("Redis SET failed for %s: %s", key, e)
            return False

    async def delete(self, key: str) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            await self._client.delete(key)
            return True
        except Exception as e:
            logger.warning("Redis DELETE failed for %s: %s", key, e)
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
        except Exception as e:
            logger.warning("Redis SCAN/DELETE failed for prefix %s: %s", prefix, e)
            return False

    async def clear(self) -> bool:
        if not await self._ensure_connected():
            return False
        try:
            await self._client.flushdb()
            return True
        except Exception as e:
            logger.warning("Redis FLUSHDB failed: %s", e)
            return False

    async def close(self):
        if self._client:
            await self._client.close()
            self._connected = False


# ---------------------------------------------------------------------------
# In-Memory Fallback Cache (original implementation)
# ---------------------------------------------------------------------------
class MemoryCache:
    """In-memory LRU cache with TTL - used when Redis is unavailable."""

    def __init__(self, ttl_seconds: int = DEFAULT_TTL):
        self.cache: dict[str, tuple[Any, float]] = {}
        self.ttl = ttl_seconds

    def get(self, key: str) -> Optional[Any]:
        if key in self.cache:
            value, timestamp = self.cache[key]
            if time.time() - timestamp < self.ttl:
                return value
            else:
                del self.cache[key]
        return None

    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        self.cache[key] = (value, time.time())

    def delete(self, key: str) -> bool:
        if key in self.cache:
            del self.cache[key]
            return True
        return False

    def clear(self):
        self.cache.clear()

    def cleanup(self):
        current_time = time.time()
        expired = [k for k, (_, t) in self.cache.items() if current_time - t >= self.ttl]
        for k in expired:
            del self.cache[k]


# ---------------------------------------------------------------------------
# Unified Cache Interface (sync + async)
# ---------------------------------------------------------------------------
class Cache:
    """
    Unified cache that uses Redis when available, otherwise falls back to memory.
    Provides both sync (for legacy) and async (for FastAPI) interfaces.
    """

    def __init__(self, ttl_seconds: int = DEFAULT_TTL, namespace: str = ""):
        self.ttl = ttl_seconds
        self.namespace = namespace
        self._redis = RedisCache(default_ttl=ttl_seconds)
        self._memory = MemoryCache(ttl_seconds=ttl_seconds)
        self._use_redis = False

    def _key(self, key: str) -> str:
        return f"{self.namespace}:{key}" if self.namespace else key

    # ---- Sync interface (for backward compatibility) ----
    def get(self, key: str) -> Optional[Any]:
        if self._use_redis:
            try:
                import asyncio
                return asyncio.run(self._redis.get(self._key(key)))
            except Exception:
                pass
        return self._memory.get(self._key(key))

    def set(self, key: str, value: Any):
        if self._use_redis:
            try:
                import asyncio
                asyncio.run(self._redis.set(self._key(key), value, self.ttl))
            except Exception:
                pass
        self._memory.set(self._key(key), value)

    def delete(self, key: str) -> bool:
        if self._use_redis:
            try:
                import asyncio
                return asyncio.run(self._redis.delete(self._key(key)))
            except Exception:
                pass
        return self._memory.delete(self._key(key))

    def clear(self):
        if self._use_redis:
            try:
                import asyncio
                asyncio.run(self._redis.clear())
            except Exception:
                pass
        self._memory.clear()

    def cleanup(self):
        self._memory.cleanup()

    async def aget(self, key: str) -> Optional[Any]:
        val = await self._redis.get(self._key(key))
        if val is not None:
            self._use_redis = True
            return val
        return self._memory.get(self._key(key))

    async def aset(self, key: str, value: Any, ttl: Optional[int] = None):
        if await self._redis.set(self._key(key), value, ttl or self.ttl):
            self._use_redis = True
        self._memory.set(self._key(key), value)

    async def adelete(self, key: str) -> bool:
        deleted_redis = await self._redis.delete(self._key(key))
        deleted_mem = self._memory.delete(self._key(key))
        return bool(deleted_redis or deleted_mem)

    async def aclear(self):
        if self.namespace and hasattr(self._redis, "clear_prefix"):
            await self._redis.clear_prefix(f"{self.namespace}:")
        else:
            await self._redis.clear()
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