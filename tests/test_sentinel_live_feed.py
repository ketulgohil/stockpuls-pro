from unittest.mock import AsyncMock

import pytest

from api import sentinel
from core.sentinel.engine import SentinelEngine


def test_digest_feed_omits_legacy_rows_without_market_provenance(monkeypatch):
    verified = {"id": "verified", "source": "Upstox", "data_as_of": "2026-12-07T12:30:00+05:30"}
    monkeypatch.setattr(sentinel.dispatcher, "get_digests", lambda: [{
        "id": "legacy", "macro_cues": ["Sample market cue"],
    }, verified])

    assert sentinel.get_sentinel_digests() == {"digests": [verified]}


@pytest.mark.asyncio
async def test_routine_skips_publication_without_timestamped_market_data(monkeypatch):
    from core.sentinel import engine

    async def call_inline(function):
        return function()

    monkeypatch.setattr(engine.asyncio, "to_thread", call_inline)
    monkeypatch.setattr(engine.upstox_data, "get_market_indices", lambda: {})
    published = AsyncMock()
    monkeypatch.setattr(engine.dispatcher, "broadcast_ws", published)
    monkeypatch.setattr(engine.dispatcher, "save_digest", lambda row: pytest.fail("Invalid digest saved"))

    assert await SentinelEngine().run_routine("MIDDAY_PULSE") is None
    published.assert_not_awaited()
