"""Pure, shared quote, fill, cost, and execution-sizing policy.

This module is deliberately free of storage and network concerns.  Engines
should validate their server quote at the execution boundary and use the
returned values for all simulated execution math.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Mapping

from core.intraday.risk_engine import calculate_position_size
from core.trader_core.calendar import parse_ist_timestamp


class ExecutionPolicyError(ValueError):
    """Raised when quote or execution inputs violate the shared contract."""


DEFAULT_FEE_BPS = 0.0
DEFAULT_SLIPPAGE_BPS = 0.0


def _finite_number(value: Any, name: str, *, positive: bool = False, non_negative: bool = False) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ExecutionPolicyError(f"invalid_{name}") from exc
    if not math.isfinite(number):
        raise ExecutionPolicyError(f"non_finite_{name}")
    if positive and number <= 0:
        raise ExecutionPolicyError(f"non_positive_{name}")
    if non_negative and number < 0:
        raise ExecutionPolicyError(f"negative_{name}")
    return number


def _quote_timestamp(value: Any) -> datetime:
    try:
        return parse_ist_timestamp(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ExecutionPolicyError("invalid_quote_timestamp") from exc


def validate_quote(quote: Mapping[str, Any], now: datetime, max_age_seconds: float) -> dict[str, Any]:
    """Validate and normalize a server quote against an execution timestamp."""
    if not isinstance(quote, Mapping):
        raise ExecutionPolicyError("invalid_quote")
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ExecutionPolicyError("invalid_now")
    max_age = _finite_number(max_age_seconds, "max_age_seconds", non_negative=True)
    timestamp_value = quote.get("last_trade_time", quote.get("provider_timestamp", quote.get("timestamp")))
    if timestamp_value is None:
        raise ExecutionPolicyError("missing_quote_timestamp")
    timestamp = _quote_timestamp(timestamp_value)
    now_aware = now.astimezone(timestamp.tzinfo)
    age = (now_aware - timestamp).total_seconds()
    if age < 0:
        raise ExecutionPolicyError("future_quote")
    if age > max_age:
        raise ExecutionPolicyError("stale_quote")

    symbol = quote.get("symbol")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ExecutionPolicyError("invalid_symbol")
    last_price = _finite_number(quote.get("last_price"), "last_price", positive=True)
    bid = _finite_number(quote.get("bid"), "bid", positive=True)
    ask = _finite_number(quote.get("ask"), "ask", positive=True)
    volume = _finite_number(quote.get("volume"), "volume", positive=True)
    if ask < bid:
        raise ExecutionPolicyError("crossed_quote")
    return {
        "symbol": symbol.strip(),
        "timestamp": timestamp.isoformat(),
        "last_price": last_price,
        "bid": bid,
        "ask": ask,
        "volume": volume,
        "age_seconds": age,
    }


def calculate_fill_price(reference_price: float, side: str, slippage_bps: float) -> float:
    """Return the adverse simulated fill: higher for buys, lower for sells."""
    reference = _finite_number(reference_price, "reference_price", positive=True)
    slip = _finite_number(slippage_bps, "slippage_bps", non_negative=True)
    normalized_side = str(side).upper()
    if normalized_side not in {"BUY", "SELL"}:
        raise ExecutionPolicyError("invalid_side")
    multiplier = 1.0 + slip / 10_000.0 if normalized_side == "BUY" else 1.0 - slip / 10_000.0
    if multiplier <= 0:
        raise ExecutionPolicyError("invalid_slippage")
    return reference * multiplier


def calculate_transaction_costs(
    entry_price: float,
    exit_price: float,
    quantity: float,
    fee_bps: float,
    slippage_bps: float,
) -> dict[str, float]:
    """Calculate round-trip fees and adverse slippage from reference prices."""
    entry = _finite_number(entry_price, "entry_price", positive=True)
    exit_ = _finite_number(exit_price, "exit_price", positive=True)
    qty = _finite_number(quantity, "quantity", positive=True)
    fee = _finite_number(fee_bps, "fee_bps", non_negative=True)
    slip = _finite_number(slippage_bps, "slippage_bps", non_negative=True)
    entry_fill = calculate_fill_price(entry, "BUY", slip)
    exit_fill = calculate_fill_price(exit_, "SELL", slip)
    fee_cost = (entry_fill + exit_fill) * qty * fee / 10_000.0
    slippage_cost = ((entry_fill - entry) + (exit_ - exit_fill)) * qty
    return {
        "entry_fill_price": entry_fill,
        "exit_fill_price": exit_fill,
        "fee": fee_cost,
        "slippage": slippage_cost,
        "total_cost": fee_cost + slippage_cost,
    }


def calculate_execution_size(
    available_cash: float,
    total_capital: float,
    entry_price: float,
    stop_loss: float,
    risk_config: Mapping[str, Any],
    current_invested: float = 0.0,
) -> dict[str, Any]:
    """Size a position using shared risk, exposure, utilization, and costs."""
    if not isinstance(risk_config, Mapping):
        raise ExecutionPolicyError("invalid_risk_config")
    cash = _finite_number(available_cash, "available_cash", positive=True)
    capital = _finite_number(total_capital, "total_capital", positive=True)
    entry = _finite_number(entry_price, "entry_price", positive=True)
    stop = _finite_number(stop_loss, "stop_loss", positive=True)
    invested = _finite_number(current_invested, "current_invested", non_negative=True)

    def config_number(name: str, fallback: float, *, non_negative: bool = True) -> float:
        return _finite_number(risk_config.get(name, fallback), name, non_negative=non_negative)

    risk_pct = config_number("risk_per_trade_pct", 1.0)
    exposure_pct = config_number(
        "max_exposure_per_instrument_pct",
        risk_config.get("max_exposure_pct", 15.0),
    )
    utilization_pct = config_number(
        "max_capital_utilization_pct",
        risk_config.get("max_utilization_pct", 80.0),
    )
    fee_bps = config_number("fee_bps", DEFAULT_FEE_BPS)
    slippage_bps = config_number(
        "slippage_bps",
        float(risk_config.get("slippage_rate", DEFAULT_SLIPPAGE_BPS / 10_000.0)) * 10_000.0,
    )
    raw_lot_size = risk_config.get("lot_size", 1)
    lot_size_number = _finite_number(raw_lot_size, "lot_size", positive=True)
    if isinstance(raw_lot_size, bool) or not lot_size_number.is_integer():
        raise ExecutionPolicyError("invalid_lot_size")
    lot_size = int(lot_size_number)
    if lot_size < 1:
        raise ExecutionPolicyError("invalid_lot_size")

    def cost_fn(entry_reference: float, stop_reference: float, quantity: int) -> float:
        return calculate_transaction_costs(
            entry_reference, stop_reference, quantity, fee_bps, slippage_bps
        )["total_cost"]

    result = calculate_position_size(
        available_cash=cash,
        total_capital=capital,
        entry_price=entry,
        stop_loss=stop,
        risk_per_trade_pct=risk_pct,
        max_exposure_pct=exposure_pct,
        max_utilization_pct=utilization_pct,
        current_invested=invested,
        lot_size=lot_size,
        cost_fn=cost_fn,
    )
    quantity = int(result["quantity"])
    result["estimated_cost"] = cost_fn(entry, stop, quantity) if quantity else 0.0
    result["fee_bps"] = fee_bps
    result["slippage_bps"] = slippage_bps
    return result

