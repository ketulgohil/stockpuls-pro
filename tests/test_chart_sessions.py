from datetime import date, datetime

import httpx
import pytest
from fastapi import HTTPException

from api import market
from core.upstox_data import _quote_to_legacy


@pytest.mark.parametrize(
    ("day", "window"),
    [
        ("2026-12-04", ("09:15:00", "15:30:00")),
        ("2026-12-25", None),
        ("2026-11-08", ("14:20:00", "15:30:00")),
    ],
)
def test_chart_schedule_preserves_broker_windows(monkeypatch, day, window):
    rows = []
    if window:
        start, end = [f"{day}T{time}+05:30" for time in window]
        rows.append({"exchange": "NSE", "start_time": int(datetime.fromisoformat(start).timestamp() * 1000),
                     "end_time": int(datetime.fromisoformat(end).timestamp() * 1000)})
    request = httpx.Request("GET", f"https://api.upstox.com/v2/market/timings/{day}")
    monkeypatch.setattr(market.httpx, "get", lambda url, **kwargs: httpx.Response(
        200, request=request, json={"status": "success", "data": rows},
    ))
    schedule = market.market_sessions(date.fromisoformat(day))
    assert schedule == {"date": day, "exchanges": {"NSE": [{"start": start, "end": end}]} if window else {}}


def test_provider_failure_remains_distinct_from_exchange_closure(monkeypatch):
    request = httpx.Request("GET", "https://api.upstox.com/v2/market/timings/2026-12-26")
    monkeypatch.setattr(market.httpx, "get", lambda *args, **kwargs: httpx.Response(503, request=request))
    with pytest.raises(HTTPException) as error:
        market.market_sessions(date(2026, 12, 26))
    assert error.value.status_code == 503


def test_quote_trade_timestamp_is_separate_from_snapshot_time():
    trade = datetime.fromisoformat("2026-12-04T09:16:00+05:30")
    snapshot = "2026-12-04T09:25:00+05:30"
    quote = _quote_to_legacy("RELIANCE", {"timestamp": snapshot, "last_trade_time": str(int(trade.timestamp() * 1000))})
    assert quote["timestamp"] == snapshot
    assert datetime.fromisoformat(quote["tradeTimestamp"]) == trade
    assert _quote_to_legacy("RELIANCE", {"timestamp": snapshot})["tradeTimestamp"] is None
