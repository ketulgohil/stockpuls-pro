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
        "expired_simulated_clear_and_refill",
        "degraded_redis_unconfigured_fallback",
        "concurrent_users",
        "active_paper_trading_plus_endpoint",
        "background_usage_flush_plus_endpoint",
    }
    assert all(row["errors"] == 0 for row in report["results"])
