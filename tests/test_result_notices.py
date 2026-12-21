import pytest
from fastapi import HTTPException

from api import quarterly_results
from core import quarterly_results as source


def test_result_feed_distinguishes_results_from_meeting_notices(monkeypatch):
    reported = {
        "symbol": "TEST", "exchange": "NSE", "company": "Test Ltd",
        "subject": "Outcome of Board Meeting and Financial Results",
        "publishedAt": "2026-12-07T10:30:00+05:30",
        "pdfUrl": "https://nsearchives.nseindia.com/corporate/TEST.pdf",
    }
    meeting = {
        "symbol": "OTHER", "exchange": "NSE", "category": "Board Meeting Intimation",
        "subject": "To consider and approve financial results",
        "publishedAt": "2026-12-07T08:30:00+05:30", "pdfUrl": "javascript:alert(1)",
    }
    unrelated = {"symbol": "OTHER", "subject": "Notice of Annual General Meeting"}
    monkeypatch.setattr(source, "fetch_announcements", lambda: [meeting, reported, unrelated, reported])

    rows = quarterly_results.result_notices()["notices"]

    assert [row["kind"] for row in rows] == ["results_notice", "meeting_notice"]
    assert rows[0]["published_at"] == "2026-12-07T05:00:00+00:00"
    assert rows[0]["filing_url"] == reported["pdfUrl"]
    assert rows[1]["filing_url"] is None


def test_result_feed_distinguishes_empty_and_unavailable(monkeypatch):
    monkeypatch.setattr(source, "fetch_announcements", lambda: [])
    assert quarterly_results.result_notices()["notices"] == []
    monkeypatch.setattr(source, "fetch_announcements", lambda: None)
    with pytest.raises(HTTPException) as error:
        quarterly_results.result_notices()
    assert error.value.status_code == 503
