"""Unit and integration tests for indicator-driven automated paper trading."""

from datetime import datetime, timedelta
import pandas as pd
import pytest

from core.indicators import (
    bollinger_bandwidth,
    compute_indicator_snapshot,
    cpr,
    relative_volume,
    resample_ohlcv,
    supertrend,
)
from core.intraday.indicator_rules import (
    compute_trailing_stop,
    default_strategy_configs,
    detect_market_regime,
    evaluate_indicator_exits,
    evaluate_strategy_entry,
    select_strategies_for_regime,
)
from core.intraday.paper_trial import PaperTrialDesk
from core.strategy_lab.eligibility import compute_config_hash
from core.intraday.risk_engine import (
    apply_slippage,
    calculate_position_size,
    validate_risk_checks,
)
from core.trader_core.calendar import IST


def _trending_candles(n: int = 40, start_price: float = 100.0, step: float = 0.5, volume: int = 1000):
    base = datetime(2026, 12, 23, 9, 15, tzinfo=IST)
    bars = []
    price = start_price
    for i in range(n):
        open_p = price
        close_p = price + step
        high_p = max(open_p, close_p) + 0.4
        low_p = min(open_p, close_p) - 0.3
        vol = volume * (2 if i == n - 1 else 1)
        bars.append({
            "timestamp": (base + timedelta(minutes=5 * i)).isoformat(),
            "open": round(open_p, 2),
            "high": round(high_p, 2),
            "low": round(low_p, 2),
            "close": round(close_p, 2),
            "volume": vol,
        })
        price = close_p
    return bars


def test_extended_indicators_and_snapshot():
    bars = _trending_candles(35)
    df = pd.DataFrame(bars)
    st_line, st_dir = supertrend(df["high"], df["low"], df["close"])
    assert len(st_line) == len(bars)
    assert int(st_dir.iloc[-1]) in (-1, 1)

    rvol = relative_volume(df["volume"], 20)
    assert float(rvol.iloc[-1]) > 1.5

    upper, mid, lower, width, sq = bollinger_bandwidth(df["close"])
    assert len(width) == len(bars)
    assert float(upper.iloc[-1]) >= float(mid.iloc[-1]) >= float(lower.iloc[-1])

    levels = cpr(110.0, 100.0, 108.0)
    assert levels["tc"] >= levels["pivot"] >= levels["bc"]
    assert levels["r1"] > levels["pivot"] > levels["s1"]

    htf = resample_ohlcv(bars, factor=3)
    assert len(htf) == len(bars) // 3

    snap = compute_indicator_snapshot(bars)
    assert snap["valid"] is True
    for key in ("ema_9", "ema_21", "rsi_14", "supertrend_dir", "adx_14", "atr_14", "rvol", "vwap", "htf_trend", "cpr"):
        assert key in snap
        assert snap[key] is not None


def test_market_regime_and_selection_modes():
    insufficient = detect_market_regime({"valid": True, "bar_count": 5})
    assert insufficient["regime"] == "INSUFFICIENT_DATA"

    bull_snap = {
        "valid": True, "bar_count": 30, "adx_14": 32.0, "atr_pct": 0.6,
        "rvol": 1.8, "supertrend_dir": 1, "ema_9": 120.0, "ema_21": 115.0,
        "close": 121.0, "vwap": 118.0, "bb_squeeze": False, "htf_trend": "bullish",
    }
    reg = detect_market_regime(bull_snap)
    assert reg["regime"] == "STRONG_BULLISH_TREND"

    cfgs = default_strategy_configs()
    assert len(select_strategies_for_regime(cfgs, "STRONG_BULLISH_TREND", "multi")) == len(cfgs)
    fixed = select_strategies_for_regime(cfgs, "SIDEWAYS", "fixed", fixed_strategy_id="supertrend_trend")
    assert [s["strategy_id"] for s in fixed] == ["supertrend_trend"]
    auto = select_strategies_for_regime(cfgs, "SIDEWAYS", "regime_auto")
    assert all(s["strategy_id"] == "mean_reversion_bb" for s in auto)


