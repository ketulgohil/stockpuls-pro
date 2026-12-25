"""Tests for R08 Quant Lab train-only walk-forward research and stress testing."""

import pytest

from core.intraday.quant_lab import (
    expand_bounded_grid,
    run_cost_stress_test,
    run_walk_forward_research,
)


def _flat_bars(session_date: str, price: float = 100.0):
    bars = {}
    for slot in range(10):
        minutes = 9 * 60 + 15 + slot * 5
        bars[slot] = {
            "timestamp": f"{session_date}T{minutes // 60:02d}:{minutes % 60:02d}:00+05:30",
            "slot": slot,
            "open": price,
            "high": price + 0.5,
            "low": price - 0.5,
            "close": price,
            "volume": 10000,
        }
    return bars


def test_bounded_grid_rejects_oversized_combinations():
    with pytest.raises(ValueError, match="max_combinations"):
        expand_bounded_grid({"a": range(6), "b": range(6)}, max_combinations=25)
    grid = expand_bounded_grid({"a": [1, 2], "b": ["x", "y"]})
    assert len(grid) == 4
    assert grid[0] == {"a": 1, "b": "x"}


def test_walk_forward_research_is_deterministic_disjoint_and_train_only():
    dates = [f"2026-12-{d:02d}" for d in range(1, 11)]
    sessions = {"TEST": {d: _flat_bars(d) for d in dates}}
    seen_calls = []

    def fake_eval(strat, _sess, eval_dates, params):
        seen_calls.append((tuple(eval_dates), params["k"]))
        # Candidate k=2 wins on IS; candidate k=1 would win on OOS.
        # Train-only selection MUST pick k=2 and freeze it for OOS!
        is_train = eval_dates[0] < dates[4]
        pnl = (200.0 if params["k"] == 2 else 100.0) if is_train else (10.0 if params["k"] == 2 else 999.0)
        return {"fills": 3, "net_pnl": pnl, "profit_factor": 2.0}

    r1 = run_walk_forward_research(
        sessions,
        strategies=["orb"],
        param_grid={"k": [1, 2]},
        objective="net_pnl",
        train_sessions=3,
        test_sessions=2,
        embargo_sessions=1,
        step_sessions=3,
        evaluator=fake_eval,
    )
    r2 = run_walk_forward_research(
        sessions,
        strategies=["orb"],
        param_grid={"k": [1, 2]},
        objective="net_pnl",
        train_sessions=3,
        test_sessions=2,
        embargo_sessions=1,
        step_sessions=3,
        evaluator=fake_eval,
    )
    assert r1["run_id"] == r2["run_id"]
    assert r1["auto_approved"] is False
    assert r1["approval_required"] is True
    assert r1["fold_count"] == 2
    fold0 = r1["folds"][0]
    assert fold0["disjoint"] is True
    assert fold0["embargo_sessions"] == 1
    assert fold0["strategies"]["orb"]["selected_params"] == {"k": 2}
    assert fold0["strategies"]["orb"]["out_of_sample_net_pnl"] == 10.0


def test_walk_forward_research_handles_zero_trades_explicitly():
    dates = [f"2026-12-{d:02d}" for d in range(1, 8)]
    sessions = {"TEST": {d: _flat_bars(d) for d in dates}}

    res = run_walk_forward_research(
        sessions,
        strategies=["orb"],
        param_grid={"k": [1]},
        train_sessions=3,
        test_sessions=2,
        embargo_sessions=1,
        evaluator=lambda s, se, d, p: {"fills": 0, "net_pnl": 0.0, "profit_factor": None},
    )
    strat_out = res["folds"][0]["strategies"]["orb"]
    assert strat_out["selected_params"] is None
    assert strat_out["insufficient_sample"] is True
    assert strat_out["out_of_sample_net_pnl"] is None


def test_cost_stress_test_runs_multiple_slippage_scenarios():
    dates = [f"2026-12-{d:02d}" for d in range(1, 5)]
    sessions = {"TEST": {d: _flat_bars(d) for d in dates}}
    stress = run_cost_stress_test(sessions, "orb", dates, multipliers=(1.0, 2.0))
    assert stress["strategy"] == "orb"
    assert len(stress["scenarios"]) == 2
    assert stress["scenarios"][0]["multiplier"] == 1.0
    assert stress["scenarios"][1]["slippage_rate"] == pytest.approx(stress["base_slippage"] * 2.0)
