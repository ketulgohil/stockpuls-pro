from datetime import datetime, timezone
from io import BytesIO
import json
from urllib.error import URLError

from api.gold import gold_silver_prices
from core import gold_silver


def test_five_usd_quotes_are_cached_and_failed_quotes_retain_source_timestamp(monkeypatch):
    calls = []
    clock = 10.0
    unavailable = set()
    updated_at = datetime.now(timezone.utc).isoformat()

    def provider(url, timeout):
        symbol = url.rsplit("/", 1)[-1]
        calls.append(symbol)
        assert timeout == 5
        if symbol in unavailable:
            raise URLError("provider unavailable")
        return BytesIO(json.dumps({"symbol": symbol, "currency": "USD", "price": 42.5, "updatedAt": updated_at}).encode())

    monkeypatch.setattr(gold_silver, "urlopen", provider)
    monkeypatch.setattr(gold_silver, "monotonic", lambda: clock)
    monkeypatch.setattr(gold_silver, "_cached_until", 0.0)
    monkeypatch.setattr(gold_silver, "_cached_quotes", {})

    unavailable.add("XPD")
    response = gold_silver_prices()
    assert [row["symbol"] for row in response["metals"]] == ["XAU", "XAG", "XPT", "XPD", "HG"]
    assert response["gold"]["updatedAt"] == updated_at
    assert response["gold"]["unit"] == "troy ounce"
    assert response["metals"][-1]["unit"] is None
    assert not response["metals"][3]["available"]
    assert gold_silver_prices() == response
    assert len(calls) == 5

    clock += 31
    unavailable.clear()
    unavailable.add("XAU")
    refreshed = gold_silver_prices()
    assert refreshed["gold"]["available"] and refreshed["gold"]["stale"]
    assert refreshed["gold"]["updatedAt"] == updated_at
    assert refreshed["metals"][3]["available"]
    assert len(calls) == 10
