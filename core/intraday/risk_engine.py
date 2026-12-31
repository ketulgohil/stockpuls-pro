"""Automated risk management, dynamic position sizing, slippage simulation, and kill switch."""

from __future__ import annotations

import copy
import math
from typing import Any, Callable, Dict, List, Optional

DEFAULT_RISK_CONFIG: Dict[str, Any] = {
    "risk_per_trade_pct": 1.0,
    "max_daily_loss_pct": 3.0,
    "max_total_drawdown_pct": 10.0,
    "max_open_positions": 0,  # 0 = unlimited (gated by available capital)
    "max_trades_per_day": 0,  # 0 = unlimited (gated by available capital)
    "max_exposure_per_instrument_pct": 15.0,
    "max_capital_utilization_pct": 80.0,
    "max_consecutive_losses": 3,
    "min_risk_reward": 1.5,
    "min_stop_pct": 0.0025,
    "min_target_cost_multiple": 2.5,
    "slippage_rate": 0.0005,
    "cooldown_minutes": 15,
    "kill_switch_close_existing": False,
}


def default_risk_config() -> Dict[str, Any]:
    return copy.deepcopy(DEFAULT_RISK_CONFIG)


def apply_slippage(price: float, side: str = "BUY", slippage_rate: float = 0.0005) -> float:
    """Apply realistic slippage against the trader (higher on BUY, lower on SELL)."""
    if price <= 0 or slippage_rate <= 0:
        return round(price, 4)
    rate = float(slippage_rate)
    adjusted = price * (1.0 + rate) if side.upper() == "BUY" else price * (1.0 - rate)
    return round(adjusted, 4)


def validate_order_inputs(*, entry_price: float, stop_loss: float, target: float, quantity: int, estimated_costs: float = 0.0) -> Optional[str]:
    """Validate finite, positive order inputs before sizing or execution."""
    for name, val in (
        ("entry_price", entry_price),
        ("stop_loss", stop_loss),
        ("target", target),
        ("estimated_costs", estimated_costs),
    ):
        try:
            fval = float(val)
        except (TypeError, ValueError):
            return f"invalid_{name}"
        if not math.isfinite(fval):
            return f"non_finite_{name}"
    if float(entry_price) <= 0 or float(stop_loss) <= 0 or float(target) <= 0:
        return "non_positive_price"
    if float(estimated_costs) < 0:
        return "negative_costs"
    if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(float(quantity)) or int(quantity) <= 0:
        return "invalid_quantity"
    return None


