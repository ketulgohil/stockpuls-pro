import json
from datetime import datetime

import pandas as pd

from core import backtest
from core.trader_core import IST


def test_daily_backtest_excludes_forming_candle_and_does_not_make_small_capital_fills(monkeypatch):
    now = datetime.now(IST)
    days = pd.bdate_range(end=now.date(), periods=100)
    timestamps = [f"{day.date()}T00:00:00+05:30" for day in days]
    frame = pd.DataFrame({"Close": [200.0] * 99 + [900.0]}, index=timestamps)
    completed = days[-2].date()
    monkeypatch.setattr(backtest, "last_completed_session", lambda when: completed)
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: frame)
    monkeypatch.setattr(backtest, "rsi", lambda series: pd.Series(10.0, index=series.index))

    result = backtest.backtest_rsi("TEST", period="3mo", initial_capital=100)

    assert result["coverage"]["to_date"] == completed.isoformat()
    assert result["coverage"]["candles"] == 99
    assert result["coverage"]["evaluated_from"] >= (
        pd.Timestamp(now.date()) - pd.DateOffset(months=3)).strftime("%Y-%m-%d")
    assert result["trades"] == []
    assert result["final_equity"] == 100
    assert result["equity_curve"][-1]["equity"] == 100
    json.dumps(result, allow_nan=False)


def test_daily_backtest_reports_insufficient_completed_data(monkeypatch):
    monkeypatch.setattr(backtest, "get_stock_data", lambda *args, **kwargs: pd.DataFrame())
    assert "Not enough completed daily candles" in backtest.backtest_macd("TEST")["error"]
