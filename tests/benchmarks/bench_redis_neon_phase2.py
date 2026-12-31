#!/usr/bin/env python3
"""Local Redis/Neon Phase 2 benchmarks: equivalent uncached vs cached workloads.

This benchmark runs entirely against local in-process services:
- a local SQLite table stands in for PostgreSQL reads,
- an in-process fake Redis stands in for Redis GET/SET and failure modes.

It reports application-estimated query counts, result bytes, Redis fallback
rates, latency percentiles, and an estimated transfer budget. These are local
measurements only; they are not measured Neon wire bytes or production cost.

Usage (from repository root):
    venv/bin/python tests/benchmarks/bench_redis_neon_phase2.py
    venv/bin/python tests/benchmarks/bench_redis_neon_phase2.py --json-out /tmp/bench.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import statistics
import sys
import time
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Keep benchmark warnings quiet while still using the production counter path.
import os

os.environ.setdefault("CACHE_QUERY_WARNING_THRESHOLD", "100000000")
os.environ.setdefault("CACHE_RESULT_BYTES_WARNING_THRESHOLD", "100000000000")

from core.cache import Cache, cache_metrics, db_metrics, record_db_query  # noqa: E402

COMMAND_OVERHEAD_BYTES = 32


@dataclass
class BackendStats:
    lookups: int = 0
    hits: int = 0
    misses: int = 0
    failed_lookups: int = 0
    sets: int = 0
    successful_sets: int = 0
    failed_sets: int = 0
    bytes_sent: int = 0
    bytes_received: int = 0

    @property
    def fallback_rate(self) -> float:
        return self.failed_lookups / self.lookups if self.lookups else 0.0

    @property
    def total_bytes(self) -> int:
        return self.bytes_sent + self.bytes_received

    def as_dict(self) -> dict[str, Any]:
        return {
            "lookups": self.lookups,
            "hits": self.hits,
            "misses": self.misses,
            "failed_lookups": self.failed_lookups,
            "sets": self.sets,
            "successful_sets": self.successful_sets,
            "failed_sets": self.failed_sets,
            "fallback_rate": round(self.fallback_rate, 6),
            "bytes_sent": self.bytes_sent,
            "bytes_received": self.bytes_received,
            "total_bytes": self.total_bytes,
        }


class SimulatedRedis:
    """Async Redis fake matching the Cache backend surface used by the bench.

    ``failure_mode``:
      - ``none``: healthy Redis
      - ``always``: every Redis operation fails (full outage)
      - ``interval``: every ``fail_every``-th operation fails (partial outage)
    """

    def __init__(
        self,
        *,
        latency_ms: float = 0.2,
        failure_mode: str = "none",
        fail_every: int = 3,
    ):
        self.latency_ms = max(0.0, float(latency_ms))
        self.failure_mode = failure_mode
        self.fail_every = max(1, int(fail_every))
        self.values: dict[str, str] = {}
        self.stats = BackendStats()
        self._lookup_ops = 0
        self._set_ops = 0

    @property
    def _connected(self) -> bool:
        return self.failure_mode != "always"

    def _fails(self, kind: str) -> bool:
        if self.failure_mode == "always":
            return True
        if kind == "lookup":
            self._lookup_ops += 1
            return self.failure_mode == "interval" and self._lookup_ops % self.fail_every == 0
        self._set_ops += 1
        return self.failure_mode == "interval" and self._set_ops % self.fail_every == 0

    async def _sleep(self) -> None:
        if self.latency_ms:
            await asyncio.sleep(self.latency_ms / 1000)

    async def lookup(self, key: str) -> tuple[bool, Any]:
        self.stats.lookups += 1
        await self._sleep()
        if self._fails("lookup"):
            self.stats.failed_lookups += 1
            self.stats.bytes_sent += len(key.encode("utf-8")) + COMMAND_OVERHEAD_BYTES
            return False, None
        data = self.values.get(key)
        if data is None:
            self.stats.misses += 1
            self.stats.bytes_sent += len(key.encode("utf-8")) + COMMAND_OVERHEAD_BYTES
            self.stats.bytes_received += COMMAND_OVERHEAD_BYTES
            return True, None
        self.stats.hits += 1
        payload = data.encode("utf-8")
        self.stats.bytes_sent += len(key.encode("utf-8")) + COMMAND_OVERHEAD_BYTES
        self.stats.bytes_received += len(payload) + COMMAND_OVERHEAD_BYTES
        return True, json.loads(data)

    async def get(self, key: str) -> Any:
        _, value = await self.lookup(key)
        return value

    async def set(self, key: str, value: Any, ttl: int | None = None, **kwargs: Any) -> bool:
        self.stats.sets += 1
        encoded = json.dumps(value)
        await self._sleep()
        if self._fails("set"):
            self.stats.failed_sets += 1
            self.stats.bytes_sent += len(key.encode("utf-8")) + len(encoded.encode("utf-8")) + COMMAND_OVERHEAD_BYTES
            return False
        self.values[key] = encoded
        self.stats.successful_sets += 1
        self.stats.bytes_sent += len(key.encode("utf-8")) + len(encoded.encode("utf-8")) + COMMAND_OVERHEAD_BYTES
        self.stats.bytes_received += 4 + COMMAND_OVERHEAD_BYTES
        return True

    async def delete(self, key: str, **kwargs: Any) -> bool:
        await self._sleep()
        if self._fails("set"):
            return False
        self.values.pop(key, None)
        return True

    async def clear_prefix(self, prefix: str, **kwargs: Any) -> bool:
        await self._sleep()
        if self._fails("set"):
            return False
        for key in list(self.values):
            if key.startswith(prefix):
                del self.values[key]
        return True

    async def publish_invalidation(self, channel: str, message: str) -> int:
        return 0 if self.failure_mode == "always" else 1

    async def close(self) -> None:
        return None


class LocalReadStore:
    """Small SQLite-backed local read source with realistic serialized rows."""

    def __init__(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute(
            "CREATE TABLE app_state_records (namespace TEXT NOT NULL, key TEXT NOT NULL, payload_json TEXT NOT NULL)"
        )
        self.connection.commit()

    def put(self, key: str, payload: dict[str, Any]) -> bytes:
        raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        self.connection.execute(
            "INSERT INTO app_state_records (namespace, key, payload_json) VALUES ('bench', ?, ?)",
            (key, raw),
        )
        self.connection.commit()
        return raw.encode("utf-8")

    def fetch(self, key: str) -> str:
        row = self.connection.execute(
            "SELECT payload_json FROM app_state_records WHERE namespace='bench' AND key=?", (key,)
        ).fetchone()
        if row is None:
            raise KeyError(key)
        return row[0]

    def close(self) -> None:
        self.connection.close()


def make_payload(index: int, *, target_bytes: int) -> dict[str, Any]:
    """Build a deterministic payload near ``target_bytes`` encoded size."""
    rows = []
    item = {
        "symbol": "TCS.NS",
        "last_price": 3456.78,
        "change_percent": 1.23,
        "volume": 1234567,
        "notes": "derived-market-cache-payload " * 4,
    }
    size = 2
    row = 0
    while size < target_bytes:
        candidate = {**item, "id": row, "rank": index * 1000 + row}
        candidate["padding"] = "x" * max(0, min(128, target_bytes // 40))
        rows.append(candidate)
        size = len(json.dumps({"index": index, "rows": rows}, separators=(",", ":")))
        row += 1
    return {"index": index, "rows": rows}


def percentile(values: list[float], quantile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = max(0, min(len(ordered) - 1, math.ceil(quantile * len(ordered)) - 1))
    return ordered[position]


@dataclass
class ScenarioResult:
    name: str
    mode: str
    iterations: int
    payload_bytes: int
    latencies_ms: list[float] = field(default_factory=list)
    db_queries: int = 0
    db_result_bytes: int = 0
    cache_snapshot: dict[str, int] = field(default_factory=dict)
    backend_snapshot: dict[str, Any] = field(default_factory=dict)
    redis_bytes: int = 0

    def as_dict(self) -> dict[str, Any]:
        estimated_total = self.db_result_bytes + self.redis_bytes
        return {
            "name": self.name,
            "mode": self.mode,
            "iterations": self.iterations,
            "payload_bytes": self.payload_bytes,
            "latency_ms": {
                "mean": round(statistics.mean(self.latencies_ms), 4) if self.latencies_ms else 0.0,
                "p50": round(percentile(self.latencies_ms, 0.50), 4),
                "p95": round(percentile(self.latencies_ms, 0.95), 4),
                "p99": round(percentile(self.latencies_ms, 0.99), 4),
                "min": round(min(self.latencies_ms), 4) if self.latencies_ms else 0.0,
                "max": round(max(self.latencies_ms), 4) if self.latencies_ms else 0.0,
            },
            "db_queries_total": self.db_queries,
            "db_queries_per_iteration": round(self.db_queries / self.iterations, 6),
            "db_result_bytes_total": self.db_result_bytes,
            "db_result_bytes_per_iteration": round(self.db_result_bytes / self.iterations, 2),
            "redis": self.backend_snapshot,
            "redis_fallback_rate": self.backend_snapshot.get("fallback_rate", 0.0),
            "cache_metrics": self.cache_snapshot,
            "estimated_transfer_bytes": {
                "database_result_bytes": self.db_result_bytes,
                "redis_bytes": self.redis_bytes,
                "total": estimated_total,
                "per_iteration": round(estimated_total / self.iterations, 2),
            },
        }


def reset_metrics() -> None:
    for key in list(cache_metrics):
        cache_metrics[key] = 0
    for key in list(db_metrics):
        db_metrics[key] = 0


async def run_scenario(
    name: str,
    *,
    store: LocalReadStore,
    key: str,
    payload: dict[str, Any],
    cache: Cache | None,
    backend: SimulatedRedis | None,
    iterations: int,
    warmup: int,
) -> ScenarioResult:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    if cache is None:
        async def operation() -> None:
            row = store.fetch(key)
            record_db_query("bench_uncached_read", result_bytes=len(row.encode("utf-8")))
            return None
    else:
        async def operation() -> None:
            value = await cache.aget(key)
            if value is None:
                row = store.fetch(key)
                record_db_query(f"bench_cached_fill:{name}", result_bytes=len(row.encode("utf-8")))
                value = json.loads(row)
                await cache.aset(key, value)
            return None

    for _ in range(warmup):
        await operation()

    reset_metrics()
    if backend is not None:
        backend.stats = BackendStats()
    latencies: list[float] = []
    for _ in range(iterations):
        started = time.perf_counter()
        await operation()
        latencies.append((time.perf_counter() - started) * 1000.0)

    snapshot = dict(cache_metrics)
    backend_snapshot = backend.stats.as_dict() if backend is not None else {}
    return ScenarioResult(
        name=name,
        mode="uncached" if cache is None else "cached",
        iterations=iterations,
        payload_bytes=len(raw),
        latencies_ms=latencies,
        db_queries=int(db_metrics["queries"]),
        db_result_bytes=int(db_metrics["result_bytes"]),
        cache_snapshot=snapshot,
        backend_snapshot=backend_snapshot,
        redis_bytes=backend.stats.total_bytes if backend is not None else 0,
    )


async def run_all(iterations: int | None = None) -> dict[str, Any]:
    store = LocalReadStore()
    results: list[ScenarioResult] = []
    try:
        configs = [
            # (workload, target payload bytes, default iterations)
            ("paper_account_read", 1200, 400),
            ("market_overview_read", 4000, 300),
            ("dashboard_signals_read", 20000, 200),
        ]
        for workload, target_bytes, default_iterations in configs:
            scenario_iterations = iterations or default_iterations
            payload = make_payload(0, target_bytes=target_bytes)
            key = f"{workload}:default"
            actual_bytes = len(store.put(key, payload))
            assert actual_bytes > 0
            uncached = await run_scenario(
                f"{workload}_uncached", store=store, key=key, payload=payload,
                cache=None, backend=None, iterations=scenario_iterations, warmup=5,
            )
            results.append(uncached)

            backend = SimulatedRedis(latency_ms=0.2, failure_mode="none")
            cache = Cache(ttl_seconds=300, namespace=f"bench-{workload}", max_size=1000)
            cache._redis = backend
            results.append(await run_scenario(
                f"{workload}_cached", store=store, key=key, payload=payload,
                cache=cache, backend=backend, iterations=scenario_iterations, warmup=5,
            ))

        # Redis outage and degraded modes for the market overview workload.
        workload, target_bytes = "market_overview_read", 4000
        payload = make_payload(1, target_bytes=target_bytes)
        key = f"{workload}:outage"
        store.put(key, payload)
        for label, mode, fail_every in (
            ("redis_outage", "always", 3),
            ("redis_30pct_failure", "interval", 3),
        ):
            backend = SimulatedRedis(latency_ms=0.5, failure_mode=mode, fail_every=fail_every)
            cache = Cache(ttl_seconds=300, namespace=f"bench-{workload}-{label}", max_size=1000)
            cache._redis = backend
            results.append(await run_scenario(
                f"{workload}_cached_{label}", store=store, key=key, payload=payload,
                cache=cache, backend=backend, iterations=iterations or 300, warmup=5,
            ))
    finally:
        store.close()

    comparisons = compare_pairs([result.as_dict() for result in results])
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": "local SQLite + in-process simulated Redis (not production Neon)",
        "metadata": {
            "query_counts_source": "application explicit record_db_query calls",
            "bytes_source": "UTF-8 JSON payload estimates and simulated Redis command sizes, not wire bytes",
            "command_overhead_bytes_per_operation": COMMAND_OVERHEAD_BYTES,
            "redis_simulated_latency_ms": {"healthy": 0.2, "degraded": 0.5},
        },
        "results": [result.as_dict() for result in results],
        "comparisons": comparisons,
    }


def compare_pairs(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_name = {result["name"]: result for result in results}
    comparisons = []
    for name, cached in by_name.items():
        if name.endswith("_cached") or "_cached_" in name:
            base = name.replace("_cached", "")
            uncached = by_name.get(f"{base}_uncached")
            if uncached is None and base.startswith("market_overview_read"):
                uncached = by_name.get("market_overview_read_uncached")
            if uncached is None:
                continue
            comparisons.append({
                "workload": base,
                "cached_scenario": name,
                "uncached_scenario": uncached["name"],
                "query_reduction_pct": reduction_pct(
                    uncached["db_queries_total"], cached["db_queries_total"]
                ),
                "db_result_bytes_reduction_pct": reduction_pct(
                    uncached["db_result_bytes_total"], cached["db_result_bytes_total"]
                ),
                "estimated_transfer_reduction_pct": reduction_pct(
                    uncached["estimated_transfer_bytes"]["total"],
                    cached["estimated_transfer_bytes"]["total"],
                ),
                "latency_p50_reduction_pct": reduction_pct(
                    uncached["latency_ms"]["p50"], cached["latency_ms"]["p50"]
                ),
                "latency_p95_reduction_pct": reduction_pct(
                    uncached["latency_ms"]["p95"], cached["latency_ms"]["p95"]
                ),
                "redis_fallback_rate": cached["redis_fallback_rate"],
            })
    return comparisons


def reduction_pct(before: float, after: float) -> float:
    if before <= 0:
        return 0.0
    return round((1.0 - after / before) * 100.0, 2)


def print_summary(report: dict[str, Any]) -> None:
    print("\n" + "=" * 112)
    print("Redis/Neon Phase 2 local benchmarks — uncached vs cached (local fakes only)")
    print("=" * 112)
    print(
        f"{'Scenario':<48} {'p50 ms':>8} {'p95 ms':>8} {'Queries':>8} "
        f"{'DB bytes':>11} {'Redis bytes':>11} {'Fallback':>9} {'Est total':>11}"
    )
    for result in report["results"]:
        transfer = result["estimated_transfer_bytes"]
        print(
            f"{result['name']:<48} {result['latency_ms']['p50']:>8.3f} "
            f"{result['latency_ms']['p95']:>8.3f} {result['db_queries_total']:>8} "
            f"{result['db_result_bytes_total']:>11,} {result['redis']['total_bytes'] if result['redis'] else 0:>11,} "
            f"{result['redis_fallback_rate'] * 100:>8.1f}% {transfer['total']:>11,}"
        )
    print("\nComparisons (negative latency/transfer change means increase):")
    for comparison in report["comparisons"]:
        print(
            f"  {comparison['workload']}: queries {comparison['query_reduction_pct']:+.2f}% "
            f"DB bytes {comparison['db_result_bytes_reduction_pct']:+.2f}% "
            f"estimated transfer {comparison['estimated_transfer_reduction_pct']:+.2f}% "
            f"p50 {comparison['latency_p50_reduction_pct']:+.2f}% "
            f"p95 {comparison['latency_p95_reduction_pct']:+.2f}% "
            f"fallback {comparison['redis_fallback_rate'] * 100:.1f}%"
        )


async def amain(args: argparse.Namespace) -> dict[str, Any]:
    report = await run_all(iterations=args.iterations)
    print_summary(report)
    if args.json_out:
        path = Path(args.json_out)
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(f"\nWrote JSON report to {path}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=None, help="Override iterations per scenario")
    parser.add_argument("--json-out", default=None, help="Write full JSON report to this path")
    args = parser.parse_args()
    asyncio.run(amain(args))


if __name__ == "__main__":
    main()
