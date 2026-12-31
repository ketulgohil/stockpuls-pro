"""Tests for R11 Portfolio Risk Intelligence."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from core.intraday.portfolio_risk import (
    compute_pairwise_correlation,
    compute_pairwise_correlations,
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


def test_portfolio_risk_classifies_stale_and_missing_mark_timestamps():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[
            {"symbol": "STALE", "quantity": 1, "entry_price": 100, "current_price": 110,
             "mark_timestamp": "2026-12-25T09:00:00+00:00"},
            {"symbol": "UNTIMED", "quantity": 1, "entry_price": 100, "current_price": 110},
        ],
        mark_freshness_seconds=60,
        now="2026-12-25T10:00:00+00:00",
    )

    assert result["stale_marks"] == ["STALE"]
    assert result["mark_data_quality"]["status"] == "unavailable"
    assert result["mark_data_quality"]["stale_symbols"] == ["STALE"]
    assert result["mark_data_quality"]["missing_timestamp_symbols"] == ["UNTIMED"]
    assert result["portfolio_data_quality"]["status"] == "degraded"


def test_portfolio_risk_reports_unknown_sector_without_inferring_it():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[{"symbol": "BANKABC", "quantity": 1, "entry_price": 100, "current_price": 100}],
        sector_map={},
    )

    assert result["sector_data_quality"] == {
        "status": "unavailable",
        "unknown_symbols": ["BANKABC"],
    }


def test_pairwise_correlations_are_deterministic_and_report_observations():
    result = compute_pairwise_correlations(
        {"TCS": [1, 2, 3, 4], "RELIANCE": [2, 4, 6, 8], "INFY": [1, 2]},
        min_observations=4,
    )

    assert result == [
        {"symbols": ["RELIANCE", "TCS"], "correlation": 1.0, "observation_count": 4},
    ]


def test_portfolio_risk_marks_correlation_unavailable_for_mismatched_or_short_series():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[],
        correlation_returns={"A": [1, 2, 3], "B": [1, 2]},
        correlation_min_observations=3,
    )

    assert result["correlation"]["status"] == "unavailable"
    assert result["correlation"]["reason"] == "unsynchronized_observations"
    assert result["correlation"]["pairs"] == []


def test_pairwise_correlations_reject_invalid_values_and_count_only_valid_observations():
    result = compute_pairwise_correlations(
        {"A": [1.0, float("nan"), 3.0], "B": [2.0, 4.0, 6.0]},
        min_observations=2,
    )

    assert result == []


def test_timestamped_correlations_require_synchronized_unique_valid_observations():
    result = compute_pairwise_correlations(
        {
            "B": [
                {"timestamp": "2026-01-02T00:00:00Z", "return": 2.0},
                {"timestamp": "2026-01-01T00:00:00Z", "return": 1.0},
            ],
            "A": [
                {"timestamp": "2026-01-01T00:00:00Z", "return": 1.0},
                {"timestamp": "2026-01-02T00:00:00Z", "return": 2.0},
            ],
        },
        min_observations=2,
    )
    assert result == [
        {"symbols": ["A", "B"], "correlation": 1.0, "observation_count": 2}
    ]

    assert compute_pairwise_correlations(
        {
            "A": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-01", "return": 2.0},
            ],
            "B": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-02", "return": 2.0},
            ],
        },
        min_observations=2,
    ) == []


def test_pairwise_correlations_flags_invalid_keys_and_minimum():
    assert compute_pairwise_correlations({1: [1, 2], "B": [2, 3]}, 2) == []
    try:
        compute_pairwise_correlations({"A": [1], "B": [2]}, 0)
    except ValueError as exc:
        assert "min_observations" in str(exc)
    else:
        raise AssertionError("invalid minimum must be rejected")


def test_freshness_validation_flags_invalid_now_window_and_future_marks():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[
            {"symbol": "FUTURE", "quantity": 1, "entry_price": 100, "current_price": 110,
             "mark_timestamp": "2026-12-25T11:00:00+00:00"},
        ],
        mark_freshness_seconds=60,
        now="2026-12-25T10:00:00+00:00",
    )
    assert result["mark_data_quality"]["future_symbols"] == ["FUTURE"]
    assert "FUTURE" in result["missing_marks"]

    invalid = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[{"symbol": "A", "quantity": 1, "entry_price": 100, "current_price": 110}],
        mark_freshness_seconds=0,
        now="not-a-date",
    )
    assert invalid["mark_data_quality"]["status"] == "unavailable"
    assert "invalid_mark_freshness_seconds" in invalid["mark_data_quality"]["reasons"]
    assert "invalid_now" in invalid["mark_data_quality"]["reasons"]


def test_non_finite_and_non_positive_marks_are_data_quality_failures():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[
            {"symbol": "NAN", "quantity": 1, "entry_price": 100, "current_price": float("nan")},
            {"symbol": "ZERO", "quantity": 1, "entry_price": 100, "current_price": 0},
        ],
    )
    assert result["missing_marks"] == ["NAN", "ZERO"]
    assert result["mark_data_quality"]["missing_symbols"] == ["NAN", "ZERO"]
    assert result["mark_data_quality"]["invalid_symbols"] == ["NAN", "ZERO"]
    assert "invalid_current_price" in result["mark_data_quality"]["reasons"]
    assert result["mark_data_quality"]["status"] == "unavailable"


def test_missing_and_invalid_marks_are_distinguished():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[
            {"symbol": "MISSING", "quantity": 1, "entry_price": 100, "current_price": None},
            {"symbol": "NEGATIVE", "quantity": 1, "entry_price": 100, "current_price": -1},
            {"symbol": "TEXT", "quantity": 1, "entry_price": 100, "current_price": "not-a-price"},
        ],
    )

    assert result["mark_data_quality"]["missing_symbols"] == ["MISSING", "NEGATIVE", "TEXT"]
    assert result["mark_data_quality"]["invalid_symbols"] == ["NEGATIVE", "TEXT"]


def test_timestamped_missing_values_are_unavailable_with_raw_observation_metadata():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[],
        correlation_returns={
            "A": [{"timestamp": "2026-01-01", "return": 1.0},
                  {"timestamp": "2026-01-02"}],
            "B": [{"timestamp": "2026-01-01", "return": 2.0},
                  {"timestamp": "2026-01-02", "return": 3.0}],
        },
        correlation_min_observations=2,
    )

    assert result["correlation"]["status"] == "unavailable"
    assert result["correlation"]["reason"] == "invalid_timestamped_observations"
    assert result["correlation"]["raw_observation_counts"] == {"A": 2, "B": 2}
    assert result["correlation"]["observation_count"] == 0


def test_timestamped_non_finite_values_and_duplicates_are_explicitly_invalid():
    non_finite = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[],
        correlation_returns={
            "A": [{"timestamp": "2026-01-01", "return": float("nan")}],
            "B": [{"timestamp": "2026-01-01", "return": 1.0}],
        },
    )
    assert non_finite["correlation"]["reason"] == "invalid_return_values"
    assert non_finite["correlation"]["observation_count"] == 0

    duplicates = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[],
        correlation_returns={
            "A": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-01", "return": 2.0},
            ],
            "B": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-01", "return": 2.0},
            ],
        },
    )
    assert duplicates["correlation"]["reason"] == "duplicate_timestamps"
    assert duplicates["correlation"]["raw_observation_counts"] == {"A": 2, "B": 2}


def test_invalid_freshness_is_unavailable_even_without_positions():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[],
        mark_freshness_seconds=0,
        now="not-a-date",
    )

    assert result["mark_data_quality"]["status"] == "unavailable"
    assert result["mark_data_quality"]["reasons"] == [
        "invalid_mark_freshness_seconds",
        "invalid_now",
    ]


def test_aggregate_helper_rejects_duplicate_timestamp_input():
    assert compute_pairwise_correlations(
        {
            "A": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-01", "return": 2.0},
            ],
            "B": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-01", "return": 2.0},
            ],
        },
        min_observations=2,
    ) == []


def test_malformed_pair_prevents_valid_pair_from_making_summary_available():
    result = compute_portfolio_risk_summary(
        account_id="auto_trial",
        cash=1_000.0,
        initial_capital=1_000.0,
        positions=[],
        correlation_returns={
            "A": [1.0, 2.0, 3.0],
            "B": [2.0, 4.0, 6.0],
            "BROKEN": [
                {"timestamp": "2026-01-01", "return": 1.0},
                {"timestamp": "2026-01-01", "return": 2.0},
            ],
        },
        correlation_min_observations=3,
    )

    assert result["correlation"]["status"] == "unavailable"
    assert result["correlation"]["reason"] == "duplicate_timestamps"
    assert result["correlation"]["pairs"] == []


def test_risk_summary_endpoint_isolates_accounts(monkeypatch):
    import api.paper_trading as pt_api

    monkeypatch.setattr(pt_api.trial_desk, "cash", 40_000.0)
    monkeypatch.setattr(pt_api.paper_desk, "cash", 90_000.0)

    async def manual_account():
        return {"cash": 90_000.0, "initial_capital": 100_000.0, "positions": []}

    monkeypatch.setattr(pt_api.repo, "get_authoritative_account_state", manual_account)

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


def test_risk_summary_endpoint_forwards_authoritative_inputs(monkeypatch):
    import api.paper_trading as pt_api

    captured = {}

    def fake_summary(**kwargs):
        captured.update(kwargs)
        return {"account_id": kwargs["account_id"]}

    monkeypatch.setattr("core.intraday.portfolio_risk.compute_portfolio_risk_summary", fake_summary)
    monkeypatch.setattr(pt_api.trial_desk, "equity_high_water_mark", 55_000.0)
    monkeypatch.setattr(pt_api.trial_desk, "equity_high_water_mark_at", "2026-12-25T10:00:00+00:00")
    monkeypatch.setattr(pt_api.trial_desk, "correlation_returns", {"RELIANCE": [1, 2], "TCS": [2, 3]}, raising=False)
    monkeypatch.setattr(pt_api.upstox_engine, "get_latest_quotes", lambda: {
        "RELIANCE": {"last_price": 101.0, "last_trade_time": "2026-12-25T10:00:00+00:00"},
    })

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.verify_api_key] = lambda: True
    response = TestClient(app).get("/api/paper/risk-summary?account_id=auto_trial")

    assert response.status_code == 200
    assert captured["high_water_equity"] == 55_000.0
    assert captured["equity_high_water_mark_at"] == "2026-12-25T10:00:00+00:00"
    assert captured["high_water_equity_persisted"] is True
    assert captured["high_water_equity_legacy_initialized"] is False
    assert captured["sector_map"]
    assert captured["correlation_returns"] == {"RELIANCE": [1, 2], "TCS": [2, 3]}
    assert captured["mark_freshness_seconds"] > 0


def test_risk_summary_endpoint_normalizes_epoch_quote_timestamp_and_price(monkeypatch):
    import api.paper_trading as pt_api

    pt_api.trial_desk.positions = [{
        "symbol": "RELIANCE",
        "status": "OPEN",
        "quantity": 1,
        "entry_price": 100.0,
        "current_price": 1.0,
        "stop_loss": 90.0,
    }]
    now_ms = int(__import__("time").time() * 1000)
    monkeypatch.setattr(pt_api.upstox_engine, "get_latest_quotes", lambda: {
        "RELIANCE": {"last_price": 101.0, "last_trade_time": now_ms},
    })

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.verify_api_key] = lambda: True
    response = TestClient(app).get("/api/paper/risk-summary?account_id=auto_trial")

    assert response.status_code == 200
    body = response.json()
    assert body["total_equity"] == pytest.approx(pt_api.trial_desk.cash + 101.0, abs=0.01)
    assert body["missing_marks"] == []


def test_risk_summary_endpoint_handles_malformed_and_stale_quote_timestamps(monkeypatch):
    import api.paper_trading as pt_api

    pt_api.trial_desk.positions = [{
        "symbol": "RELIANCE",
        "status": "OPEN",
        "quantity": 1,
        "entry_price": 100.0,
        "stop_loss": 90.0,
    }]
    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.verify_api_key] = lambda: True

    monkeypatch.setattr(pt_api.upstox_engine, "get_latest_quotes", lambda: {
        "RELIANCE": {"last_price": 101.0, "last_trade_time": "not-a-timestamp"},
    })
    malformed = TestClient(app).get("/api/paper/risk-summary?account_id=auto_trial")
    assert malformed.status_code == 200
    assert malformed.json()["mark_data_quality"]["missing_timestamp_symbols"] == ["RELIANCE"]

    stale_ms = int((__import__("time").time() - 3600) * 1000)
    monkeypatch.setattr(pt_api.upstox_engine, "get_latest_quotes", lambda: {
        "RELIANCE": {"last_price": 101.0, "last_trade_time": stale_ms},
    })
    stale = TestClient(app).get("/api/paper/risk-summary?account_id=auto_trial")
    assert stale.status_code == 200
    assert stale.json()["stale_marks"] == ["RELIANCE"]


def test_authoritative_sync_equity_includes_current_marked_positions():
    import api.paper_trading as pt_api
    from types import SimpleNamespace

    desk = SimpleNamespace(
        cash=900.0,
        positions=[{
            "status": "OPEN",
            "quantity": 2,
            "entry_price": 100.0,
            "current_price": 150.0,
        }],
    )

    assert pt_api._current_paper_equity(desk, 1_000.0) == 1_300.0
