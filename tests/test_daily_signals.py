from datetime import date, datetime

import pandas as pd

from core import signals
from core.cache import MemoryCache
from core.trader_core import IST


def test_daily_feed_uses_only_the_completed_session_and_rolls_over(monkeypatch):
    test_symbol = "TEST.NS"
    stale_symbol = "STALE.NS"
    sessions = ["2026-12-04", "2026-12-07", "2026-12-08"]
    cached_timestamps = [f"{session}T00:00:00+05:30" for session in sessions]
    frame = pd.DataFrame({"Close": [100.0, 105.0, 900.0]}, index=cached_timestamps)
    scanned = []

    def fetch(symbol, period, interval):
        scanned.append(symbol)
        return frame if symbol == test_symbol else frame.iloc[:1]

    def evaluate(candles):
        return [{"type": "BUY", "indicator": "RSI", "strength": "Strong",
                 "message": "Test signal", "price": float(candles["Close"].iloc[-1])}]

    monkeypatch.setattr(signals, "ALL_SYMBOLS", [test_symbol, stale_symbol, "OTHER.BO"])
    monkeypatch.setattr(signals, "get_stock_data", fetch)
    monkeypatch.setattr(signals, "evaluate_signals", evaluate)
    monkeypatch.setattr(signals, "_complete_feeds", MemoryCache())
    monkeypatch.setattr(signals, "_partial_feeds", MemoryCache())
    monkeypatch.setattr(signals, "last_completed_session",
                        lambda now: date.fromisoformat(sessions[int(now.hour >= 16)]))

    morning = datetime(2026, 12, 7, 10, tzinfo=IST)
    first_feed = signals.get_daily_signals(morning)
    assert first_feed["session_date"] == sessions[0]
    assert first_feed["symbols_scanned"] == first_feed["symbols_total"] == 2
    assert all(row["price"] == 100 for row in first_feed["signals"])
    assert signals.get_daily_signals(morning) is first_feed
    assert len(scanned) == 2

    after_close = signals.get_daily_signals(morning.replace(hour=16))
    assert after_close["session_date"] == sessions[1]
    assert after_close["symbols_scanned"] == 1
    assert after_close["symbols_total"] == 2
    assert [(row["symbol"], row["price"]) for row in after_close["signals"]] == [(test_symbol, 105)]
