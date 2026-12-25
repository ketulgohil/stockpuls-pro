"""Tests for R12 NSE market breadth and sector rotation."""

from core.market_breadth import compute_market_breadth, compute_sector_rotation


def test_market_breadth_counts_denominators_and_stale_exclusion():
    snaps = [
        {"symbol": "A", "return_pct": 1.2, "close": 110.0, "ma": 100.0, "as_of": "2026-12-25"},
        {"symbol": "B", "return_pct": 0.5, "close": 95.0, "ma": 100.0, "as_of": "2026-12-25"},
        {"symbol": "C", "return_pct": 0.0, "close": 100.0, "ma": 100.0, "as_of": "2026-12-25"},
        {"symbol": "D", "return_pct": None, "as_of": "2026-12-25"},               # missing -> unknown
        {"symbol": "E", "return_pct": 2.0, "as_of": "2026-12-24"},                # mismatched date -> unknown
    ]
    res = compute_market_breadth(snaps, expected_as_of="2026-12-25")
    assert res["advances"] == 2
    assert res["declines"] == 0
    assert res["unchanged"] == 1
    assert res["unknown_count"] == 2
    assert res["valid_count"] == 3
    assert res["coverage_ratio"] == round(3 / 5, 4)
    assert res["advance_decline_ratio"] is None  # zero declines -> undefined
    assert res["pct_above_ma"] == round((1 / 3) * 100.0, 2)
    assert res["survivorship_bias_warning"] is not None


def test_sector_rotation_alignment_tie_breaking_and_missing_benchmark():
    no_bench = compute_sector_rotation({"IT": 1.0, "Bank": 2.0}, benchmark_return_pct=None)
    assert no_bench["ranking_available"] is False
    assert no_bench["reason"] == "benchmark_missing"

    ranked = compute_sector_rotation(
        {"IT": 1.5, "Auto": 1.5, "Pharma": -0.5, "Metal": None},
        benchmark_return_pct=0.5,
    )
    assert ranked["ranking_available"] is True
    assert ranked["missing_sectors"] == ["Metal"]
    assert [s["sector"] for s in ranked["sectors"]] == ["Auto", "IT", "Pharma"]
    assert ranked["sectors"][0]["rank"] == 1
    assert ranked["sectors"][0]["relative_strength_pct"] == 1.0
