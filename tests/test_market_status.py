from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from core.more_features import get_market_status

IST = ZoneInfo("Asia/Kolkata")


def test_christmas_holiday_2026():
    res = get_market_status(datetime(2026, 12, 25, 10, 0, 0, tzinfo=IST))
    assert res["status"] == "HOLIDAY"
    assert res["isOpen"] is False
    assert res["holidayName"] == "Christmas"
    assert "Christmas" in res["message"]
    assert res["nextOpen"] == "Mon, 28 Dec · 09:15 AM IST"


def test_weekend_saturday_closed():
    res = get_market_status(datetime(2026, 12, 26, 11, 0, 0, tzinfo=IST))
    assert res["status"] == "CLOSED"
    assert res["isOpen"] is False
    assert res["holidayName"] is None
    assert "Weekend" in res["message"]
    assert res["nextOpen"] == "Mon, 28 Dec · 09:15 AM IST"


def test_regular_trading_day_open():
    # Monday, Dec 28, 2026 at 10:30 IST
    res = get_market_status(datetime(2026, 12, 28, 10, 30, 0, tzinfo=IST))
    assert res["status"] == "OPEN"
    assert res["isOpen"] is True
    assert res["nextOpen"] is None
    assert res["marketOpen"] == "09:15 AM IST"
    assert res["marketClose"] == "03:30 PM IST"


def test_pre_market():
    res = get_market_status(datetime(2026, 12, 28, 9, 5, 0, tzinfo=IST))
    assert res["status"] == "PRE_MARKET"
    assert res["isOpen"] is False
    assert res["nextOpen"] == "Today · 09:15 AM IST"


def test_before_pre_market():
    res = get_market_status(datetime(2026, 12, 28, 8, 30, 0, tzinfo=IST))
    assert res["status"] == "CLOSED"
    assert res["isOpen"] is False
    assert res["nextOpen"] == "Today · 09:15 AM IST"


def test_after_hours():
    res = get_market_status(datetime(2026, 12, 28, 16, 0, 0, tzinfo=IST))
    assert res["status"] == "AFTER_HOURS"
    assert res["isOpen"] is False
    assert res["nextOpen"] == "Tue, 29 Dec · 09:15 AM IST"


def test_utc_timestamp_converted_to_ist():
    # 04:00 UTC == 09:30 IST (market open) on Monday Dec 28, 2026
    res = get_market_status(datetime(2026, 12, 28, 4, 0, 0, tzinfo=timezone.utc))
    assert res["status"] == "OPEN"
    assert res["isOpen"] is True
    assert "09:30:00 IST" in res["currentTime"]


def test_muhurat_special_session():
    # Sunday Nov 8, 2026 18:15-19:15 IST
    during = get_market_status(datetime(2026, 11, 8, 18, 30, 0, tzinfo=IST))
    assert during["status"] == "OPEN"
    assert during["isOpen"] is True
    assert "Muhurat" in during["message"]

    before = get_market_status(datetime(2026, 11, 8, 15, 0, 0, tzinfo=IST))
    assert before["status"] == "CLOSED"
    assert before["isOpen"] is False
    assert before["nextOpen"] == "Today · 06:15 PM IST"
