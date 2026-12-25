"""Contract tests for the shared execution policy."""

from datetime import datetime, timedelta, timezone

import pytest

from core.execution_policy import (
    ExecutionPolicyError,
    calculate_execution_size,
    calculate_fill_price,
    calculate_transaction_costs,
    validate_quote,
)


NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)


def _quote(**overrides):
    quote = {
        "symbol": "RELIANCE",
        "last_trade_time": (NOW - timedelta(seconds=10)).isoformat(),
        "last_price": 2500.0,
        "bid": 2499.5,
        "ask": 2500.5,
        "volume": 1_000,
    }
    quote.update(overrides)
    return quote


def test_fresh_valid_quote_is_normalized_and_accepted():
    result = validate_quote(_quote(), NOW, max_age_seconds=30)

    assert result["symbol"] == "RELIANCE"
    assert result["last_price"] == 2500.0
    assert result["bid"] == 2499.5
    assert result["ask"] == 2500.5
    assert result["volume"] == 1_000
    assert 9.9 <= result["age_seconds"] <= 10.1


@pytest.mark.parametrize(
    "overrides",
    [
        {"last_trade_time": (NOW - timedelta(seconds=31)).isoformat()},
        {"last_trade_time": (NOW + timedelta(seconds=1)).isoformat()},
        {"last_trade_time": "not-a-timestamp"},
        {"last_price": float("nan")},
        {"volume": -1},
        {"volume": 0},
        {"bid": 2501.0, "ask": 2500.5},
    ],
)
def test_invalid_quotes_are_rejected_consistently(overrides):
    with pytest.raises(ExecutionPolicyError):
        validate_quote(_quote(**overrides), NOW, max_age_seconds=30)


def test_adverse_slippage_increases_buy_and_decreases_sell():
    assert calculate_fill_price(100.0, "BUY", 50) == pytest.approx(100.5)
    assert calculate_fill_price(100.0, "SELL", 50) == pytest.approx(99.5)


def test_transaction_costs_are_deterministic_and_include_fee_and_slippage():
    first = calculate_transaction_costs(100.0, 110.0, 10, fee_bps=10, slippage_bps=50)
    second = calculate_transaction_costs(100.0, 110.0, 10, fee_bps=10, slippage_bps=50)

    assert first == second
    assert first["entry_fill_price"] == pytest.approx(100.5)
    assert first["exit_fill_price"] == pytest.approx(109.45)
    assert first["fee"] == pytest.approx((100.5 + 109.45) * 10 * 0.001)
    assert first["slippage"] == pytest.approx((0.5 + 0.55) * 10)
    assert first["total_cost"] == pytest.approx(first["fee"] + first["slippage"])


def test_execution_size_respects_cash_exposure_utilization_and_risk_budget():
    result = calculate_execution_size(
        available_cash=10_000.0,
        total_capital=100_000.0,
        entry_price=100.0,
        stop_loss=90.0,
        risk_config={
            "risk_per_trade_pct": 10.0,
            "max_exposure_per_instrument_pct": 3.0,
            "max_capital_utilization_pct": 20.0,
            "fee_bps": 10.0,
            "slippage_bps": 50.0,
        },
        current_invested=15_000.0,
    )

    assert result["quantity"] > 0
    assert result["quantity"] * 100.0 <= 3_000.0  # exposure cap
    assert result["quantity"] * 100.0 <= 5_000.0  # remaining utilization cap
    assert result["quantity"] * 100.0 <= 10_000.0
    assert result["quantity"] * 10.0 + result["estimated_cost"] <= result["risk_budget"]


def test_fractional_lot_size_is_rejected():
    with pytest.raises(ExecutionPolicyError, match="lot_size"):
        calculate_execution_size(
            available_cash=10_000.0,
            total_capital=100_000.0,
            entry_price=100.0,
            stop_loss=90.0,
            risk_config={"lot_size": 1.5},
        )


def test_invalid_execution_inputs_raise_policy_error():
    with pytest.raises(ExecutionPolicyError):
        calculate_fill_price(0, "BUY", 5)

    with pytest.raises(ExecutionPolicyError):
        calculate_transaction_costs(100, 110, 0, fee_bps=5, slippage_bps=5)

