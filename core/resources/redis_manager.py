"""Shared Redis reliability primitives: TLS validation, error classification,
circuit breaker with exponential backoff + jitter, and shared connection pools.

Never logs credentials, access tokens, or raw connection URLs.
"""

from __future__ import annotations

import logging
import os
import random
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RedisUrlValidation:
    valid: bool
    scheme: str
    is_tls: bool
    is_upstash: bool
    reason: str


def validate_redis_url(url: str | None) -> RedisUrlValidation:
    """Validate Redis URL scheme and TLS policy without exposing credentials."""
    if not url or not str(url).strip():
        return RedisUrlValidation(False, "", False, False, "missing_url")
    try:
        parsed = urlparse(str(url).strip())
    except Exception:
        return RedisUrlValidation(False, "", False, False, "malformed_url")

    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    is_tls = scheme == "rediss"
    is_upstash = host.endswith(".upstash.io")

    if scheme not in {"redis", "rediss"}:
        return RedisUrlValidation(False, scheme, is_tls, is_upstash, "unsupported_scheme")
    if is_upstash and not is_tls:
        return RedisUrlValidation(False, scheme, is_tls, is_upstash, "upstash_requires_tls")
    return RedisUrlValidation(True, scheme, is_tls, is_upstash, "ok")


def classify_redis_error(exc: BaseException) -> str:
    """Classify Redis exceptions into bounded diagnostic categories without leaking URLs."""
    name = type(exc).__name__.lower()
    msg = str(exc).lower()

    if isinstance(exc, (TypeError, ValueError)) or "jsondecodeerror" in name or "serializ" in msg:
        return "serialization"
    if "authentication" in name or "wrongpass" in msg or "noauth" in msg or "noperm" in msg or "auth" in msg:
        return "auth"
    if "ssl" in name or "tls" in name or "certificate" in msg or "ssl" in msg:
        return "tls"
    if "gaierror" in name or "name or service not known" in msg or "nodename" in msg or "dns" in msg:
        return "dns"
    if "timeout" in name or "timed out" in msg:
        return "timeout"
    if "max request" in msg or "rate limit" in msg or "too many requests" in msg or "quota" in msg:
        return "rate_limit"
    if "noscript" in msg or "lua" in msg or "err running script" in msg:
        return "lua"
    if "busyloading" in name or "loading the dataset" in msg:
        return "busy_loading"
    if "readonly" in name or "read only" in msg:
        return "readonly"
    if "too many connections" in msg or ("pool" in msg and "exhaust" in msg):
        return "pool_exhausted"
    if "connection" in name or "connection" in msg or "broken pipe" in msg or "reset by peer" in msg:
        return "connection"
    if "responseerror" in name:
        return "response_error"
    return "unknown"


class CircuitBreaker:
    """Exponential backoff + jitter circuit breaker with single-flight half-open recovery."""

    def __init__(
        self,
        name: str,
        *,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        log_interval_seconds: float = 60.0,
        half_open_timeout_seconds: float = 10.0,
    ) -> None:
        self.name = name
        self.base_delay = max(0.1, float(base_delay))
        self.max_delay = max(self.base_delay, float(max_delay))
        self.log_interval_seconds = max(1.0, float(log_interval_seconds))
        self.half_open_timeout_seconds = max(1.0, float(half_open_timeout_seconds))
        self._lock = threading.Lock()
        self._failures = 0
        self._open_until = 0.0
        self._half_open_probe_started_at: float | None = None
        self._last_log_at = 0.0
        self._last_error_class: str | None = None

    def is_open(self) -> bool:
        with self._lock:
            return time.monotonic() < self._open_until

    def allow_request(self) -> bool:
        """Allow normal requests when closed, or exactly ONE probe when half-open.

        If a previous probe was abandoned/cancelled without reporting success or
        failure, automatically release it after `half_open_timeout_seconds` so
        the breaker can never become permanently stuck.
        """
        with self._lock:
            now = time.monotonic()
            if self._failures == 0:
                return True
            if now < self._open_until:
                return False
            if self._half_open_probe_started_at is not None:
                if (now - self._half_open_probe_started_at) < self.half_open_timeout_seconds:
                    return False
            self._half_open_probe_started_at = now
            return True

    def release_probe(self) -> None:
        """Clear an in-flight half-open probe on cancellation without counting failure."""
        with self._lock:
            self._half_open_probe_started_at = None

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0
            self._half_open_probe_started_at = None
            self._last_error_class = None

    def record_failure(self, exc: BaseException | str) -> str:
        error_class = exc if isinstance(exc, str) else classify_redis_error(exc)
        now = time.monotonic()
        should_log = False
        delay = self.base_delay
        with self._lock:
            self._failures += 1
            self._half_open_probe_started_at = None
            self._last_error_class = error_class
            exp_delay = min(self.max_delay, self.base_delay * (2 ** min(self._failures - 1, 6)))
            jitter = random.uniform(0.0, exp_delay * 0.25)
            delay = min(self.max_delay, exp_delay + jitter)
            self._open_until = now + delay
            if now - self._last_log_at >= self.log_interval_seconds:
                self._last_log_at = now
                should_log = True
            failures = self._failures
        if should_log:
            logger.warning(
                "Redis circuit breaker '%s' open (error_class=%s failures=%d retry_in=%.1fs)",
                self.name, error_class, failures, delay,
            )
        return error_class

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            remaining = max(0.0, self._open_until - time.monotonic())
            state = "closed"
            if self._half_open_probe_started_at is not None:
                state = "half_open"
            elif remaining > 0:
                state = "open"
            return {
                "name": self.name,
                "state": state,
                "open": remaining > 0,
                "failures": self._failures,
                "retry_in_seconds": round(remaining, 2),
                "last_error_class": self._last_error_class,
            }