def test_indicator_entry_and_exit_rules():
    cfgs = default_strategy_configs()
    strat = cfgs["vwap_ema_trend"]
    bull_snap = {
        "valid": True, "bar_count": 30, "timestamp": "2026-12-23T11:00:00+05:30",
        "close": 250.0, "vwap": 247.0, "ema_9": 249.0, "ema_21": 246.0,
        "prev_ema_9": 248.5, "prev_ema_21": 246.0,
        "rsi_14": 62.4, "supertrend_dir": 1, "adx_14": 28.5, "rvol": 1.8,
        "atr_14": 2.0, "atr_pct": 0.8, "htf_trend": "bullish",
        "macd": 1.5, "macd_signal": 1.0,
    }
    ev = evaluate_strategy_entry(strat, bull_snap)
    assert ev["qualified"] is True
    assert ev["alignment_score"] >= 80
    assert ev["direction"] == "LONG"
    assert ev["stop_loss"] < ev["entry_price"] < ev["target_1"]
    assert len(ev["passed_conditions"]) >= 6

    # Flip Supertrend bearish -> should trigger indicator exit
    pos = {"direction": "LONG", "stop_loss": 245.0, "created_at": "2026-12-23T10:00:00+05:30"}
    exit_snap = {**bull_snap, "supertrend_dir": -1}
    ex = evaluate_indicator_exits(pos, strat, exit_snap, now=datetime(2026, 12, 23, 11, 5, tzinfo=IST))
    assert ex is not None
    assert ex["reason"] == "SUPERTREND_REVERSAL_EXIT"

    # Trailing stop only tightens, never widens
    assert compute_trailing_stop(pos, ltp=256.0, atr_value=2.0, atr_mult=2.0) == 252.0
    assert compute_trailing_stop({"direction": "LONG", "stop_loss": 253.0}, ltp=256.0, atr_value=2.0, atr_mult=2.0) is None


def test_dynamic_position_sizing_and_risk_checks():
    sizing = calculate_position_size(
        available_cash=100_000,
        total_capital=100_000,
        entry_price=250.0,
        stop_loss=245.0,
        risk_per_trade_pct=1.0,
        max_exposure_pct=100.0,
        max_utilization_pct=100.0,
    )
    assert sizing["quantity"] == 200
    assert sizing["risk_budget"] == 1000.0
    assert sizing["risk_per_share"] == 5.0

    assert apply_slippage(100.0, "BUY", 0.001) > 100.0
    assert apply_slippage(100.0, "SELL", 0.001) < 100.0

    blocked = validate_risk_checks(
        symbol="RELIANCE",
        entry_price=250.0,
        stop_loss=245.0,
        target=260.0,
        quantity=10,
        available_cash=50_000.0,
        initial_capital=50_000.0,
        total_equity=47_000.0,
        today_realized_pnl=-2_000.0,
        open_positions_count=0,
        today_entries_count=0,
        positions=[],
        risk_config={"max_daily_loss_pct": 3.0},
    )
    assert blocked["passed"] is False
    assert blocked["kill_switch_triggered"] is True
    assert "daily_loss_limit" in blocked["failed_checks"]


def test_paper_trial_persistence_kill_switch_and_backtest(tmp_path):
    storage = tmp_path / "paper_auto_trial.json"
    desk = PaperTrialDesk(storage)

    # Editing an unapproved strategy to mode="live" must be rejected
    with pytest.raises(ValueError, match="not eligible for live paper execution"):
        desk.update_strategy_config("vwap_ema_trend", {"min_alignment_score": 70, "mode": "live"})

    updated = desk.update_strategy_config("vwap_ema_trend", {"min_alignment_score": 70})
    assert updated["version"] == 2
    artifact = desk.register_validation_artifact(
        strategy_id="vwap_ema_trend",
        artifact_id="persist-artifact",
        artifact_hash="e" * 64,
        version=updated["version"],
        config_hash=compute_config_hash(desk._config_hash_payload(updated)),
    )
    desk.approve_trial_strategy(
        "vwap_ema_trend",
        approved_by="ops",
        verified=True,
        artifact_id=artifact["artifact_id"],
        artifact_hash=artifact["artifact_hash"],
    )
    desk.set_strategy_modes({"vwap_ema_trend": "live"})
    assert desk.strategy_configs["vwap_ema_trend"]["mode"] == "live"

    desk.set_selection_mode("regime_auto")
    desk.set_risk_config({"risk_per_trade_pct": 1.25})
    desk.trigger_kill_switch("test limit")
    assert desk.kill_switch["active"] is True
    assert desk.status == "kill_switch_active"

    # Reload from disk and verify state survives restart
    reloaded = PaperTrialDesk(storage)
    assert reloaded.strategy_configs["vwap_ema_trend"]["version"] == 2
    assert reloaded.strategy_configs["vwap_ema_trend"]["min_alignment_score"] == 70
    assert reloaded.selection_mode == "regime_auto"
    assert reloaded.risk_config["risk_per_trade_pct"] == 1.25
    assert reloaded.kill_switch["active"] is True

    reloaded.reset_kill_switch()
    assert reloaded.kill_switch["active"] is False

    # Backtest uses the shared rule engine cleanly
    bars = _trending_candles(50)
    bt = reloaded.backtest_indicator_strategy("supertrend_trend", "RELIANCE", bars)
    assert bt["strategy_id"] == "supertrend_trend"
    assert "trades" in bt
    assert "max_drawdown_pct" in bt


