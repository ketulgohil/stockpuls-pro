"""Tests for R05 intraday backtest accounting, next-bar-open fills, gaps, ambiguity, and costs."""

import pytest

from core.intraday.backtest import IntradayBacktester, METHODOLOGY_VERSION


def _orb_session(extra_candles):
    base = [
        {"timestamp": "2026-12-22T09:15:00+05:30", "open": 100.0, "high": 102.0, "low": 98.0, "close": 100.0},
        {"timestamp": "2026-12-22T09:20:00+05:30", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5},
        {"timestamp": "2026-12-22T09:25:00+05:30", "open": 100.5, "high": 101.5, "low": 99.5, "close": 101.0},
    ]
    return base + extra_candles


def test_orb_next_bar_open_fill_with_fees_and_null_profit_factor():
    # ORB range: high=102, low=98, spread=4.
    # Bar 09:30 closes above 102 -> signal. Bar 09:35 opens at 103 -> fill!
    candles = _orb_session([
        {"timestamp": "2026-12-22T09:30:00+05:30", "open": 101.0, "high": 102.8, "low": 100.5, "close": 102.5},
        {"timestamp": "2026-12-22T09:35:00+05:30", "open": 103.0, "high": 104.0, "low": 102.5, "close": 103.5},
        {"timestamp": "2026-12-22T09:40:00+05:30", "open": 104.0, "high": 112.0, "low": 103.5, "close": 111.0},
    ])
    bt = IntradayBacktester(initial_capital=100_000.0, quantity_per_trade=100, slippage_rate=0.0005)
    res = bt.run_orb_backtest("TEST", candles)
    assert res["methodology_version"] == METHODOLOGY_VERSION
    assert res["total_trades"] == 1
    assert res["profit_factor"] is None  # zero losses -> undefined, never magic 99.9
    trade = res["trades"][0]
    assert trade["signal_time"] == "2026-12-22T09:30:00+05:30"
    assert trade["entry_time"] == "2026-12-22T09:35:00+05:30"
    assert trade["entry_price"] == pytest.approx(103.0 * 1.0005, abs=1e-3)
    assert trade["fees"] > 0
    assert trade["pnl"] == pytest.approx(trade["gross_pnl"] - trade["fees"], abs=1e-3)
    assert res["total_profit"] == pytest.approx(trade["pnl"], abs=1e-2)
    assert res["total_fees"] == pytest.approx(trade["fees"], abs=1e-2)


def test_orb_same_bar_stop_and_target_resolves_stop_first():
    candles = _orb_session([
        {"timestamp": "2026-12-22T09:30:00+05:30", "open": 101.0, "high": 103.0, "low": 100.5, "close": 102.5},
        {"timestamp": "2026-12-22T09:35:00+05:30", "open": 103.0, "high": 103.5, "low": 102.5, "close": 103.0},
        # Both stop (98) and target (~109) touched on the same bar -> stop_first!
        {"timestamp": "2026-12-22T09:40:00+05:30", "open": 103.0, "high": 115.0, "low": 95.0, "close": 114.0},
    ])
    bt = IntradayBacktester(initial_capital=100_000.0, quantity_per_trade=10, slippage_rate=0.0)
    res = bt.run_orb_backtest("TEST", candles)
    assert res["total_trades"] == 1
    assert res["trades"][0]["exit_reason"] == "STOP_LOSS_HIT"
    assert res["trades"][0]["exit_price"] == 98.0


def test_orb_gap_through_stop_uses_executable_open():
    candles = _orb_session([
        {"timestamp": "2026-12-22T09:30:00+05:30", "open": 101.0, "high": 103.0, "low": 100.5, "close": 102.5},
        {"timestamp": "2026-12-22T09:35:00+05:30", "open": 103.0, "high": 103.5, "low": 102.5, "close": 103.0},
        # Opens below stop (98.0) -> must exit at open (94.0), not stop level!
        {"timestamp": "2026-12-22T09:40:00+05:30", "open": 94.0, "high": 99.0, "low": 93.0, "close": 95.0},
    ])
    bt = IntradayBacktester(initial_capital=100_000.0, quantity_per_trade=10, slippage_rate=0.0)
    res = bt.run_orb_backtest("TEST", candles)
    assert res["total_trades"] == 1
    assert res["trades"][0]["exit_reason"] == "STOP_LOSS_GAP"
    assert res["trades"][0]["exit_price"] == 94.0


def test_orb_last_bar_signal_does_not_open_trade():
    candles = _orb_session([
        {"timestamp": "2026-12-22T15:25:00+05:30", "open": 101.0, "high": 103.0, "low": 100.5, "close": 102.8},
    ])
    bt = IntradayBacktester(initial_capital=100_000.0, quantity_per_trade=10, slippage_rate=0.0)
    res = bt.run_orb_backtest("TEST", candles)
    assert res["total_trades"] == 0
    assert res["profit_factor"] is None