_SHARED_SYNC_LOCK = threading.Lock()
_SHARED_SYNC_CLIENT: Any = None
_SHARED_SYNC_URL: str | None = None
_SHARED_SYNC_BREAKER = CircuitBreaker("shared_sync")


def _positive_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        return value if 0 < value < 300 else default
    except (TypeError, ValueError):
        return default


def get_shared_sync_redis_client(url: str | None = None) -> Any:
    """Return a shared, TLS-validated, bounded sync Redis client or None."""
    global _SHARED_SYNC_CLIENT, _SHARED_SYNC_URL
    if os.getenv("REDIS_ENABLED", "true").lower() != "true":
        return None
    target_url = url if url is not None else (os.getenv("REDIS_URL") or os.getenv("CACHE_REDIS_URL"))
    if not target_url:
        return None
    if not _SHARED_SYNC_BREAKER.allow_request():
        return None

    validation = validate_redis_url(target_url)
    if not validation.valid:
        _SHARED_SYNC_BREAKER.record_failure(validation.reason)
        return None

    with _SHARED_SYNC_LOCK:
        if _SHARED_SYNC_CLIENT is not None and _SHARED_SYNC_URL == target_url:
            return _SHARED_SYNC_CLIENT
        try:
            import redis as redis_sync
            from redis.backoff import ExponentialBackoff
            from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
            from redis.retry import Retry as SyncRetry

            client = redis_sync.Redis.from_url(
                target_url,
                decode_responses=True,
                socket_connect_timeout=_positive_env("REDIS_CONNECT_TIMEOUT", 3),
                socket_timeout=_positive_env("REDIS_SOCKET_TIMEOUT", 3),
                max_connections=int(_positive_env("REDIS_MAX_CONNECTIONS", 10)),
                retry=SyncRetry(ExponentialBackoff(cap=0.25), 1),
                retry_on_error=[RedisConnectionError, RedisTimeoutError],
            )
            _SHARED_SYNC_CLIENT = client
            _SHARED_SYNC_URL = target_url
            return client
        except Exception as exc:
            _SHARED_SYNC_BREAKER.record_failure(exc)
            return None


def record_shared_sync_success(client: Any = None) -> None:
    """Confirm a live sync Redis operation succeeded and close any half-open probe.

    Ignores successes reported by obsolete clients so a stale request cannot reset
    a newer client's failure state.
    """
    if client is not None:
        with _SHARED_SYNC_LOCK:
            if _SHARED_SYNC_CLIENT is not None and _SHARED_SYNC_CLIENT is not client:
                return
    _SHARED_SYNC_BREAKER.record_success()


def release_shared_sync_probe() -> None:
    """Release an abandoned half-open probe without marking failure."""
    _SHARED_SYNC_BREAKER.release_probe()


def record_shared_sync_failure(exc: BaseException, failed_client: Any = None) -> str:
    """Record a failure on the shared sync client and close it cleanly.

    Never trips the global connection circuit breaker for payload serialization
    errors or for obsolete clients replaced by a newer healthy connection.
    """
    global _SHARED_SYNC_CLIENT, _SHARED_SYNC_URL
    error_class = classify_redis_error(exc)
    if error_class == "serialization":
        return error_class
    to_close = None
    with _SHARED_SYNC_LOCK:
        if failed_client is not None and _SHARED_SYNC_CLIENT is not None and _SHARED_SYNC_CLIENT is not failed_client:
            # Ignore failures from obsolete clients before modifying breaker state.
            return error_class
        if failed_client is None or _SHARED_SYNC_CLIENT is failed_client:
            to_close = _SHARED_SYNC_CLIENT
            _SHARED_SYNC_CLIENT = None
            _SHARED_SYNC_URL = None
    _SHARED_SYNC_BREAKER.record_failure(error_class)
    if to_close is not None:
        try:
            to_close.close()
        except Exception:
            pass
    return error_class


def close_shared_sync_redis_client() -> None:
    """Dispose the shared sync Redis pool on shutdown."""
    global _SHARED_SYNC_CLIENT, _SHARED_SYNC_URL
    with _SHARED_SYNC_LOCK:
        client, _SHARED_SYNC_CLIENT, _SHARED_SYNC_URL = _SHARED_SYNC_CLIENT, None, None
    if client is not None:
        try:
            client.close()
        except Exception:
            logger.warning("Shared sync Redis client cleanup failed")
