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
import threading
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
os.environ["APP_API_KEY"] = "phase2-benchmark-local"
os.environ["DB_USAGE_PATH"] = str(Path(_APP_TMP.name) / "db_usage.json")
os.environ["REDIS_URL"] = ""
os.environ["CACHE_REDIS_URL"] = ""

from fastapi.testclient import TestClient
from core.cache import cache_metrics, db_metrics
from core.intraday.paper_trial import PaperTrialDesk
import api.market as market
import api.paper_trading as paper_trading
import main
from core.workflows.outbox import OutboxDispatcher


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
        return response, (time.perf_counter() - started) * 1000

    def collect(name, operation, n, actual_requests=None):
        reset_metrics()
        samples, errors, response_bytes = [], 0, 0
        for _ in range(n):
            responses = operation()
            for response, latency in responses:
                samples.append(latency)
                errors += response.status_code >= 400
                response_bytes += len(response.content)
        measured_requests = actual_requests if actual_requests is not None else n
        scenarios.append({"scenario": name, "requests": measured_requests, "errors": errors,
          "latency_p50_ms": pct(samples, .50), "latency_p95_ms": pct(samples, .95),
          "response_bytes": response_bytes, "db_queries": int(db_metrics["queries"]),
          "db_result_bytes": int(db_metrics["result_bytes"]),
          "cache": dict(cache_metrics), "provider_calls": calls["provider"]})
        return responses

    try:
        # Decorator-backed real endpoint, with source cache reset between cohorts.
        cache = market._overview_cache
        original_ttl = cache.ttl
        original_memory_ttl = cache._memory.ttl
        cache.ttl = 1
        cache._memory.ttl = 1
        cache.clear()
        collect("cold_cache_fill", lambda: [request()], 1)
        collect("warm_cache_hits", lambda: [request() for _ in range(iterations)], iterations)
        time.sleep(1.05)
        collect("ttl_expiration_refill", lambda: [request()], 1)
        cache.ttl = original_ttl
        cache._memory.ttl = original_memory_ttl

        # No Redis URL is configured; this is the normal Redis-degraded local
        # fallback path, exercised through the production Cache decorator.
        cache.clear()
        collect("degraded_redis_unconfigured_fallback", lambda: [request() for _ in range(iterations)], iterations)

        def concurrent_cohort():
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(2, iterations))) as pool:
                return list(pool.map(lambda _: request(), range(iterations)))
        collect("concurrent_users", concurrent_cohort, 1, actual_requests=iterations)

        with tempfile.TemporaryDirectory(prefix="phase2-paper-bench-") as tmp:
            original_desk = paper_trading.trial_desk
            isolated_desk = PaperTrialDesk(str(Path(tmp) / "paper-trial.json"))
            paper_trading.trial_desk = isolated_desk
            order_payload = {
                "symbol": "BENCH", "side": "BUY", "quantity": 1, "price": 100,
                "idempotency_key": "phase2-benchmark-order-1",
            }

            # Include endpoint latency itself; the side effect is one isolated
            # application-path order with all concurrent retries replayed.
            def timed_paper_cohort():
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(2, iterations))) as pool:
                    def submit_one():
                        started = time.perf_counter()
                        response = client.post(
                            "/api/paper/auto-trial/order", json=order_payload,
                            headers={"X-API-Key": "phase2-benchmark-local"},
                        )
                        return response, (time.perf_counter() - started) * 1000
                    futures = [pool.submit(submit_one) for _ in range(iterations)]
                    return [f.result() for f in futures]
            paper_before = len(isolated_desk.positions)
            try:
                paper_responses = collect("paper_order_endpoint_replay", timed_paper_cohort, 1, actual_requests=iterations)
                paper_after = len(isolated_desk.positions)
                paper_replays = sum(bool(response.json().get("duplicate")) for response, _ in paper_responses)
            finally:
                paper_trading.trial_desk = original_desk

            # Exercise the real outbox worker loop with a fake isolated
            # repository and fake HTTP delivery; no network or production row.
            delivered = []
            claim_lock = threading.Lock()
            class FakeOutbox:
                def claim(self, limit=20):
                    with claim_lock:
                        if delivered:
                            return []
                        delivered.append(("claimed", "local-claim"))
                        return [{"id": "local-event", "event_name": "benchmark.event",
                                 "idempotency_key": "local-event-key", "payload": {"local": True},
                                 "claim_token": "local-claim"}]
                def mark_dispatched(self, event_id, claim_token=None):
                    with claim_lock:
                        delivered.append((event_id, claim_token))
            dispatcher = OutboxDispatcher(FakeOutbox(), event_key="local-fake",
                                          base_url="http://127.0.0.1:1", backoff_base=0)
            import urllib.request
            original_urlopen = urllib.request.urlopen
            class FakeResponse:
                status = 202
                def __enter__(self): return self
                def __exit__(self, *_args): return False
            urllib.request.urlopen = lambda *_args, **_kwargs: FakeResponse()

            def background_cohort():
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(2, iterations))) as pool:
                    def one(_):
                        started = time.perf_counter()
                        worker = threading.Thread(target=dispatcher.dispatch_pending)
                        worker.start()
                        response = client.get("/api/market")
                        worker.join()
                        return response, (time.perf_counter() - started) * 1000
                    return list(pool.map(one, range(iterations)))

            try:
                collect("outbox_worker_plus_endpoint", background_cohort, 1, actual_requests=iterations)
            finally:
                urllib.request.urlopen = original_urlopen
    finally:
        cache.ttl = original_ttl
        cache._memory.ttl = original_memory_ttl
        client.close()
    return {"environment": "local FastAPI TestClient; deterministic provider; Redis local fallback; isolated temp paper/outbox fakes",
            "estimate_warning": "DB bytes are application counters; response bytes are ASGI body sizes; neither represents Neon wire/billing. No Redis server is contacted.",
            "isolated_side_effects": {"paper_order_positions_before": paper_before, "paper_order_positions_after": paper_after,
                "paper_orders_created": max(0, paper_after-paper_before), "paper_order_replays": paper_replays,
                "background_worker_deliveries": sum(item[0] == "local-event" for item in delivered),
                "background_worker_claim": delivered},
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
