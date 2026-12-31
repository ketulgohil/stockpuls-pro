from datetime import datetime, timedelta
from types import SimpleNamespace

from api.upstox_trading import IntradayScanView
from core.trader_core import IST


def test_scan_view_reuses_recovered_opening_range_and_excludes_unfinished_candle():
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    now = start + timedelta(minutes=22)

    def bar(offset, high):
        return {"timestamp": (start + timedelta(minutes=offset)).isoformat(), "high": high, "low": 99}

    engine = SimpleNamespace(
        started_at=start + timedelta(minutes=12),
        get_latest_quotes=lambda: {
            "TEST": {
                "last_trade_time": now.isoformat(), "last_price": 103,
                "bid": 102.5, "ask": 103.5, "volume": 1000,
            },
        },
        get_5m_candles=lambda symbol: [bar(15, 105), bar(20, 200)],
        get_recovered_bars=lambda symbol: [bar(-1440, 900), bar(0, 101), bar(5, 102), bar(10, 104)],
    )

    view = IntradayScanView(engine, now)

    assert view.symbols == ["TEST"]
    assert [row["high"] for row in view.get_5m_candles("TEST")] == [101, 102, 104, 105]
    assert view.get_opening_range("TEST") == {"locked": True, "high": 104, "low": 99}
