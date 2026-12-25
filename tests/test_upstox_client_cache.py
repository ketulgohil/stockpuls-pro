import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from core.upstox.client import UpstoxClient, get_rate_limit_wait, reset_quote_cache


@pytest.fixture(autouse=True)
def _clean_cache():
    reset_quote_cache()
    yield
    reset_quote_cache()


def _mock_http_response(status_code: int, json_data=None, headers=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = text
    resp.json.return_value = json_data or {}
    return resp


@pytest.mark.asyncio
async def test_get_quotes_caches_and_backs_off_on_429():
    ok_resp = _mock_http_response(
        200,
        json_data={
            "data": {
                "NSE_INDEX:Nifty 50": {
                    "instrument_token": "NSE_INDEX|Nifty 50",
                    "last_price": 24500.0,
                    "net_change": 120.0,
                    "ohlc": {"open": 24400.0, "high": 24550.0, "low": 24350.0, "close": 24500.0},
                    "timestamp": "2026-12-24T13:55:00+05:30",
                }
            }
        },
    )
    client_ctx = AsyncMock()
    client_ctx.__aenter__.return_value.get = AsyncMock(return_value=ok_resp)

    upstox = UpstoxClient(token="dummy")
    with patch("core.upstox.client.httpx.AsyncClient", return_value=client_ctx):
        first = await upstox.get_quotes(["^NSEI"])
        second = await upstox.get_quotes(["^NSEI"])

    assert first["^NSEI"]["last_price"] == 24500.0
    assert second["^NSEI"]["last_price"] == 24500.0
    assert client_ctx.__aenter__.return_value.get.await_count == 1

    # Expire cache entry freshness while keeping stale payload, then trigger 429.
    import core.upstox.client as mod
    with mod._quote_cache_lock:
        for k, (ts, val) in list(mod._quote_cache.items()):
            mod._quote_cache[k] = (ts - 10.0, val)

    rl_resp = _mock_http_response(
        429,
        headers={"Retry-After": "12"},
        text='{"status":"error","errors":[{"errorCode":"UDAPI10005"}]}',
    )
    client_ctx.__aenter__.return_value.get = AsyncMock(return_value=rl_resp)
    with patch("core.upstox.client.httpx.AsyncClient", return_value=client_ctx):
        during_429 = await upstox.get_quotes(["^NSEI"])
        skipped = await upstox.get_quotes(["^NSEI"])

    assert during_429["^NSEI"]["last_price"] == 24500.0
    assert during_429["^NSEI"]["timestamp"] == "2026-12-24T13:55:00+05:30"
    assert skipped["^NSEI"]["last_price"] == 24500.0
    assert client_ctx.__aenter__.return_value.get.await_count == 1
    assert get_rate_limit_wait() > 0.0
