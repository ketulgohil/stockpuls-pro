"""Tests for R11 Portfolio Risk Intelligence."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.intraday.portfolio_risk import (
    compute_pairwise_correlation,
    compute_portfolio_risk_summary,
)


def test_portfolio_risk_reconciles_exposure_stops_missing_marks_and_sectors():
    positions = [
        {
            "symbol": "RELIANCE",
            "status": "OPEN",
            "direction": "LONG",
            "quantity": 10,
            "entry_price": 100.0,
            "current_price": 110.0,
            "stop_loss": 95.0,
        },
        {
            "symbol": "TCS",
            "status": "OPEN",
            "direction": "LONG",
            "quantity": 5,
            "entry_price": 200.0,
            "current_price": None,  # missing mark
            "stop_loss": None,      # missing stop
        },
    ]
    res = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=5_000.0,
        initial_capital=10_000.0,
        positions=positions,
        risk_config={"max_exposure_per_instrument_pct": 15.0, "max_capital_utilization_pct": 80.0},
        sector_map={"RELIANCE": "Energy"},
    )
    # Gross exposure = 10*110 + 5*200 = 2100; equity = 5000 + 2100 = 7100
    assert res["gross_exposure"] == 2100.0
    assert res["total_equity"] == 7100.0
    assert res["planned_stop_risk"] == 50.0  # 10*(100-95)
    assert "NOT guaranteed" in res["planned_stop_note"]
    assert res["missing_marks"] == ["TCS"]
    assert res["missing_stops"] == ["TCS"]
    assert res["unknown_sector_symbols"] == ["TCS"]
    assert res["sector_exposure"] == {"Energy": 1100.0, "UNKNOWN": 1000.0}
    assert "instrument_exposure_exceeded:RELIANCE" in res["limit_breaches"]
    assert res["drawdown_amount"] == 2900.0


def test_pairwise_correlation_handles_constant_and_insufficient_series():
    assert compute_pairwise_correlation([0.01] * 5, [0.02] * 5, min_observations=10) is None
    assert compute_pairwise_correlation([0.0] * 12, [0.01 * i for i in range(12)]) is None
    corr = compute_pairwise_correlation([float(i) for i in range(12)], [float(i * 2) for i in range(12)])
    assert corr == 1.0


def test_risk_summary_endpoint_isolates_accounts(monkeypatch):
    import api.paper_trading as pt_api

    monkeypatch.setattr(pt_api.trial_desk, "cash", 40_000.0)
    monkeypatch.setattr(pt_api.paper_desk, "cash", 90_000.0)

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.verify_api_key] = lambda: True
    client = TestClient(app)

    r_trial = client.get("/api/paper/risk-summary?account_id=auto_trial")
    r_manual = client.get("/api/paper/risk-summary?account_id=manual_desk")
    r_bad = client.get("/api/paper/risk-summary?account_id=unknown_acct")
    assert r_trial.status_code == 200 and r_trial.json()["free_cash"] == 40_000.0
    assert r_manual.status_code == 200 and r_manual.json()["free_cash"] == 90_000.0
    assert r_bad.status_code == 400
