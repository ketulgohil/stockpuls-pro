"""Quant Lab walk-forward research & cost-sensitivity stress testing.

Reuses ``core.intraday.replay`` directly (no duplicate simulation engine).
 Guarantees:
- Parameter selection is strictly in-sample (IS) per fold.
- Out-of-sample (OOS) evaluation runs on disjoint unseen sessions after an embargo gap.
- Bounded grid sizes prevent runaway local research jobs.
- Identical inputs produce deterministic ``run_id`` and results.
- Research runs NEVER auto-approve strategies for execution.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from core.intraday.replay import (
    SLIPPAGE_RATE,
    STARTING_CAPITAL,
    _clean,
    _run_strategy,
)

MAX_GRID_COMBINATIONS = 25
MAX_SESSIONS = 120
VALID_OBJECTIVES = ("net_pnl", "expectancy", "profit_factor", "return_on_drawdown")


def _compute_run_id(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _score_report(report: Dict[str, Any], objective: str) -> Optional[float]:
    """Compute a comparable IS objective score; returns None when sample is empty."""
    fills = int(report.get("fills") or report.get("trades") or 0)
    net_pnl = float(report.get("net_pnl") or 0.0)
    if fills <= 0:
        return None
    if objective == "net_pnl":
        return net_pnl
    if objective == "expectancy":
        return net_pnl / fills
    if objective == "profit_factor":
        pf = report.get("profit_factor")
        if pf is None:
            return None
        return float(pf)
    if objective == "return_on_drawdown":
        dd = float(report.get("max_drawdown") or 0.0)
        return net_pnl / dd if dd > 0 else net_pnl
    raise ValueError(f"Unsupported objective: {objective}")


def expand_bounded_grid(
    param_grid: Optional[Dict[str, Sequence[Any]]] = None,
    *,
    max_combinations: int = MAX_GRID_COMBINATIONS,
) -> List[Dict[str, Any]]:
    """Expand a parameter grid into sorted deterministic combinations within bounds."""
    if not param_grid:
        return [{}]
    keys = sorted(param_grid.keys())
    values = [list(param_grid[k]) for k in keys]
    total = 1
    for v in values:
        if not v:
            raise ValueError("param_grid values must be non-empty")
        total *= len(v)
        if total > max_combinations:
            raise ValueError(f"param_grid exceeds max_combinations={max_combinations}")
    combos = [dict(zip(keys, combo)) for combo in itertools.product(*values)]
    return combos


def run_walk_forward_research(
    sessions: Dict[str, Dict[str, Any]],
    *,
    strategies: Sequence[str],
    param_grid: Optional[Dict[str, Sequence[Any]]] = None,
    objective: str = "net_pnl",
    train_sessions: int = 5,
    test_sessions: int = 2,
    embargo_sessions: int = 1,
    step_sessions: Optional[int] = None,
    starting_capital: float = STARTING_CAPITAL,
    slippage: float = SLIPPAGE_RATE,
    min_is_trades: int = 1,
    max_grid_combinations: int = MAX_GRID_COMBINATIONS,
    evaluator: Optional[Callable[[str, Dict[str, Any], List[str], Dict[str, Any]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run train-only walk-forward parameter selection with frozen OOS evaluation.

    The default ``evaluator`` delegates directly to ``core.intraday.replay._run_strategy``.
    A custom ``evaluator(strategy, sessions, dates, params)`` may be supplied for
    parameterized research or isolated unit tests.
    """
    if objective not in VALID_OBJECTIVES:
        raise ValueError(f"objective must be one of {VALID_OBJECTIVES}")
    if train_sessions < 1 or test_sessions < 1 or embargo_sessions < 0:
        raise ValueError("invalid walk-forward window sizes")
    if min_is_trades < 1:
        raise ValueError("min_is_trades must be >= 1")
    step = int(step_sessions) if step_sessions is not None else int(test_sessions)
    if step < 1:
        raise ValueError("step_sessions must be >= 1")
    selected_strategies = [str(s) for s in strategies]
    if not selected_strategies:
        raise ValueError("at least one strategy is required")

    grid = expand_bounded_grid(param_grid, max_combinations=max_grid_combinations)
    sessions_clean = {_clean(sym): val for sym, val in sessions.items()}
    dates = sorted({d for sym in sessions_clean for d in sessions_clean[sym]})
    if len(dates) > MAX_SESSIONS:
        raise ValueError(f"date window exceeds MAX_SESSIONS={MAX_SESSIONS}")

    def _default_eval(strat: str, sess: Dict[str, Any], eval_dates: List[str], params: Dict[str, Any]) -> Dict[str, Any]:
        slip = float(params.get("slippage", slippage))
        cap = float(params.get("starting_capital", starting_capital))
        return _run_strategy(strat, sess, {}, eval_dates, cap, slip)

    eval_fn = evaluator or _default_eval

    min_needed = train_sessions + embargo_sessions + test_sessions
    folds: List[Dict[str, Any]] = []
    start = 0
    while start + min_needed <= len(dates):
        train_end = start + train_sessions
        test_start = train_end + embargo_sessions
        test_end = test_start + test_sessions
        train_dates = dates[start:train_end]
        test_dates = dates[test_start:test_end]

        strategy_results: Dict[str, Any] = {}
        for strat in selected_strategies:
            # Train-only selection: OOS dates are NEVER passed during selection.
            best_params: Optional[Dict[str, Any]] = None
            best_score: Optional[float] = None
            best_is_report: Optional[Dict[str, Any]] = None
            candidates: List[Dict[str, Any]] = []

            for params in grid:
                is_rep = eval_fn(strat, sessions_clean, train_dates, params)
                is_fills = int(is_rep.get("fills") or is_rep.get("trades") or 0)
                score = _score_report(is_rep, objective) if is_fills >= min_is_trades else None
                candidates.append({
                    "params": params,
                    "is_fills": is_fills,
                    "is_net_pnl": float(is_rep.get("net_pnl") or 0.0),
                    "is_score": score,
                })
                if score is not None and (best_score is None or score > best_score):
                    best_score = score
                    best_params = params
                    best_is_report = is_rep

            # Evaluate frozen winning parameters strictly on unseen OOS window.
            if best_params is None:
                strategy_results[strat] = {
                    "selected_params": None,
                    "in_sample_score": None,
                    "insufficient_sample": True,
                    "out_of_sample_net_pnl": None,
                    "out_of_sample_fills": 0,
                    "candidate_count": len(candidates),
                    "candidates": candidates,
                }
            else:
                oos_rep = eval_fn(strat, sessions_clean, test_dates, best_params)
                oos_fills = int(oos_rep.get("fills") or oos_rep.get("trades") or 0)
                strategy_results[strat] = {
                    "selected_params": best_params,
                    "in_sample_score": best_score,
                    "in_sample_net_pnl": float(best_is_report.get("net_pnl") or 0.0) if best_is_report else 0.0,
                    "insufficient_sample": oos_fills == 0,
                    "out_of_sample_net_pnl": float(oos_rep.get("net_pnl") or 0.0),
                    "out_of_sample_fills": oos_fills,
                    "profit_factor": oos_rep.get("profit_factor"),
                    "candidate_count": len(candidates),
                    "candidates": candidates,
                }

        folds.append({
            "fold_index": len(folds),
            "in_sample_sessions": train_dates,
            "out_of_sample_sessions": test_dates,
            "embargo_sessions": embargo_sessions,
            "disjoint": test_dates[0] > train_dates[-1],
            "strategies": strategy_results,
        })
        start += step

    run_id = _compute_run_id({
        "strategies": selected_strategies,
        "param_grid": grid,
        "objective": objective,
        "train_sessions": train_sessions,
        "test_sessions": test_sessions,
        "embargo_sessions": embargo_sessions,
        "step_sessions": step,
        "dates": dates,
        "starting_capital": float(starting_capital),
        "slippage": float(slippage),
    })

    return {
        "run_id": run_id,
        "objective": objective,
        "fold_count": len(folds),
        "grid_size": len(grid),
        "train_sessions": train_sessions,
        "test_sessions": test_sessions,
        "embargo_sessions": embargo_sessions,
        "step_sessions": step,
        "folds": folds,
        "auto_approved": False,
        "approval_required": True,
        "methodology": (
            "Train-only bounded grid walk-forward with embargo separation and frozen "
            "per-fold parameters evaluated on unseen out-of-sample sessions. "
            "Research results never auto-approve strategies and do not guarantee future returns."
        ),
    }


