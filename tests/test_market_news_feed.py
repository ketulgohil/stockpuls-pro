import pytest
from fastapi import HTTPException

from api import news
from core.cache import MemoryCache


@pytest.fixture(autouse=True)
def empty_snapshot(monkeypatch):
    monkeypatch.setattr(news, "_last_available_news", MemoryCache())


def test_valid_empty_market_feed_is_not_an_outage(monkeypatch):
    monkeypatch.setattr(news, "fetch_market_news", lambda limit: [])
    monkeypatch.setattr(news, "_fetch_google_market_news", lambda: pytest.fail("Primary response is valid"))

    result = news._read_market_feed.__wrapped__()

    assert result["status"] == "current"
    assert result["items"] == []


def test_failed_providers_reuse_last_success_with_original_article_times(monkeypatch):
    original = {"title": "Verified headline", "published": "2026-12-07T09:15:00+05:30"}
    monkeypatch.setattr(news, "fetch_market_news", lambda limit: [original])
    fresh = news._read_market_feed.__wrapped__()
    monkeypatch.setattr(news, "fetch_market_news", lambda limit: None)
    monkeypatch.setattr(news, "_fetch_google_market_news", lambda: None)

    stale = news._read_market_feed.__wrapped__()

    assert stale["status"] == "stale"
    assert stale["updated_at"] == fresh["updated_at"]
    assert stale["items"] == [original]


def test_unavailable_market_feed_without_snapshot_returns_503(monkeypatch):
    monkeypatch.setattr(news, "fetch_market_news", lambda limit: None)
    monkeypatch.setattr(news, "_fetch_google_market_news", lambda: None)

    with pytest.raises(HTTPException) as exc:
        news._read_market_feed.__wrapped__()
    assert exc.value.status_code == 503


def test_rss_fallback_preserves_publisher_without_inventing_symbol(monkeypatch):
    monkeypatch.setattr(news, "fetch_market_news", lambda limit: None)
    monkeypatch.setattr(news, "_fetch", lambda url, timeout: b"""
      <rss><channel><item><title>Market update</title><source>Actual publisher</source>
      <link>https://example.com/story</link><pubDate>Mon, 07 Dec 2026 04:00:00 GMT</pubDate>
      </item></channel></rss>
    """)

    output = news._read_market_feed.__wrapped__()

    assert output["provider"] == "Google News India RSS"
    assert output["items"][0]["source"] == "Actual publisher"
    assert output["items"][0]["ticker"] is None
    assert output["items"][0]["time"] == "2026-12-07T04:00:00+00:00"
