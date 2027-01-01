"""Bounded in-memory resource telemetry aggregator.

Design constraints:
- Zero per-query / per-request Redis or PostgreSQL writes.
- Fixed, bounded label sets for components and commands to prevent cardinality growth.
- Never stores credentials, DSNs, access tokens, or request payloads.
- Remains fully operational during Redis and PostgreSQL outages.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import threading
import time
from typing import Any

_KNOWN_REDIS_COMPONENTS = frozenset({
    "cache_async",
    "cache_sync",
    "usage_tracker",
    "wakeup",
    "outbox",
    "other",
})

_KNOWN_REDIS_COMMANDS = frozenset({
    "GET",
    "SET",
    "DEL",
    "EVAL",
    "SCAN",
    "HGET",
    "HSET",
    "HSETNX",
    "HINCRBY",
    "PING",
    "PUBLISH",
    "SUBSCRIBE",
    "EXPIRE",
    "HDEL",
    "OTHER",
})


def _bound_label(value: str, allowed: frozenset[str], fallback: str) -> str:
    normalized = str(value or "").strip()
    if normalized in allowed:
        return normalized
    return fallback


class ResourceUsageTracker:
    """Thread-safe, bounded in-memory metrics for Postgres, Redis, Inngest & overhead."""

    def __init__(self, clock=None, *, process_id: str | None = None) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._process_id = str(
            process_id
            or os.getenv("STOCKPULSE_PROCESS_ID")
            or f"pid-{os.getpid()}"
        ).strip()[:64]
        self._started_at = time.time()
        self._billing_period = self._current_billing_period()
        self.reset()

    def _current_billing_period(self) -> str:
        now = self._clock() if self._clock is not None else datetime.now(timezone.utc)
        return now.astimezone(timezone.utc).strftime("%Y-%m")

    def _rollover_locked(self, billing_period: str | None = None) -> bool:
        """Atomically roll over counters while caller holds `self._lock`."""
        current = billing_period or self._current_billing_period()
        if current == self._billing_period:
            return False
        self._billing_period = current
        self._pg = {
            "queries_executed": 0,
            "estimated_result_bytes": 0,
            "rows_returned": 0,
            "duration_ms_sum": 0.0,
            "duration_ms_max": 0.0,
            "failed_queries": 0,
        }
        self._redis["commands_total"] = 0
        self._redis["lua_executions"] = 0
        self._redis["commands_by_component"] = {k: 0 for k in sorted(_KNOWN_REDIS_COMPONENTS)}
        self._redis["commands_by_type"] = {k: 0 for k in sorted(_KNOWN_REDIS_COMMANDS)}
        self._inngest["function_executions"] = 0
        self._inngest["step_executions"] = 0
        self._inngest["failed_runs"] = 0
        self._inngest["retries"] = 0
        return True

    def maybe_rollover(self, billing_period: str | None = None) -> bool:
        """Roll over monthly counters cleanly when the UTC billing month advances."""
        with self._lock:
            return self._rollover_locked(billing_period)

    def reset(self) -> None:
        with self._lock:
            self._pg = {
                "queries_executed": 0,
                "estimated_result_bytes": 0,
                "rows_returned": 0,
                "duration_ms_sum": 0.0,
                "duration_ms_max": 0.0,
                "failed_queries": 0,
            }
            self._redis = {
                "commands_total": 0,
                "cache_hits": 0,
                "cache_misses": 0,
                "cache_fallbacks": 0,
                "lua_executions": 0,
                "command_failures": 0,
                "connection_attempts": 0,
                "connection_failures": 0,
                "estimated_memory_bytes": None,
                "commands_by_component": {k: 0 for k in sorted(_KNOWN_REDIS_COMPONENTS)},
                "commands_by_type": {k: 0 for k in sorted(_KNOWN_REDIS_COMMANDS)},
            }
            self._inngest = {
                "function_executions": 0,
                "step_executions": 0,
                "failed_runs": 0,
                "retries": 0,
                "queue_depth": 0,
            }
            self._overhead = {
                "record_calls": 0,
                "flush_count": 0,
                "last_flush_duration_ms": 0.0,
            }

    # --- PostgreSQL ---
    def record_pg_query(
        self,
        *,
        duration_ms: float = 0.0,
        estimated_bytes: int = 0,
        rows: int = 0,
        failed: bool = False,
    ) -> None:
        dur = max(0.0, float(duration_ms or 0.0))
        est = max(0, int(estimated_bytes or 0))
        row_count = max(0, int(rows or 0))
        with self._lock:
            self._rollover_locked()
            self._pg["queries_executed"] += 1
            self._pg["estimated_result_bytes"] += est
            self._pg["rows_returned"] += row_count
            self._pg["duration_ms_sum"] += dur
            if dur > self._pg["duration_ms_max"]:
                self._pg["duration_ms_max"] = dur
            if failed:
                self._pg["failed_queries"] += 1
            self._overhead["record_calls"] += 1

    # --- Redis ---
    def record_redis_command(
        self,
        command: str,
        *,
        component: str = "other",
        count: int = 1,
        failed: bool = False,
        is_lua: bool = False,
    ) -> None:
        cmd_label = _bound_label(str(command or "").upper(), _KNOWN_REDIS_COMMANDS, "OTHER")
        comp_label = _bound_label(str(component or "").lower(), _KNOWN_REDIS_COMPONENTS, "other")
        delta = max(1, int(count or 1))
        with self._lock:
            self._rollover_locked()
            self._redis["commands_total"] += delta
            self._redis["commands_by_component"][comp_label] += delta
            self._redis["commands_by_type"][cmd_label] += delta
            if is_lua or cmd_label == "EVAL":
                self._redis["lua_executions"] += delta
            if failed:
                self._redis["command_failures"] += delta
            self._overhead["record_calls"] += 1

    def record_redis_connection(self, *, failed: bool = False) -> None:
        with self._lock:
            self._redis["connection_attempts"] += 1
            if failed:
                self._redis["connection_failures"] += 1
            self._overhead["record_calls"] += 1

    def record_redis_cache_event(self, event: str) -> None:
        with self._lock:
            if event == "hit":
                self._redis["cache_hits"] += 1
            elif event == "miss":
                self._redis["cache_misses"] += 1
            elif event == "fallback":
                self._redis["cache_fallbacks"] += 1
            self._overhead["record_calls"] += 1

    def set_redis_estimated_memory(self, memory_bytes: int | None) -> None:
        with self._lock:
            self._redis["estimated_memory_bytes"] = (
                max(0, int(memory_bytes)) if memory_bytes is not None else None
            )

    # --- Inngest ---
    def record_inngest_execution(
        self,
        *,
        steps: int = 0,
        failed: bool = False,
        retried: bool = False,
    ) -> None:
        with self._lock:
            self._rollover_locked()
            self._inngest["function_executions"] += 1
            self._inngest["step_executions"] += max(0, int(steps or 0))
            if failed:
                self._inngest["failed_runs"] += 1
            if retried:
                self._inngest["retries"] += 1
            self._overhead["record_calls"] += 1

    def set_inngest_queue_depth(self, depth: int) -> None:
        with self._lock:
            self._inngest["queue_depth"] = max(0, int(depth or 0))

    # --- Observability overhead ---
    def record_flush(self, duration_ms: float) -> None:
        with self._lock:
            self._overhead["flush_count"] += 1
            self._overhead["last_flush_duration_ms"] = max(0.0, float(duration_ms or 0.0))

    def export_monthly_state(self) -> dict[str, Any]:
        """Export a per-process monotonic checkpoint keyed by stable process_id."""
        self.maybe_rollover()
        with self._lock:
            own = {
                "redis_commands_total": self._redis["commands_total"],
                "redis_lua_executions": self._redis["lua_executions"],
                "redis_by_component": dict(self._redis["commands_by_component"]),
                "inngest_function_executions": self._inngest["function_executions"],
                "inngest_step_executions": self._inngest["step_executions"],
                "inngest_failed_runs": self._inngest["failed_runs"],
                "inngest_retries": self._inngest["retries"],
            }
            return {
                "billing_period": self._billing_period,
                "by_process": {self._process_id: own},
                **own,
            }

    def restore_monthly_state(self, state: dict[str, Any] | None) -> bool:
        """Restore this process's own monotonic counters only if billing period matches.

        Never absorbs another process's counters into `self._process_id`, preventing
        double-counting when `merge_monthly_states()` sums across distinct processes.
        """
        if not isinstance(state, dict):
            return False
        current = self._current_billing_period()
        if state.get("billing_period") != current:
            return False
        by_proc = state.get("by_process")
        if isinstance(by_proc, dict):
            own_state = by_proc.get(self._process_id)
            if not isinstance(own_state, dict):
                return False
            target = own_state
        else:
            target = state
        with self._lock:
            self._billing_period = current
            self._redis["commands_total"] = max(
                self._redis["commands_total"], int(target.get("redis_commands_total", 0) or 0)
            )
            self._redis["lua_executions"] = max(
                self._redis["lua_executions"], int(target.get("redis_lua_executions", 0) or 0)
            )
            for comp, val in (target.get("redis_by_component") or {}).items():
                if comp in self._redis["commands_by_component"]:
                    self._redis["commands_by_component"][comp] = max(
                        self._redis["commands_by_component"][comp], int(val or 0)
                    )
            self._inngest["function_executions"] = max(
                self._inngest["function_executions"], int(target.get("inngest_function_executions", 0) or 0)
            )
            self._inngest["step_executions"] = max(
                self._inngest["step_executions"], int(target.get("inngest_step_executions", 0) or 0)
            )
            self._inngest["failed_runs"] = max(
                self._inngest["failed_runs"], int(target.get("inngest_failed_runs", 0) or 0)
            )
            self._inngest["retries"] = max(
                self._inngest["retries"], int(target.get("inngest_retries", 0) or 0)
            )
            return True

    def snapshot(self) -> dict[str, Any]:
        self.maybe_rollover()
        with self._lock:
            pg = dict(self._pg)
            redis_snap = {
                **{k: v for k, v in self._redis.items() if not isinstance(v, dict)},
                "commands_by_component": dict(self._redis["commands_by_component"]),
                "commands_by_type": dict(self._redis["commands_by_type"]),
            }
            inngest_snap = dict(self._inngest)
            overhead_snap = dict(self._overhead)
        uptime_seconds = max(0.0, time.time() - self._started_at)
        return {
            "billing_period": self._billing_period,
            "uptime_seconds": round(uptime_seconds, 2),
            "postgres": {
                **pg,
                "measurement_source": "app_estimated",
                "duration_ms_avg": (
                    round(pg["duration_ms_sum"] / pg["queries_executed"], 3)
                    if pg["queries_executed"] else 0.0
                ),
            },
            "redis": redis_snap,
            "inngest": inngest_snap,
            "observability_overhead": overhead_snap,
        }


_DEFAULT_TRACKER: ResourceUsageTracker | None = None
_DEFAULT_TRACKER_LOCK = threading.Lock()


def get_resource_tracker() -> ResourceUsageTracker:
    global _DEFAULT_TRACKER
    with _DEFAULT_TRACKER_LOCK:
        if _DEFAULT_TRACKER is None:
            _DEFAULT_TRACKER = ResourceUsageTracker()
        return _DEFAULT_TRACKER


_SCALAR_MONTHLY_KEYS = (
    "redis_commands_total",
    "redis_lua_executions",
    "inngest_function_executions",
    "inngest_step_executions",
    "inngest_failed_runs",
    "inngest_retries",
)


def merge_monthly_states(local_state: dict[str, Any], shared_state: dict[str, Any] | None) -> dict[str, Any]:
    """Combine independent per-process monotonic checkpoints by summing across processes.

    For the same process_id, takes max (idempotent replay); across distinct
    process_ids, sums so two workers contributing 10 and 40 produce 50.
    """
    if not isinstance(shared_state, dict):
        return dict(local_state)
    local_period = str(local_state.get("billing_period") or "")
    shared_period = str(shared_state.get("billing_period") or "")
    if shared_period > local_period:
        return dict(shared_state)
    if shared_period < local_period:
        return dict(local_state)

    merged_procs: dict[str, dict[str, Any]] = {}
    for source in (shared_state.get("by_process") or {}, local_state.get("by_process") or {}):
        if not isinstance(source, dict):
            continue
        for pid_id, entry in source.items():
            if not isinstance(entry, dict):
                continue
            existing = merged_procs.get(pid_id)
            if existing is None:
                merged_procs[pid_id] = {
                    **{k: int(entry.get(k, 0) or 0) for k in _SCALAR_MONTHLY_KEYS},
                    "redis_by_component": {
                        c: int(v or 0) for c, v in (entry.get("redis_by_component") or {}).items()
                    },
                }
            else:
                for k in _SCALAR_MONTHLY_KEYS:
                    existing[k] = max(existing[k], int(entry.get(k, 0) or 0))
                for c, v in (entry.get("redis_by_component") or {}).items():
                    existing["redis_by_component"][c] = max(
                        existing["redis_by_component"].get(c, 0), int(v or 0)
                    )

    totals = {k: sum(p[k] for p in merged_procs.values()) for k in _SCALAR_MONTHLY_KEYS}
    comp_totals: dict[str, int] = {}
    for p in merged_procs.values():
        for c, v in p["redis_by_component"].items():
            comp_totals[c] = comp_totals.get(c, 0) + int(v or 0)

    return {
        "billing_period": local_period,
        "by_process": merged_procs,
        **totals,
        "redis_by_component": comp_totals,
    }