def test_agp123r_shadow_only_and_immutable_approved_versions(tmp_path):
    import json
    import pytest

    storage = tmp_path / "eligibility_trial.json"
    desk = PaperTrialDesk(storage)

    # AGP123R defaults to shadow-only and rejects live mode promotion before verification/approval
    assert desk.strategy_mode("agp123r") == "shadow"
    with pytest.raises(ValueError, match="not eligible for live mode"):
        desk.set_strategy_modes({"agp123r": "live"})
    with pytest.raises(ValueError, match="not eligible for live paper execution"):
        desk.update_strategy_config("agp123r", {"mode": "live"})

    # Even if state JSON is tampered on disk, reload forces AGP123R back to shadow
    raw = json.loads(storage.read_text()) if storage.exists() else {}
    raw.setdefault("strategy_modes", {})["agp123r"] = "live"
    storage.write_text(json.dumps(raw))
    tampered = PaperTrialDesk(storage)
    assert tampered.strategy_mode("agp123r") == "shadow"

    # Approval requires strict boolean for verified
    with pytest.raises(ValueError, match="strict boolean"):
        tampered.approve_trial_strategy("agp123r", approved_by="ops", verified="false")
    with pytest.raises(ValueError, match="validation artifact"):
        tampered.approve_trial_strategy("agp123r", approved_by="ops", verified=False)

    # Approving with authenticated_identity replaces caller-supplied approved_by
    tampered.update_strategy_config("agp123r", {})
    agp_cfg = tampered.strategy_configs["agp123r"]
    agp_artifact = tampered.register_validation_artifact(
        strategy_id="agp123r",
        artifact_id="agp-artifact",
        artifact_hash="f" * 64,
        version=agp_cfg["version"],
        config_hash=compute_config_hash(tampered._config_hash_payload(agp_cfg)),
    )
    approval = tampered.approve_trial_strategy(
        "agp123r",
        approved_by="caller-spoof",
        authenticated_identity="auth-reviewer",
        verified=True,
        artifact_id=agp_artifact["artifact_id"],
        artifact_hash=agp_artifact["artifact_hash"],
    )
    assert approval["approved_by"] == "auth-reviewer"
    approved_hash = approval["config_hash"]
    approved_version = approval["version"]
    assert tampered.strategy_configs["agp123r"]["status"] == "approved"

    # Now live promotion succeeds for the exact approved config hash
    tampered.set_strategy_modes({"agp123r": "live"})
    assert tampered.strategy_mode("agp123r") == "live"

    # Editing an approved config creates a new draft version, resets to shadow,
    # and preserves the immutable approved version snapshot and hash
    edited = tampered.update_strategy_config("agp123r", {"min_alignment_score": 85})
    assert edited["status"] == "draft"
    assert edited["version"] == approved_version + 1
    assert edited["mode"] == "shadow"
    assert edited["config_hash"] != approved_hash
    assert tampered.strategy_mode("agp123r") == "shadow"
    history = tampered.strategy_config_history["agp123r"]
    assert any(h.get("version") == approved_version and h.get("config_hash") == approved_hash for h in history)
    with pytest.raises(ValueError, match="not eligible for live mode"):
        tampered.set_strategy_modes({"agp123r": "live"})
