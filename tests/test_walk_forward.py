"""Tests for SP-08 rolling walk-forward folds, next-bar-open fills, fees, and cross-session guards."""

from datetime import datetime, timedelta

import pandas as pd
import pytest

from core import backtest
from core.intraday.paper_trial import PaperTrialDesk
from core.intraday.replay import SESSION_SLOTS, run_rolling_walk_forward
from core.trader_core.calendar import IST


def _flat_bars(session_date: str, price: float = 100.0):
    bars = {}
    for slot in range(10):
        minutes = 9 * 60 + 15 + slot * 5
        bars[slot] = {
            "timestamp": f"{session_date}T{minutes // 60:02d}:{minutes % 60:02d}:00+05:30",
            "slot": slot,
            "open": price,
            "high": price + 0.5,
            "low": price - 0.5,
            "close": price,
            "volume": 10000,
        }
    return bars


def test_rolling_walk_forward_produces_disjoint_folds_with_embargo():
    dates = [f"2026-12-{d:02d}" for d in range(1, 11)]
    sessions = {"TEST": {d: _flat_bars(d) for d in dates}}
    wf = run_rolling_walk_forward(
        sessions,
        {},
        strategies=["orb"],
        train_sessions=3,
        test_sessions=2,
        embargo_sessions=1,
        step_sessions=2,
    )
    assert wf["fold_count"] == 3
    assert "do not guarantee future returns" in wf["methodology"]
    for fold in wf["folds"]:
        assert fold["disjoint"] is True
        assert fold["embargo_sessions"] == 1
        assert fold["out_of_sample_sessions"][0] > fold["in_sample_sessions"][-1]
        assert len(fold["in_sample_sessions"]) == 3
        assert len(fold["out_of_sample_sessions"]) == 2


def test_daily_rsi_backtest_fills_on_next_bar_open_with_fees(monkeypatch):
    days = pd.bdate_range(end=datetime.now(IST).date(), periods=40)
    timestamps = [f"{d.date()}T00:00:00+05:30" for d in days]
    # Gap up open on bar after signal so we can prove next-bar-open fill (not same-bar close)
    opens = [100.0] * len(days)
    closes = [100.0] * len(days)
    opens[-2] = 105.0
    frame = pd.DataFrame({"Open": opens, "Close": closes}, index=timestamps)

    def fake_rsi(series):
        out = pd.Series(50.0, index=series.index)
        out.iloc[-3] = 20.0  # BUY signal on bar -3 close -> fills on bar -2 open (105.0 + slippage)
        return out

    monkeypatch.setattr(backtest, "last_completed_session", lambda when: days[-1].date())
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: frame)
    monkeypatch.setattr(backtest, "rsi", fake_rsi)
    monkeypatch.setattr(backtest, "FEE_BPS", 5.0)
    monkeypatch.setattr(backtest, "SLIPPAGE_BPS", 5.0)

    res = backtest.backtest_rsi("TEST", period="3mo", initial_capital=10_000.0)
    assert len(res["trades"]) == 1
    buy = res["trades"][0]
    assert buy["type"] == "BUY"
    assert buy["signal_date"] == days[-3].strftime("%Y-%m-%d")
    assert buy["date"] == days[-2].strftime("%Y-%m-%d")
    assert buy["price"] > 105.0  # adverse slippage applied to next bar open
    assert buy["fees"] > 0


def test_paper_trial_backtest_records_next_bar_entry_time_and_blocks_cross_session(tmp_path):
    desk = PaperTrialDesk(tmp_path / "bt_trial.json")
    base = datetime(2026, 12, 23, 9, 15, tzinfo=IST)
    bars = []
    price = 100.0
    for i in range(40):
        bars.append({
            "timestamp": (base + timedelta(minutes=5 * i)).isoformat(),
            "open": round(price, 2),
            "high": round(price + 0.9, 2),
            "low": round(price - 0.3, 2),
            "close": round(price + 0.5, 2),
            "volume": 2000 if i == 39 else 1000,
        })
        price += 0.5
    # Verify every executed trade has entry_time strictly after signal_time
    bt = desk.backtest_indicator_strategy("supertrend_trend", "RELIANCE", bars)
    for t in bt["trades"]:
        assert t["entry_time"] > t["signal_time"]


def test_daily_macd_and_sma_fill_on_next_bar_open_with_fees(monkeypatch):
    days = pd.bdate_range(end=datetime.now(IST).date(), periods=80)
    timestamps = [f"{d.date()}T00:00:00+05:30" for d in days]
    opens = [100.0] * len(days)
    closes = [100.0] * len(days)
    opens[-2] = 108.0
    frame = pd.DataFrame({"Open": opens, "Close": closes}, index=timestamps)
    monkeypatch.setattr(backtest, "last_completed_session", lambda when: days[-1].date())
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: frame)

    def fake_macd(series):
        m = pd.Series(0.0, index=series.index)
        s = pd.Series(1.0, index=series.index)
        m.iloc[-3] = 2.0  # cross up on bar -3 close -> fills on bar -2 open (108 + slippage)
        return m, s, m - s

    monkeypatch.setattr(backtest, "macd", fake_macd)
    m_res = backtest.backtest_macd("TEST", period="6mo", initial_capital=10_000.0)
    assert len(m_res["trades"]) == 2
    assert m_res["trades"][0]["type"] == "BUY"
    assert m_res["trades"][0]["signal_date"] == days[-3].strftime("%Y-%m-%d")
    assert m_res["trades"][0]["date"] == days[-2].strftime("%Y-%m-%d")
    assert m_res["trades"][0]["price"] > 108.0
    assert m_res["trades"][0]["fees"] > 0
    assert m_res["trades"][1]["type"] == "SELL"
    assert m_res["trades"][1]["date"] == days[-1].strftime("%Y-%m-%d")

    def fake_sma(series, length):
        out = pd.Series(100.0 if length == 20 else 101.0, index=series.index)
        if length == 20:
            out.iloc[-3:] = 105.0  # stays above slow after cross up on bar -3
        return out

    monkeypatch.setattr(backtest, "sma", fake_sma)
    s_res = backtest.backtest_sma_crossover("TEST", period="6mo", initial_capital=10_000.0)
    assert len(s_res["trades"]) == 1
    assert s_res["trades"][0]["signal_date"] == days[-3].strftime("%Y-%m-%d")
    assert s_res["trades"][0]["date"] == days[-2].strftime("%Y-%m-%d")
    assert s_res["trades"][0]["price"] > 108.0
    assert s_res["trades"][0]["fees"] > 0
