"""Lightweight, unprivileged, cached monitoring for self-hosted infrastructure.

Design constraints:
- Respects Docker cgroup v1/v2 limits without requiring privileged mode or Docker socket.
- Distinguishes container memory from host memory.
- Reports unavailable hardware measurements accurately (``None``, never fabricated zeros).
- Applies configurable warning/critical thresholds with hysteresis to prevent flapping.
- API request paths read cached snapshots only (``snapshot()``); expensive probes run in
  ``refresh()`` inside a bounded background loop.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

_UNLIMITED_BYTES = 1 << 50  # > 1 PiB sentinel used by cgroup v1/v2 for "max"/unlimited


def _float_env(name: str, default: float, *, min_val: float = 0.0, max_val: float = 1000.0) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        val = float(raw)
        return max(min_val, min(max_val, val))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class LocalThresholds:
    ram_warning_pct: float = 75.0
    ram_critical_pct: float = 90.0
    cpu_warning_pct: float = 70.0
    cpu_critical_pct: float = 90.0
    temp_warning_c: float = 75.0
    temp_critical_c: float = 85.0
    disk_warning_pct: float = 75.0
    disk_critical_pct: float = 90.0
    redis_mem_warning_pct: float = 70.0
    redis_mem_critical_pct: float = 90.0
    pg_conn_warning_pct: float = 70.0
    pg_conn_critical_pct: float = 90.0
    hysteresis_pct: float = 5.0
    hysteresis_temp_c: float = 3.0


def load_local_thresholds() -> LocalThresholds:
    return LocalThresholds(
        ram_warning_pct=_float_env("LOCAL_RAM_WARNING_PCT", 75.0, max_val=100.0),
        ram_critical_pct=_float_env("LOCAL_RAM_CRITICAL_PCT", 90.0, max_val=100.0),
        cpu_warning_pct=_float_env("LOCAL_CPU_WARNING_PCT", 70.0, max_val=100.0),
        cpu_critical_pct=_float_env("LOCAL_CPU_CRITICAL_PCT", 90.0, max_val=100.0),
        temp_warning_c=_float_env("LOCAL_TEMP_WARNING_C", 75.0, max_val=120.0),
        temp_critical_c=_float_env("LOCAL_TEMP_CRITICAL_C", 85.0, max_val=120.0),
        disk_warning_pct=_float_env("LOCAL_DISK_WARNING_PCT", 75.0, max_val=100.0),
        disk_critical_pct=_float_env("LOCAL_DISK_CRITICAL_PCT", 90.0, max_val=100.0),
        redis_mem_warning_pct=_float_env("LOCAL_REDIS_MEM_WARNING_PCT", 70.0, max_val=100.0),
        redis_mem_critical_pct=_float_env("LOCAL_REDIS_MEM_CRITICAL_PCT", 90.0, max_val=100.0),
        pg_conn_warning_pct=_float_env("LOCAL_PG_CONN_WARNING_PCT", 70.0, max_val=100.0),
        pg_conn_critical_pct=_float_env("LOCAL_PG_CONN_CRITICAL_PCT", 90.0, max_val=100.0),
        hysteresis_pct=_float_env("LOCAL_HYSTERESIS_PCT", 5.0, max_val=25.0),
        hysteresis_temp_c=_float_env("LOCAL_HYSTERESIS_TEMP_C", 3.0, max_val=15.0),
    )


def _read_int_file(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw or raw == "max":
            return None
        val = int(raw)
        return val if val >= 0 else None
    except (OSError, ValueError):
        return None


def _read_cgroup_memory() -> dict[str, Any]:
    """Read container memory usage & limit from cgroup v2 or v1 without Docker socket."""
    # cgroup v2
    cur_v2 = _read_int_file(Path("/sys/fs/cgroup/memory.current"))
    max_v2 = _read_int_file(Path("/sys/fs/cgroup/memory.max"))
    if cur_v2 is not None:
        limit = max_v2 if (max_v2 is not None and 0 < max_v2 < _UNLIMITED_BYTES) else None
        pct = round((cur_v2 / limit) * 100.0, 2) if limit else None
        return {
            "source": "cgroup_v2",
            "used_bytes": cur_v2,
            "limit_bytes": limit,
            "utilization_pct": pct,
        }
    # cgroup v1
    cur_v1 = _read_int_file(Path("/sys/fs/cgroup/memory/memory.usage_in_bytes"))
    max_v1 = _read_int_file(Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"))
    if cur_v1 is not None:
        limit = max_v1 if (max_v1 is not None and 0 < max_v1 < _UNLIMITED_BYTES) else None
        pct = round((cur_v1 / limit) * 100.0, 2) if limit else None
        return {
            "source": "cgroup_v1",
            "used_bytes": cur_v1,
            "limit_bytes": limit,
            "utilization_pct": pct,
        }
    return {"source": "unavailable", "used_bytes": None, "limit_bytes": None, "utilization_pct": None}


def _read_host_memory() -> dict[str, Any]:
    """Read host memory from ``/proc/meminfo`` on Linux."""
    meminfo = Path("/proc/meminfo")
    if not meminfo.exists():
        return {"source": "unavailable", "total_bytes": None, "available_bytes": None, "used_bytes": None, "utilization_pct": None}
    try:
        values: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                key = parts[0][:-1]
                if key in {"MemTotal", "MemAvailable", "MemFree"}:
                    values[key] = int(parts[1]) * 1024
        total = values.get("MemTotal")
        avail = values.get("MemAvailable", values.get("MemFree"))
        if not total or avail is None:
            return {"source": "unavailable", "total_bytes": None, "available_bytes": None, "used_bytes": None, "utilization_pct": None}
        used = max(0, total - avail)
        pct = round((used / total) * 100.0, 2)
        return {
            "source": "proc_meminfo",
            "total_bytes": total,
            "available_bytes": avail,
            "used_bytes": used,
            "utilization_pct": pct,
        }
    except (OSError, ValueError):
        return {"source": "unavailable", "total_bytes": None, "available_bytes": None, "used_bytes": None, "utilization_pct": None}


def _read_proc_stat_totals() -> tuple[int, int] | None:
    stat_path = Path("/proc/stat")
    if not stat_path.exists():
        return None
    try:
        first = stat_path.read_text(encoding="utf-8").splitlines()[0]
        parts = first.split()
        if parts[0] != "cpu" or len(parts) < 5:
            return None
        nums = [int(p) for p in parts[1:]]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        return sum(nums), idle
    except (OSError, ValueError, IndexError):
        return None


def _read_cpu_temperature_c() -> float | None:
    """Safely read the highest CPU thermal zone temperature in Celsius (Linux only)."""
    thermal_root = Path("/sys/class/thermal")
    if not thermal_root.exists():
        return None
    temps: list[float] = []
    try:
        for zone in thermal_root.glob("thermal_zone*/temp"):
            raw = _read_int_file(zone)
            if raw is None or raw <= 0:
                continue
            temp_c = raw / 1000.0 if raw > 200 else float(raw)
            if 0.0 < temp_c < 130.0:
                temps.append(round(temp_c, 1))
    except OSError:
        return None
    return max(temps) if temps else None


def _read_disk_usage() -> dict[str, Any]:
    configured = os.getenv("LOCAL_DISK_PATH", "").strip()
    if configured:
        target = Path(configured)
    elif Path("/app/data").exists():
        target = Path("/app/data")
    else:
        target = Path(".")
    try:
        usage = shutil.disk_usage(str(target))
        pct = round((usage.used / usage.total) * 100.0, 2) if usage.total > 0 else None
        return {
            "path": str(target),
            "source": "disk_usage",
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
            "utilization_pct": pct,
        }
    except OSError:
        return {"path": str(target), "source": "unavailable", "total_bytes": None, "used_bytes": None, "free_bytes": None, "utilization_pct": None}


def _collect_local_postgres_metrics() -> dict[str, Any]:
    """Read local PostgreSQL size & connection utilization (runs only in background refresh)."""
    try:
        from sqlalchemy import text
        from db.database import sync_engine

        if sync_engine.dialect.name != "postgresql":
            return {"source": "non_postgresql", "database_size_bytes": None, "active_connections": None, "max_connections": None, "utilization_pct": None}
        with sync_engine.connect() as conn:
            row = conn.execute(text(
                "SELECT pg_database_size(current_database()), "
                "(SELECT count(*) FROM pg_stat_activity), "
                "current_setting('max_connections')::int"
            )).first()
        if not row:
            return {"source": "unavailable", "database_size_bytes": None, "active_connections": None, "max_connections": None, "utilization_pct": None}
        db_size = int(row[0] or 0)
        active = int(row[1] or 0)
        max_conn = int(row[2] or 0)
        pct = round((active / max_conn) * 100.0, 2) if max_conn > 0 else None
        return {
            "source": "postgresql",
            "database_size_bytes": db_size,
            "active_connections": active,
            "max_connections": max_conn,
            "utilization_pct": pct,
        }
    except Exception:
        return {"source": "unavailable", "database_size_bytes": None, "active_connections": None, "max_connections": None, "utilization_pct": None}


def _collect_local_redis_metrics() -> dict[str, Any]:
    """Read local Redis memory, maxmemory, evictions, and rejected connections (background only)."""
    try:
        from core.resources.redis_manager import get_shared_sync_redis_client, record_shared_sync_success
        client = get_shared_sync_redis_client()
        if client is None:
            return {"source": "unavailable", "connected": False, "used_memory_bytes": None, "maxmemory_bytes": None, "utilization_pct": None, "evicted_keys": None, "rejected_connections": None}
        mem = client.info("memory") or {}
        stats = client.info("stats") or {}
        record_shared_sync_success(client)
        used = int(mem.get("used_memory", 0) or 0)
        maxmem = int(mem.get("maxmemory", 0) or 0)
        pct = round((used / maxmem) * 100.0, 2) if maxmem > 0 else None
        return {
            "source": "redis_info",
            "connected": True,
            "used_memory_bytes": used,
            "maxmemory_bytes": maxmem if maxmem > 0 else None,
            "utilization_pct": pct,
            "evicted_keys": int(stats.get("evicted_keys", 0) or 0),
            "rejected_connections": int(stats.get("rejected_connections", 0) or 0),
        }
    except Exception:
        return {"source": "unavailable", "connected": False, "used_memory_bytes": None, "maxmemory_bytes": None, "utilization_pct": None, "evicted_keys": None, "rejected_connections": None}


_LEVEL_ORDER = {"healthy": 0, "unavailable": 0, "warning": 1, "critical": 2}


def _eval_threshold(
    value: float | None,
    warn: float,
    crit: float,
    prev: str,
    hysteresis: float,
) -> str:
    if value is None:
        return "unavailable"
    if value >= crit:
        raw = "critical"
    elif value >= warn:
        raw = "warning"
    else:
        raw = "healthy"
    # Apply hysteresis only when stepping DOWN.
    if _LEVEL_ORDER[raw] < _LEVEL_ORDER.get(prev, 0):
        if prev == "critical" and value > (crit - hysteresis):
            return "critical"
        if prev == "warning" and value > (warn - hysteresis):
            return "warning"
    return raw


class LocalResourceMonitor:
    """Thread-safe, hysteresis-backed local resource monitor with cached snapshots."""

    def __init__(self, thresholds: LocalThresholds | None = None) -> None:
        self.thresholds = thresholds or load_local_thresholds()
        self._lock = threading.Lock()
        self._prev_cpu_totals: tuple[int, int] | None = None
        self._states: dict[str, str] = {}
        self._cached: dict[str, Any] = {
            "overall_status": "unavailable",
            "observed_at": None,
            "stale": True,
            "cpu": {"source": "unavailable", "utilization_pct": None, "cores": os.cpu_count()},
            "memory": {"container": None, "host": None, "utilization_pct": None},
            "disk": {"source": "unavailable", "utilization_pct": None},
            "temperature_c": None,
            "postgres": {"source": "unavailable", "utilization_pct": None},
            "redis": {"source": "unavailable", "connected": None, "utilization_pct": None},
            "component_states": {},
            "thresholds": asdict(self.thresholds),
        }
        self._cached_monotonic = 0.0

    def _compute_cpu_pct(self) -> dict[str, Any]:
        cores = os.cpu_count() or 1
        totals = _read_proc_stat_totals()
        if totals is not None:
            prev = self._prev_cpu_totals
            self._prev_cpu_totals = totals
            if prev is not None:
                dt_total = totals[0] - prev[0]
                dt_idle = totals[1] - prev[1]
                if dt_total > 0:
                    pct = round(max(0.0, min(100.0, (1.0 - (dt_idle / dt_total)) * 100.0)), 2)
                    return {"source": "proc_stat", "utilization_pct": pct, "cores": cores}
            return {"source": "proc_stat_warming", "utilization_pct": None, "cores": cores}
        try:
            load1, _, _ = os.getloadavg()
            pct = round(min(100.0, (load1 / cores) * 100.0), 2)
            return {"source": "loadavg", "utilization_pct": pct, "cores": cores, "load_1m": round(load1, 2)}
        except (OSError, AttributeError):
            return {"source": "unavailable", "utilization_pct": None, "cores": cores}

    def evaluate_metrics(
        self,
        *,
        cpu_pct: float | None,
        ram_pct: float | None,
        disk_pct: float | None,
        temp_c: float | None,
        redis_mem_pct: float | None,
        pg_conn_pct: float | None,
    ) -> tuple[str, dict[str, str]]:
        """Evaluate component thresholds with hysteresis and return ``(overall, components)``."""
        t = self.thresholds
        with self._lock:
            comps = {
                "cpu": _eval_threshold(cpu_pct, t.cpu_warning_pct, t.cpu_critical_pct, self._states.get("cpu", "healthy"), t.hysteresis_pct),
                "ram": _eval_threshold(ram_pct, t.ram_warning_pct, t.ram_critical_pct, self._states.get("ram", "healthy"), t.hysteresis_pct),
                "disk": _eval_threshold(disk_pct, t.disk_warning_pct, t.disk_critical_pct, self._states.get("disk", "healthy"), t.hysteresis_pct),
                "temperature": _eval_threshold(temp_c, t.temp_warning_c, t.temp_critical_c, self._states.get("temperature", "healthy"), t.hysteresis_temp_c),
                "redis_memory": _eval_threshold(redis_mem_pct, t.redis_mem_warning_pct, t.redis_mem_critical_pct, self._states.get("redis_memory", "healthy"), t.hysteresis_pct),
                "pg_connections": _eval_threshold(pg_conn_pct, t.pg_conn_warning_pct, t.pg_conn_critical_pct, self._states.get("pg_connections", "healthy"), t.hysteresis_pct),
            }
            self._states.update(comps)
        measured = [v for v in comps.values() if v != "unavailable"]
        if not measured:
            overall = "unavailable"
        elif "critical" in measured:
            overall = "critical"
        elif "warning" in measured:
            overall = "warning"
        else:
            overall = "healthy"
        return overall, comps

    def refresh(self, *, include_db: bool = True, include_redis: bool = True) -> dict[str, Any]:
        """Collect fresh local infrastructure metrics (safe for background threads)."""
        cpu = self._compute_cpu_pct()
        container_mem = _read_cgroup_memory()
        host_mem = _read_host_memory()
        # Prefer container utilization when cgroup limit is enforced; else host utilization.
        ram_pct = (
            container_mem["utilization_pct"]
            if container_mem["utilization_pct"] is not None
            else host_mem["utilization_pct"]
        )
        disk = _read_disk_usage()
        temp_c = _read_cpu_temperature_c()
        pg = _collect_local_postgres_metrics() if include_db else {"source": "skipped", "utilization_pct": None}
        rds = _collect_local_redis_metrics() if include_redis else {"source": "skipped", "connected": None, "utilization_pct": None}

        overall, comps = self.evaluate_metrics(
            cpu_pct=cpu.get("utilization_pct"),
            ram_pct=ram_pct,
            disk_pct=disk.get("utilization_pct"),
            temp_c=temp_c,
            redis_mem_pct=rds.get("utilization_pct"),
            pg_conn_pct=pg.get("utilization_pct"),
        )
        snap = {
            "overall_status": overall,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "stale": False,
            "cpu": cpu,
            "memory": {
                "container": container_mem,
                "host": host_mem,
                "utilization_pct": ram_pct,
            },
            "disk": disk,
            "temperature_c": temp_c,
            "postgres": pg,
            "redis": rds,
            "component_states": comps,
            "thresholds": asdict(self.thresholds),
        }
        with self._lock:
            self._cached = snap
            self._cached_monotonic = time.monotonic()
        return dict(snap)

    def snapshot(self) -> dict[str, Any]:
        """O(1) cached read — never performs disk, DB, or Redis I/O on request paths."""
        ttl = _float_env("LOCAL_METRICS_STALE_SECONDS", 60.0, min_val=5.0, max_val=600.0)
        with self._lock:
            snap = dict(self._cached)
            is_stale = (self._cached_monotonic == 0.0) or ((time.monotonic() - self._cached_monotonic) >= ttl)
        snap["stale"] = is_stale
        return snap


_DEFAULT_LOCAL_MONITOR: LocalResourceMonitor | None = None
_DEFAULT_LOCAL_MONITOR_LOCK = threading.Lock()


def get_local_resource_monitor() -> LocalResourceMonitor:
    global _DEFAULT_LOCAL_MONITOR
    with _DEFAULT_LOCAL_MONITOR_LOCK:
        if _DEFAULT_LOCAL_MONITOR is None:
            _DEFAULT_LOCAL_MONITOR = LocalResourceMonitor()
        return _DEFAULT_LOCAL_MONITOR


async def local_resource_monitor_loop(interval_seconds: float | None = None) -> None:
    """Periodic unprivileged background refresh for self-hosted/hybrid deployments."""
    from core.resources.providers import load_provider_config

    monitor = get_local_resource_monitor()
    while True:
        try:
            cfg = load_provider_config()
            await asyncio.to_thread(
                monitor.refresh,
                include_db=cfg.uses_local_db,
                include_redis=cfg.uses_local_redis,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Local resource monitor refresh failed", exc_info=True)
        sleep_s = interval_seconds if interval_seconds is not None else _float_env(
            "LOCAL_METRICS_INTERVAL_SECONDS", 15.0, min_val=5.0, max_val=300.0
        )
        await asyncio.sleep(sleep_s)
