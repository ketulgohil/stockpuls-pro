import pandas as pd
import pytest

from core import backtest


def _daily_frame(*, missing_open_at=None):
    dates = pd.bdate_range("2026-01-01", periods=18)
    opens = [100.0] * len(dates)
    if missing_open_at is not None:
        opens[missing_open_at] = float("nan")
    return pd.DataFrame(
        {"Open": opens, "Close": [100.0] * len(dates)},
        index=[f"{day.date()}T00:00:00+05:30" for day in dates],
    )


def _signals(series):
    values = [50.0] * 18
    values[14] = 10.0
    values[15] = 80.0
    values[16] = 80.0
    return pd.Series(values, index=series.index)


def _run(monkeypatch, frame):
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: frame)
    monkeypatch.setattr(backtest, "last_completed_session", lambda when: pd.Timestamp(frame.index[-1]).date())
    monkeypatch.setattr(backtest, "rsi", _signals)
    return backtest.backtest_rsi("TEST", period="test", initial_capital=10_000.0)


def test_rsi_does_not_use_close_when_next_open_is_missing(monkeypatch):
    result = _run(monkeypatch, _daily_frame(missing_open_at=15))

    assert result["trades"] == []
    assert result["final_equity"] == pytest.approx(10_000.0)


def test_rsi_trade_pnl_includes_entry_and_exit_fees(monkeypatch):
    frame = _daily_frame()
    frame.iloc[15, frame.columns.get_loc("Open")] = 110.0
    frame.iloc[16, frame.columns.get_loc("Open")] = 120.0
    result = _run(monkeypatch, frame)

    buy, sell = result["trades"]
    fee_rate = 5.0 / 10_000.0
    slip_rate = 5.0 / 10_000.0
    buy_fill = 110.0 * (1.0 + slip_rate)
    sell_fill = 120.0 * (1.0 - slip_rate)
    expected = (
        (sell_fill - buy_fill) * sell["shares"]
        - sell["shares"] * buy_fill * fee_rate
        - sell["shares"] * sell_fill * fee_rate
    )
    assert sell["pnl"] == pytest.approx(expected, abs=0.01)


def test_rsi_account_and_closed_trade_pnl_reconcile(monkeypatch):
    frame = _daily_frame()
    frame.iloc[15, frame.columns.get_loc("Open")] = 110.0
    frame.iloc[16, frame.columns.get_loc("Open")] = 120.0
    result = _run(monkeypatch, frame)

    closed_pnl = sum(trade["pnl"] for trade in result["trades"] if trade["type"] == "SELL")
    assert result["final_equity"] - result["initial_capital"] == pytest.approx(closed_pnl, abs=0.01)


def test_rsi_repeated_runs_are_deterministic(monkeypatch):
    frame = _daily_frame()
    frame.iloc[15, frame.columns.get_loc("Open")] = 110.0
    frame.iloc[16, frame.columns.get_loc("Open")] = 120.0

    first = _run(monkeypatch, frame)
    second = _run(monkeypatch, frame)

    assert first == second