def run_cost_stress_test(
    sessions: Dict[str, Dict[str, Any]],
    strategy: str,
    dates: Sequence[str],
    *,
    base_slippage: float = SLIPPAGE_RATE,
    multipliers: Sequence[float] = (1.0, 1.5, 2.0),
    starting_capital: float = STARTING_CAPITAL,
) -> Dict[str, Any]:
    """Run deterministic slippage stress scenarios over the exact same replay engine."""
    sessions_clean = {_clean(sym): val for sym, val in sessions.items()}
    eval_dates = list(dates)
    scenarios: List[Dict[str, Any]] = []
    baseline_net: Optional[float] = None
    for mult in multipliers:
        m = float(mult)
        if m < 0:
            raise ValueError("stress multiplier must be >= 0")
        slip = float(base_slippage) * m
        rep = _run_strategy(strategy, sessions_clean, {}, eval_dates, float(starting_capital), slip)
        net = float(rep.get("net_pnl") or 0.0)
        if m == 1.0 or baseline_net is None:
            baseline_net = net
        scenarios.append({
            "multiplier": m,
            "slippage_rate": slip,
            "fills": int(rep.get("fills") or 0),
            "net_pnl": round(net, 2),
            "delta_vs_baseline": round(net - baseline_net, 2),
        })
    return {
        "strategy": strategy,
        "base_slippage": float(base_slippage),
        "scenarios": scenarios,
    }
