"""Lightweight runtime health and event-loop lag monitoring.

Collects process CPU/memory, startup duration, deployment version, and
asyncio event-loop lag without touching external dependencies.
"""

from __future__ import annotations

import asyncio
import os
import resource
import sys
import threading
import time
from typing import Any

_STARTUP_LOCK = threading.Lock()
_STARTUP_DURATION_MS: float | None = None


def record_startup_duration_ms(duration_ms: float) -> None:
    global _STARTUP_DURATION_MS
    with _STARTUP_LOCK:
        _STARTUP_DURATION_MS = max(0.0, float(duration_ms))


def get_startup_duration_ms() -> float | None:
    with _STARTUP_LOCK:
        return _STARTUP_DURATION_MS


class EventLoopLagMonitor:
    """Measures asyncio event-loop scheduling delay with bounded history."""

    def __init__(self, interval_seconds: float = 1.0) -> None:
        self.interval_seconds = max(0.1, float(interval_seconds))
        self._task: asyncio.Task | None = None
        self._lock = threading.Lock()
        self._last_lag_ms = 0.0
        self._max_lag_ms = 0.0
        self._samples = 0
        self._sum_lag_ms = 0.0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="event-loop-lag-monitor")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    def record_sample(self, lag_ms: float) -> None:
        lag = max(0.0, float(lag_ms))
        with self._lock:
            self._last_lag_ms = lag
            if lag > self._max_lag_ms:
                self._max_lag_ms = lag
            self._samples += 1
            self._sum_lag_ms += lag

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            expected = loop.time() + self.interval_seconds
            await asyncio.sleep(self.interval_seconds)
            lag_ms = max(0.0, (loop.time() - expected) * 1000.0)
            self.record_sample(lag_ms)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg = (self._sum_lag_ms / self._samples) if self._samples else 0.0
            return {
                "last_lag_ms": round(self._last_lag_ms, 2),
                "avg_lag_ms": round(avg, 2),
                "max_lag_ms": round(self._max_lag_ms, 2),
                "samples": self._samples,
            }


def _process_rss_bytes() -> int | None:
    try:
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS reports bytes; Linux reports KiB.
        return int(rss if sys.platform == "darwin" else rss * 1024)
    except Exception:
        return None


def runtime_health_snapshot(
    *,
    worker_runtime: Any = None,
    lag_monitor: EventLoopLagMonitor | None = None,
) -> dict[str, Any]:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return {
        "deployment_version": (
            os.getenv("RAILWAY_GIT_COMMIT_SHA")
            or os.getenv("GIT_COMMIT_SHA")
            or "dev"
        )[:12],
        "startup_duration_ms": get_startup_duration_ms(),
        "cpu_user_seconds": round(float(usage.ru_utime), 3),
        "cpu_system_seconds": round(float(usage.ru_stime), 3),
        "memory_rss_bytes": _process_rss_bytes(),
        "event_loop_lag": lag_monitor.snapshot() if lag_monitor is not None else None,
        "worker_status": getattr(worker_runtime, "status", "unknown") if worker_runtime else "unknown",
        "worker_is_owner": bool(getattr(worker_runtime, "is_owner", False)) if worker_runtime else False,
        "sampled_at": time.time(),
    }
