from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from api import downstox, tools
from core.trader_core import IST


def test_option_contracts_return_listed_dates_and_preserve_provider_tick_size(monkeypatch):
    today = datetime.now(IST).date()
    nearer = today + timedelta(days=1)
    later = nearer + timedelta(days=7)

    def contract(key, day, **fields):
        return {"instrument_key": key, "expiry": day.isoformat(), **fields}

    monkeypatch.setattr(tools.upstox_data, "normalize_symbol", lambda symbol: "NSE_INDEX|Nifty 50")
    monkeypatch.setattr(tools.upstox_data, "fetch_option_contracts", lambda key: [
        contract("expired", today - timedelta(days=1)),
        contract("later", later, strike_price=200),
        contract("nearer", nearer, strike_price=100, tick_size=5, lot_size=65, weekly=True),
        contract("nearer", nearer, strike_price=100, tick_size=5, lot_size=65, weekly=True),
    ])

    result = tools.option_contracts("nifty")
    assert result["expiries"] == [nearer, later]
    assert result["selected_expiry"] == nearer
    assert len(result["contracts"]) == 1
    assert result["contracts"][0]["tick_size"] == 5
    assert result["contracts"][0]["lot_size"] == 65

    later_result = tools.option_contracts("NIFTY", expiry=later)
    assert later_result["contracts"][0]["instrument_key"] == "later"
    assert later_result["contracts"][0]["tick_size"] is None


def test_option_contracts_surface_upstream_failure(monkeypatch):
    monkeypatch.setattr(tools.upstox_data, "fetch_option_contracts", lambda key: None)
    with pytest.raises(HTTPException) as exc:
        tools.option_contracts("NIFTY")
    assert exc.value.status_code == 503


def test_announcements_distinguish_empty_feed_from_provider_failure(monkeypatch):
    from core import downstox as provider

    monkeypatch.setattr(provider, "fetch_announcements", lambda: [])
    assert downstox.announcements() == {"announcements": []}
    monkeypatch.setattr(provider, "fetch_announcements", lambda: None)
    with pytest.raises(HTTPException) as exc:
        downstox.announcements()
    assert exc.value.status_code == 503
