from datetime import datetime, timedelta

from api import market
from core.trader_core import IST


def test_breadth_uses_only_valid_quotes_from_latest_traded_session(monkeypatch):
    now = datetime.now(IST)
    today = now - timedelta(seconds=1)
    earlier_session = today - timedelta(days=1)
    cases = {
        "UP.NS": (105, 100, today.isoformat()),
        "DOWN.NS": (95, 100, today.isoformat()),
        "FLAT.NS": (100, 100, today.isoformat()),
        "OLD.NS": (120, 100, earlier_session.isoformat()),
        "NO_PREV.NS": (100, 0, today.isoformat()),
        "MISSING_TIME.NS": (100, 90, None),
        "FUTURE.NS": (105, 100, (now + timedelta(days=1)).isoformat()),
        "OTHER.BO": (105, 100, today.isoformat()),
    }
    monkeypatch.setattr(market, "ALL_SYMBOLS", list(cases))

    def quotes(symbols):
        assert "OTHER.BO" not in symbols
        return {symbol: dict(price=p, previousClose=c, tradeTimestamp=t)
                for symbol, (p, c, t) in cases.items() if symbol in symbols}

    monkeypatch.setattr(market.upstox_data, "get_quotes", quotes)
    result = market.market_breadth.__wrapped__()
    assert result == {
        "session_date": today.date().isoformat(),
        "as_of": today.isoformat(),
        "covered": 3,
        "total": 7,
        "advances": 1,
        "declines": 1,
        "unchanged": 1,
    }


def test_breadth_shows_unavailable_counts_without_quotes(monkeypatch):
    monkeypatch.setattr(market, "ALL_SYMBOLS", ["TEST.NS"])
    monkeypatch.setattr(market.upstox_data, "get_quotes", lambda symbols: {})
    result = market.market_breadth.__wrapped__()
    assert result == {
        "session_date": None,
        "as_of": None,
        "covered": 0,
        "total": 1,
        "advances": None,
        "declines": None,
        "unchanged": None,
    }
