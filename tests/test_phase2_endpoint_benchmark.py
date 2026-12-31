import json
import subprocess
import sys
from pathlib import Path


def test_real_endpoint_benchmark_smoke_emits_all_scenarios(tmp_path):
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / "report.json"
    result = subprocess.run(
        [
            sys.executable,
            str(root / "tests/benchmarks/bench_app_endpoints_phase2.py"),
            "--iterations",
            "1",
            "--json-out",
            str(output),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    scenarios = {row["scenario"] for row in report["results"]}
    assert scenarios == {
        "cold_cache_fill",
        "warm_cache_hits",
        "ttl_expiration_refill",
        "degraded_redis_unconfigured_fallback",
        "concurrent_users",
        "paper_order_endpoint_replay",
        "outbox_worker_plus_endpoint",
    }
    assert all(row["errors"] == 0 for row in report["results"])
    by_name = {row["scenario"]: row for row in report["results"]}
    assert by_name["cold_cache_fill"]["cache"]["misses"] >= 1
    assert by_name["warm_cache_hits"]["cache"]["hits"] >= 1
    assert by_name["ttl_expiration_refill"]["cache"]["misses"] >= 1
    assert by_name["ttl_expiration_refill"]["provider_calls"] > by_name["warm_cache_hits"]["provider_calls"]
    assert by_name["paper_order_endpoint_replay"]["requests"] == 1
    side_effects = report["isolated_side_effects"]
    assert side_effects["paper_orders_created"] == 1
    assert side_effects["paper_order_replays"] == 0
    assert side_effects["background_worker_deliveries"] == 1


def test_real_endpoint_benchmark_smoke_checks_concurrent_order_replay(tmp_path):
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / "report.json"
    result = subprocess.run(
        [sys.executable, str(root / "tests/benchmarks/bench_app_endpoints_phase2.py"),
         "--iterations", "3", "--json-out", str(output)],
        cwd=root, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    paper = next(row for row in report["results"] if row["scenario"] == "paper_order_endpoint_replay")
    assert paper["requests"] == 3
    assert paper["errors"] == 0
    assert paper["latency_p50_ms"] > 0
    assert paper["latency_p95_ms"] >= paper["latency_p50_ms"]
    assert report["isolated_side_effects"]["paper_orders_created"] == 1
    assert report["isolated_side_effects"]["paper_order_replays"] == 2
