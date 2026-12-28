import pytest

from core.intraday.risk_engine import validate_risk_checks


@pytest.mark.parametrize(
    "breach",
    [
        "max_capital_utilization_exceeded",
        "instrument_exposure_exceeded:RELIANCE",
        "max_total_drawdown_exceeded",
    ],
)
def test_portfolio_breach_blocks_entry_with_machine_readable_reason(breach):
    result = validate_risk_checks(
        symbol="TCS",
        entry_price=100.0,
        stop_loss=90.0,
        target=120.0,
        quantity=1,
        available_cash=1_000.0,
        initial_capital=1_000.0,
        total_equity=1_000.0,
        today_realized_pnl=0.0,
        open_positions_count=0,
        today_entries_count=0,
        positions=[],
        risk_config={},
        portfolio_breaches=[breach],
    )

    assert result["passed"] is False
    assert result["checks"]["portfolio_limits"]["passed"] is False
    assert "portfolio_limits" in result["failed_checks"]
    assert f"portfolio_limits:{breach}" in result["failed_checks"]
    assert breach in result["rejection_reason"]


def test_invalid_portfolio_breaches_are_not_enforced():
    result = validate_risk_checks(
        symbol="TCS",
        entry_price=100.0,
        stop_loss=90.0,
        target=120.0,
        quantity=1,
        available_cash=1_000.0,
        initial_capital=1_000.0,
        total_equity=1_000.0,
        today_realized_pnl=0.0,
        open_positions_count=0,
        today_entries_count=0,
        positions=[],
        risk_config={},
        portfolio_breaches=["not-a-portfolio-breach"],
    )

    assert result["checks"]["portfolio_limits"]["passed"] is True

