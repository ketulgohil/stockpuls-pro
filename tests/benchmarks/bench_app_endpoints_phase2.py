#!/usr/bin/env python3
"""Exercise real FastAPI routes for local Redis/Neon Phase 2 measurements.

No network services are contacted. Market data is deterministic, Redis is left
in its normal local-fallback mode, and paper state is written under a temp dir.
Numbers are app-counter/local estimates, not provider wire or billing data.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Set safe, disposable paths before importing the app (which loads settings at
# module import time). This prevents accidental use of a caller's DB/state.
_APP_TMP = tempfile.TemporaryDirectory(prefix="phase2-app-benchmark-")
os.environ["STOCKPULSE_STATE_STORE"] = "file"
os.environ["DATABASE_URL"] = "postgresql://benchmark:benchmark@127.0.0.1:1/benchmark"
os.environ["POSTGRES_URL"] = os.environ["DATABASE_URL"]
os.environ["TESTING"] = "1"
os.environ["DB_USAGE_PATH"] = str(Path(_APP_TMP.name) / "db_usage.json")
os.environ["REDIS_URL"] = ""
os.environ["CACHE_REDIS_URL"] = ""

from fastapi.testclient import TestClient
from core.cache import cache_metrics, db_metrics
from core.intraday.paper_trading import PaperTradingDesk
import api.market as market
import main


PAYLOAD = {
    "^NSEI": {"price": 25000, "change": 100, "changePercent": .4, "dayHigh": 25100, "dayLow": 24900, "previousClose": 24900},
    "^BSESN": {"price": 82000, "change": 200, "changePercent": .25},
    "^NSEBANK": {"price": 52000, "change": 150, "changePercent": .3},
    "^CNXIT": {"price": 40000, "change": 50, "changePercent": .1},
    "^NSEMDCP50": {"price": 16000, "change": 40, "changePercent": .2},
}


def reset_metrics():
    for key in cache_metrics:
        cache_metrics[key] = 0
    for key in db_metrics:
        db_metrics[key] = 0


def pct(values, q):
    ordered = sorted(values)
    return round(ordered[min(len(ordered)-1, max(0, math.ceil(q * len(ordered))-1))], 3) if ordered else 0


def run(iterations: int) -> dict:
    scenarios = []
    calls = {"provider": 0}
    def provider(_symbols):
        calls["provider"] += 1
        return PAYLOAD
    market.upstox_data.get_market_indices = provider
    client = TestClient(main.app, raise_server_exceptions=False)

    def request():
        started = time.perf_counter()
        response = client.get("/api/market")
        return (time.perf_counter() - started) * 1000, response.status_code, len(response.content)

    def collect(name, operation, n, actual_requests=None):
        reset_metrics()
        samples, errors, response_bytes = [], 0, 0
        for _ in range(n):
            latency, status, size = operation()
            samples.append(latency)
            errors += status >= 400
            response_bytes += size
        measured_requests = actual_requests if actual_requests is not None else n
        scenarios.append({"scenario": name, "requests": measured_requests, "errors": errors,
          "throughput_rps": round(measured_requests / (sum(samples) / 1000), 2) if sum(samples) else 0,
          "latency_p50_ms": pct(samples, .50), "latency_p95_ms": pct(samples, .95),
          "response_bytes": response_bytes, "db_queries": int(db_metrics["queries"]),
          "db_result_bytes": int(db_metrics["result_bytes"]),
          "cache": dict(cache_metrics), "provider_calls": calls["provider"]})

    try:
        # Decorator-backed real endpoint, with source cache reset between cohorts.
        market._overview_cache.clear()
        collect("cold_cache_fill", request, 1)
        collect("warm_cache_hits", request, iterations)
        market._overview_cache.clear()
        collect("expired_simulated_clear_and_refill", request, 1)

        # No Redis URL is configured; this is the normal Redis-degraded local
        # fallback path, exercised through the production Cache decorator.
        market._overview_cache.clear()
        collect("degraded_redis_unconfigured_fallback", request, iterations)

        market._overview_cache.clear()
        def concurrent_cohort():
            started = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(2, iterations))) as pool:
                results = list(pool.map(lambda _: client.get("/api/market"), range(iterations)))
            elapsed = (time.perf_counter() - started) * 1000
            return elapsed / max(1, len(results)), max((r.status_code for r in results), default=500), sum(len(r.content) for r in results)
        collect("concurrent_users", concurrent_cohort, 1, actual_requests=iterations)

        with tempfile.TemporaryDirectory(prefix="phase2-paper-bench-") as tmp:
            def paper_cycle(index):
                desk = PaperTradingDesk(storage_file=str(Path(tmp) / f"paper-{index}.json"))
                pos = desk.execute_buy("BENCH", 1, 90, 110, entry_price=100)
                desk.close_position(pos["id"], exit_price=101)
                r = client.get("/api/market")
                return r

            def paper_cohort():
                started = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(2, iterations))) as pool:
                    responses = list(pool.map(paper_cycle, range(iterations)))
                elapsed = (time.perf_counter() - started) * 1000
                return elapsed / max(1, len(responses)), max(r.status_code for r in responses), sum(len(r.content) for r in responses)

            collect("active_paper_trading_plus_endpoint", paper_cohort, 1, actual_requests=iterations)

            def background_cycle(index):
                from core.db_usage import record_query, UsageTracker
                tracker = UsageTracker(path=Path(tmp) / f"usage-{index}.json")
                record_query(result_bytes=64)
                tracker.flush()
                return client.get("/api/market")

            def background_cohort():
                started = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(2, iterations))) as pool:
                    responses = list(pool.map(background_cycle, range(iterations)))
                elapsed = (time.perf_counter() - started) * 1000
                return elapsed / max(1, len(responses)), max(r.status_code for r in responses), sum(len(r.content) for r in responses)

            collect("background_usage_flush_plus_endpoint", background_cohort, 1, actual_requests=iterations)
    finally:
        client.close()
    return {"environment": "local FastAPI TestClient; deterministic provider; Redis local fallback; isolated temp paper/usage files",
            "estimate_warning": "DB bytes are application counters; response bytes are ASGI body sizes; neither represents Neon wire/billing. No Redis server is contacted.",
            "results": scenarios}


def main_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--json-out")
    args = parser.parse_args()
    report = run(max(1, args.iterations))
    print(f"{'Scenario':<44} {'n':>5} {'p50 ms':>9} {'p95 ms':>9} {'DB q':>7} {'DB bytes':>11} {'resp bytes':>12} {'errors':>7}")
    for row in report["results"]:
        print(f"{row['scenario']:<44} {row['requests']:>5} {row['latency_p50_ms']:>9.3f} {row['latency_p95_ms']:>9.3f} {row['db_queries']:>7} {row['db_result_bytes']:>11} {row['response_bytes']:>12} {row['errors']:>7}")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n")

if __name__ == "__main__":
    main_cli()