def calculate_position_size(
    *,
    available_cash: float,
    total_capital: float,
    entry_price: float,
    stop_loss: float,
    risk_per_trade_pct: float = 1.0,
    max_exposure_pct: float = 15.0,
    max_utilization_pct: float = 80.0,
    current_invested: float = 0.0,
    lot_size: int = 1,
    cost_fn: Optional[Callable[[float, float, int], float]] = None,
) -> Dict[str, Any]:
    """Calculate dynamic risk-based position size respecting capital, exposure, and costs."""
    if (
        not all(math.isfinite(float(x)) for x in (entry_price, stop_loss, available_cash, total_capital, risk_per_trade_pct, max_exposure_pct, max_utilization_pct, current_invested))
        or entry_price <= 0
        or available_cash <= 0
        or total_capital <= 0
    ):
        return {"quantity": 0, "reason": "invalid_capital_or_price", "risk_budget": 0.0, "risk_per_share": 0.0}

    risk_per_share = abs(entry_price - stop_loss)
    if risk_per_share <= 0:
        return {"quantity": 0, "reason": "invalid_stop_distance", "risk_budget": 0.0, "risk_per_share": 0.0}

    risk_budget = total_capital * (float(risk_per_trade_pct) / 100.0)
    qty_by_risk = int(risk_budget / risk_per_share)

    cap_by_exposure = total_capital * (float(max_exposure_pct) / 100.0)
    qty_by_exposure = int(cap_by_exposure / entry_price)

    max_total_invested = total_capital * (float(max_utilization_pct) / 100.0)
    remaining_util = max(0.0, max_total_invested - current_invested)
    qty_by_util = int(remaining_util / entry_price)

    qty_by_cash = int(available_cash / entry_price)

    raw_qty = min(qty_by_risk, qty_by_exposure, qty_by_util, qty_by_cash)
    if lot_size > 1:
        raw_qty = (raw_qty // lot_size) * lot_size

    # Strict risk budget enforcement inclusive of estimated round-trip costs (no tolerance overrun).
    if raw_qty > 0 and cost_fn is not None:
        while raw_qty > 0:
            est_cost = float(cost_fn(entry_price, stop_loss, raw_qty))
            if raw_qty * entry_price + est_cost <= available_cash and (
                raw_qty * risk_per_share + est_cost <= risk_budget
            ):
                break
            raw_qty -= lot_size if lot_size > 1 else 1

    reason = None
    if raw_qty <= 0:
        if qty_by_risk <= 0:
            reason = "risk_budget_too_small"
        elif qty_by_util <= 0:
            reason = "max_capital_utilization"
        elif qty_by_cash <= 0:
            reason = "insufficient_cash"
        else:
            reason = "budget"

    return {
        "quantity": max(0, int(raw_qty)),
        "reason": reason,
        "risk_budget": round(risk_budget, 2),
        "risk_per_share": round(risk_per_share, 4),
        "qty_by_risk": qty_by_risk,
        "qty_by_exposure": qty_by_exposure,
        "qty_by_util": qty_by_util,
        "qty_by_cash": qty_by_cash,
    }


def _consecutive_losses(positions: List[Dict[str, Any]]) -> int:
    closed = [p for p in positions if p.get("status") == "CLOSED"]
    closed.sort(key=lambda p: str(p.get("closed_at") or ""))
    streak = 0
    for pos in reversed(closed):
        if float(pos.get("realized_pnl") or 0.0) < 0:
            streak += 1
        else:
            break
    return streak


def validate_risk_checks(
    *,
    symbol: str,
    entry_price: float,
    stop_loss: float,
    target: float,
    quantity: int,
    available_cash: float,
    initial_capital: float,
    total_equity: float,
    today_realized_pnl: float,
    open_positions_count: int,
    today_entries_count: int,
    positions: List[Dict[str, Any]],
    risk_config: Dict[str, Any],
    kill_switch_active: bool = False,
    estimated_costs: float = 0.0,
    portfolio_breaches: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Run all mandatory portfolio-level risk checks and return an explainable checklist."""
    cfg = {**DEFAULT_RISK_CONFIG, **(risk_config or {})}
    checks: Dict[str, Dict[str, Any]] = {}
    trigger_kill = False

    def _rec(name: str, ok: bool, detail: str):
        checks[name] = {"passed": bool(ok), "detail": detail}

    input_err = validate_order_inputs(
        entry_price=entry_price,
        stop_loss=stop_loss,
        target=target,
        quantity=quantity,
        estimated_costs=estimated_costs,
    )
    _rec("valid_order_inputs", input_err is None, "Order inputs finite and positive" if input_err is None else f"Invalid order input: {input_err}")
    if input_err is not None:
        return {
            "passed": False,
            "checks": checks,
            "failed_checks": ["valid_order_inputs"],
            "rejection_reason": input_err,
            "kill_switch_triggered": False,
            "explanation": f"Blocked by invalid order inputs: {input_err}",
        }

    _rec("kill_switch", not kill_switch_active, "Kill switch inactive" if not kill_switch_active else "Kill switch active")

    # Daily loss limit
    max_daily_loss = initial_capital * (float(cfg["max_daily_loss_pct"]) / 100.0)
    daily_ok = (-today_realized_pnl) < max_daily_loss if max_daily_loss > 0 else True
    _rec("daily_loss_limit", daily_ok, f"Today P&L {today_realized_pnl:.2f} vs limit -{max_daily_loss:.2f}")
    if not daily_ok:
        trigger_kill = True

    # Total drawdown limit
    dd_pct = max(0.0, (initial_capital - total_equity) / initial_capital * 100.0) if initial_capital > 0 else 0.0
    dd_ok = dd_pct < float(cfg["max_total_drawdown_pct"])
    _rec("max_drawdown", dd_ok, f"Drawdown {dd_pct:.2f}% < {cfg['max_total_drawdown_pct']}%")
    if not dd_ok:
        trigger_kill = True

    # Consecutive losing trades
    streak = _consecutive_losses(positions)
    streak_ok = streak < int(cfg["max_consecutive_losses"])
    _rec("consecutive_losses", streak_ok, f"Losing streak {streak} < {cfg['max_consecutive_losses']}")

    # Open positions and daily trade count (0 or negative = unlimited, gated by capital)
    max_open = int(cfg.get("max_open_positions") or 0)
    _rec("open_positions", max_open <= 0 or open_positions_count < max_open,
         f"{open_positions_count} open (unlimited)" if max_open <= 0 else f"{open_positions_count} open < {max_open}")
    max_daily = int(cfg.get("max_trades_per_day") or 0)
    _rec("daily_trade_limit", max_daily <= 0 or today_entries_count < max_daily,
         f"{today_entries_count} today (unlimited)" if max_daily <= 0 else f"{today_entries_count} today < {max_daily}")

    # Capital check
    cost_needed = entry_price * quantity + estimated_costs
    _rec("available_capital", quantity > 0 and available_cash >= cost_needed,
         f"Need {cost_needed:.2f}, have {available_cash:.2f}")

    # Stop distance & R:R
    stop_dist = abs(entry_price - stop_loss)
    reward_dist = abs(target - entry_price)
    rr = (reward_dist / stop_dist) if stop_dist > 0 else 0.0
    min_rr = float(cfg["min_risk_reward"])
    _rec("risk_reward", rr >= min_rr, f"R:R {rr:.2f} >= {min_rr:.2f}")

    stop_pct = (stop_dist / entry_price) if entry_price > 0 else 0.0
    min_stop = float(cfg["min_stop_pct"])
    _rec("min_stop_distance", stop_pct >= min_stop, f"Stop {stop_pct*100:.2f}% >= {min_stop*100:.2f}%")

    # Reward vs estimated transaction costs
    cost_mult = float(cfg["min_target_cost_multiple"])
    gross_target = reward_dist * max(quantity, 0)
    cost_ok = estimated_costs <= 0 or gross_target >= cost_mult * estimated_costs
    _rec("reward_vs_costs", cost_ok,
         f"Gross target {gross_target:.2f} vs {cost_mult}x costs {cost_mult*estimated_costs:.2f}")

    validated_breaches = _validated_portfolio_breaches(portfolio_breaches)
    _rec(
        "portfolio_limits",
        not validated_breaches,
        "Portfolio limits passed" if not validated_breaches
        else "Portfolio limit breaches: " + ", ".join(validated_breaches),
    )

    failed = [name for name, res in checks.items() if not res["passed"]]
    if validated_breaches:
        failed.extend(f"portfolio_limits:{code}" for code in validated_breaches)
    passed = len(failed) == 0
    if validated_breaches and "portfolio_limits" in failed:
        rejection_reason = "portfolio_limits:" + ",".join(validated_breaches)
    else:
        rejection_reason = failed[0] if failed else None
    return {
        "passed": passed,
        "checks": checks,
        "failed_checks": failed,
        "rejection_reason": rejection_reason,
        "kill_switch_triggered": trigger_kill,
        "explanation": "All risk checks passed" if passed else f"Blocked by risk checks: {', '.join(failed)}",
    }


def _validated_portfolio_breaches(breaches: Optional[List[str]]) -> List[str]:
    """Keep only breach codes emitted by the server-owned portfolio summary."""
    if not isinstance(breaches, list):
        return []
    valid = []
    for breach in breaches:
        if not isinstance(breach, str):
            continue
        if breach in {"max_capital_utilization_exceeded", "max_total_drawdown_exceeded"}:
            valid.append(breach)
        elif breach.startswith("instrument_exposure_exceeded:") and breach.split(":", 1)[1].strip():
            valid.append(breach)
    return list(dict.fromkeys(valid))
