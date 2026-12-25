import pandas as pd
import pytest

from core import backtest
from core.execution_policy import DEFAULT_FEE_BPS, DEFAULT_SLIPPAGE_BPS
from core.intraday.paper_trading import PaperTradingDesk


def _daily_frame(*, missing_open_at=None, include_open=True, periods=18):
    dates = pd.bdate_range("2026-01-01", periods=periods)
    opens = [100.0] * len(dates)
    if missing_open_at is not None:
        opens[missing_open_at] = float("nan")
    prices = {"Close": [100.0] * len(dates)}
    if include_open:
        prices["Open"] = opens
    return pd.DataFrame(
        prices,
        index=[f"{day.date()}T00:00:00+05:30" for day in dates],
    )


def _signals(series):
    values = [50.0] * len(series)
    values[14] = 10.0
    values[15] = 80.0
    values[16] = 80.0
    if len(values) > 17:
        values[17] = 10.0
    if len(values) > 18:
        values[18] = 80.0
    if len(values) > 19:
        values[19] = 80.0
    return pd.Series(values, index=series.index)


def _run(monkeypatch, frame, signal_fn=_signals):
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: frame)
    monkeypatch.setattr(backtest, "last_completed_session", lambda when: pd.Timestamp(frame.index[-1]).date())
    monkeypatch.setattr(backtest, "rsi", signal_fn)
    return backtest.backtest_rsi("TEST", period="test", initial_capital=10_000.0)


@pytest.mark.parametrize(
    ("frame", "missing_case"),
    [
        (_daily_frame(missing_open_at=15), "entry NaN"),
        (_daily_frame(include_open=False), "absent Open"),
        (_daily_frame(), "entry non-positive"),
    ],
)
def test_rsi_skips_pending_order_without_valid_required_open(monkeypatch, frame, missing_case):
    if missing_case == "entry non-positive":
        frame.iloc[15, frame.columns.get_loc("Open")] = 0.0

    result = _run(monkeypatch, frame)

    # The pending buy is skipped, not filled at close and not retried later.
    assert result["trades"] == []
    assert result["final_equity"] == pytest.approx(10_000.0)


def test_rsi_trade_pnl_includes_entry_and_exit_fees(monkeypatch):
    monkeypatch.setattr(backtest, "FEE_BPS", 5.0)
    monkeypatch.setattr(backtest, "SLIPPAGE_BPS", 5.0)
    frame = _daily_frame()
    frame.iloc[15, frame.columns.get_loc("Open")] = 110.0
    frame.iloc[16, frame.columns.get_loc("Open")] = 120.0
    result = _run(monkeypatch, frame)

    buy, sell = result["trades"]
    fee_rate = backtest.FEE_BPS / 10_000.0
    slip_rate = backtest.SLIPPAGE_BPS / 10_000.0
    buy_fill = 110.0 * (1.0 + slip_rate)
    sell_fill = 120.0 * (1.0 - slip_rate)
    expected = (
        (sell_fill - buy_fill) * sell["shares"]
        - sell["shares"] * buy_fill * fee_rate
        - sell["shares"] * sell_fill * fee_rate
    )
    assert sell["pnl"] == pytest.approx(expected, abs=0.01)


def test_rsi_skips_pending_exit_when_exit_open_is_missing(monkeypatch):
    frame = _daily_frame()
    frame.iloc[15, frame.columns.get_loc("Open")] = 110.0
    frame.iloc[16, frame.columns.get_loc("Open")] = float("nan")

    def exit_signal_once(series):
        values = [50.0] * len(series)
        values[14] = 10.0
        values[15] = 80.0
        return pd.Series(values, index=series.index)

    result = _run(monkeypatch, frame, exit_signal_once)

    assert [trade["type"] for trade in result["trades"]] == ["BUY"]
    assert result["coverage"]["open_shares"] > 0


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


def test_rsi_multiple_closed_trades_reconcile_without_per_trade_rounding_loss(monkeypatch):
    frame = _daily_frame(periods=20)
    frame.iloc[15, frame.columns.get_loc("Open")] = 110.13
    frame.iloc[16, frame.columns.get_loc("Open")] = 120.27
    frame.iloc[18, frame.columns.get_loc("Open")] = 130.11
    frame.iloc[19, frame.columns.get_loc("Open")] = 140.29

    result = _run(monkeypatch, frame)

    closed_pnl = sum(trade["pnl"] for trade in result["trades"] if trade["type"] == "SELL")
    assert len([trade for trade in result["trades"] if trade["type"] == "SELL"]) == 2
    assert result["final_equity"] - result["initial_capital"] == pytest.approx(closed_pnl, abs=0.01)


def test_rsi_uses_shared_paper_execution_cost_defaults(tmp_path):
    desk = PaperTradingDesk(storage_file=str(tmp_path / "paper.json"))

    assert backtest.FEE_BPS == DEFAULT_FEE_BPS == desk._execution_config()["fee_bps"]
    assert backtest.SLIPPAGE_BPS == DEFAULT_SLIPPAGE_BPS == desk._execution_config()["slippage_bps"]
