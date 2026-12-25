"""Tests for R07 Market Regime Engine v2 extending core.intraday.indicator_rules."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.intraday.indicator_rules import (
    REGIME_CLASSIFIER_VERSION,
    detect_market_regime,
    select_strategies_for_regime,
)
from core.intraday.paper_trial import PaperTrialDesk


def _base_snap(**overrides):
    snap = {
        "valid": True,
        "bar_count": 30,
        "close": 105.0,
        "vwap": 102.0,
        "ema_9": 104.0,
        "ema_21": 101.0,
        "adx_14": 28.0,
        "atr_pct": 1.1,
        "rvol": 1.2,
        "supertrend_dir": 1,
        "bb_squeeze": False,
        "htf_trend": "bullish",
        "as_of": "2026-12-25T10:30:00+05:30",
    }
    snap.update(overrides)
    return snap


def test_detect_market_regime_all_states_and_v2_fields():
    bull = detect_market_regime(_base_snap(), instrument_id="RELIANCE", timeframe="5m")
    assert bull["regime"] == "STRONG_BULLISH_TREND"
    assert bull["classifier_version"] == REGIME_CLASSIFIER_VERSION
    assert bull["heuristic_score"] == bull["confidence"]
    assert bull["trend_strength"] == "strong"
    assert bull["volatility_state"] == "normal"
    assert bull["data_quality"] == "ok"
    assert bull["missing_features"] == []
    assert bull["instrument_id"] == "RELIANCE"
    assert bull["timeframe"] == "5m"

    bear = detect_market_regime(_base_snap(close=98.0, ema_9=99.0, ema_21=102.0, supertrend_dir=-1, htf_trend="bearish"))
    assert bear["regime"] == "STRONG_BEARISH_TREND"

    high_vol = detect_market_regime(_base_snap(atr_pct=3.1))
    assert high_vol["regime"] == "HIGH_VOLATILITY"
    assert high_vol["volatility_state"] == "high"

    breakout = detect_market_regime(_base_snap(bb_squeeze=True, rvol=2.0))
    assert breakout["regime"] == "HIGH_VOL_BREAKOUT"

    cons = detect_market_regime(_base_snap(bb_squeeze=True, rvol=1.0, adx_14=15.0))
    assert cons["regime"] == "LOW_VOL_CONSOLIDATION"
    assert cons["volatility_state"] == "low"

    sideways = detect_market_regime(_base_snap(adx_14=15.0))
    assert sideways["regime"] == "SIDEWAYS"
    assert sideways["trend_strength"] == "weak"

    conflicting = detect_market_regime(_base_snap(adx_14=21.0, ema_9=101.0, ema_21=101.0, supertrend_dir=0, htf_trend="neutral"))
    assert conflicting["regime"] == "CONFLICTING"


def test_insufficient_and_partial_data_never_fabricate_bullish_bias():
    insuff = detect_market_regime({"valid": True, "bar_count": 5})
    assert insuff["regime"] == "INSUFFICIENT_DATA"
    assert insuff["data_quality"] == "insufficient"
    assert insuff["heuristic_score"] == 0.0
    assert insuff["missing_features"]

    partial = detect_market_regime(_base_snap(adx_14=None, atr_pct=None, htf_trend=None, ema_9=None, ema_21=None, supertrend_dir=None, vwap=None))
    assert partial["regime"] != "STRONG_BULLISH_TREND"
    assert partial["data_quality"] == "partial"
    assert "adx_14" in partial["missing_features"]
    assert partial["volatility_state"] == "unknown"


def test_hysteresis_holds_previous_regime_until_confirmed():
    held = detect_market_regime(
        _base_snap(adx_14=15.0),
        previous_regime="STRONG_BULLISH_TREND",
        require_confirm=True,
        confirmed=False,
    )
    assert held["regime"] == "STRONG_BULLISH_TREND"
    assert any("pending confirmation" in r for r in held["reasons"])


def test_select_strategies_respects_opt_in_allowed_regimes():
    configs = {
        "a": {"strategy_id": "a", "enabled": True, "allowed_regimes": ["SIDEWAYS"]},
        "b": {"strategy_id": "b", "enabled": True},
    }
    chosen = select_strategies_for_regime(configs, "STRONG_BULLISH_TREND", selection_mode="multi")
    assert [c["strategy_id"] for c in chosen] == ["b"]


def test_regime_endpoint_reports_blocked_unapproved_strategies(tmp_path, monkeypatch):
    import api.paper_trading as pt_api

    desk = PaperTrialDesk(tmp_path / "regime_trial.json")
    monkeypatch.setattr(pt_api, "trial_desk", desk)
    monkeypatch.setattr(pt_api.upstox_engine, "get_5m_candles", lambda _sym: [])

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.verify_api_key] = lambda: True
    client = TestClient(app)

    resp = client.get("/api/paper/auto-trial/regime?symbol=NIFTY&timeframe=5m")
    assert resp.status_code == 200
    body = resp.json()
    assert body["scope"] == "market"
    assert body["instrument_id"] == "NIFTY"
    assert body["regime"] == "INSUFFICIENT_DATA"
    assert body["classifier_version"] == REGIME_CLASSIFIER_VERSION
    assert body["eligible_strategy_ids"] == []
