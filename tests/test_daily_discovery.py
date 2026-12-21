from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from core.intraday.daily_discovery import (
    DailyDiscovery,
    evaluate_daily,
    last_completed_session,
)
from core.trader_core.calendar import IST

SESSION = date(2026, 12, 4)  # Friday
NEXT_SESSION = date(2026, 12, 7)  # Monday


class Calendar:
    def __init__(self, trading_days):
        self.trading_days = set(trading_days)

    def is_trading_day(self, day):
        return day in self.trading_days


def frame(closes, start=SESSION - timedelta(days=29), volumes=None):
    dates = [start + timedelta(days=index) for index in range(len(closes))]
    volumes = volumes or [250_000] * len(closes)
    return pd.DataFrame(
        {"Close": closes, "Volume": volumes},
        index=[day.isoformat() for day in dates],
    )


SETUP_CLOSES = {
    "breakout_20d": [100.0] * 29 + [121.0],
    "bull_flag": [100.0] * 24 + [115.0] + [114.0, 114.5, 114.2, 114.6, 114.3],
    "reclaim_ma20": [100.0] * 28 + [90.0, 110.0],
    "oversold": [100.0 - index for index in range(30)],
    "oversold_bounce": [100.0 - index for index in range(29)] + [73.0],
}


@pytest.mark.parametrize("tag", sorted(SETUP_CLOSES))
def test_all_five_daily_setups_are_detected(tmp_path, tag):
    now = datetime(2026, 12, 7, 8, 0, tzinfo=IST)
    discovery = DailyDiscovery(
        tmp_path / "discovery.json",
        symbols=["TEST.NS"],
        fetch=lambda symbol, period, interval: frame(SETUP_CLOSES[tag]),
    )
    review = discovery.run(now, calendar=Calendar([SESSION, NEXT_SESSION]))

    assert review["status"] == "scanned"
    assert review["last_session_date"] == SESSION.isoformat()
    setup = review["setups"][0]
    assert setup["symbol"] == "TEST"
    assert tag in setup["setup_tags"]
    assert setup["status"] == "setup"
    assert setup["reason"] is None
    assert setup["reference_levels"]["close"] == pytest.approx(SETUP_CLOSES[tag][-1])
    if tag == "bull_flag":
        assert setup["reference_levels"]["consolidation_high"] == 114.6
        assert setup["reference_levels"]["consolidation_low"] == 114.0
    assert setup["liquidity"] == {
        "price": SETUP_CLOSES[tag][-1], "volume": 250_000,
        "min_price": 50.0, "min_volume": 100_000,
    }


def test_partial_current_session_candle_is_ignored_before_close():
    now = datetime(2026, 12, 7, 10, 0, tzinfo=IST)
    closes = [100.0] * 30 + [121.0] + [999.0] * 2  # trailing rows are today's partial candle
    record = evaluate_daily(
        "TEST", frame(closes, start=SESSION - timedelta(days=30)), SESSION, now,
    )

    assert record["status"] == "setup"
    assert record["reference_levels"]["close"] == 121.0
    assert "breakout_20d" in record["setup_tags"]
    assert record["session_date"] == SESSION.isoformat()
    assert record["liquidity"]["price"] == 121.0


def test_rerun_is_idempotent_and_does_not_refetch_a_complete_session(tmp_path):
    calls = []

    def fetch(symbol, period, interval):
        calls.append(symbol)
        return frame(SETUP_CLOSES["breakout_20d"])

    now = datetime(2026, 12, 7, 8, 0, tzinfo=IST)
    discovery = DailyDiscovery(tmp_path / "discovery.json", symbols=["TEST.NS"], fetch=fetch)
    calendar = Calendar([SESSION, NEXT_SESSION])

    first = discovery.run(now, calendar=calendar)
    second = discovery.run(now, calendar=calendar)

    assert calls == ["TEST.NS"]
    assert first["last_session_date"] == second["last_session_date"]
    assert len(discovery.state["runs"]) == 1
    assert second["status"] == "scanned"
    assert second["complete"] is True
    assert len(second["candidates"]) == 1
    assert len(second["setups"]) == 1


def test_each_skip_has_an_explicit_status_and_reason(tmp_path):
    now = datetime(2026, 12, 7, 8, 0, tzinfo=IST)
    flat = [100.0] * 30
    frames = {
        "MISSING": None,
        "STALE": frame(flat, start=SESSION - timedelta(days=30)),
        "SHORT": frame([100.0] * 20, start=SESSION - timedelta(days=19)),
        "ILLIQUID": frame([10.0] * 30),
        "THIN": frame(flat, volumes=[100] * 30),
        "NO_SETUP": frame(flat),
    }
    discovery = DailyDiscovery(
        tmp_path / "discovery.json",
        symbols=list(frames),
        fetch=lambda symbol, period, interval: frames[symbol],
    )
    review = discovery.run(now, calendar=Calendar([SESSION, NEXT_SESSION]))
    records = {row["symbol"]: row for row in review["candidates"]}

    assert records["MISSING"]["status"] == "missing_data"
    assert "No daily candles" in records["MISSING"]["reason"]
    assert records["STALE"]["status"] == "stale_data"
    assert SESSION.isoformat() in records["STALE"]["reason"]
    assert records["SHORT"]["status"] == "short_history"
    assert "need 30" in records["SHORT"]["reason"]
    assert records["ILLIQUID"]["status"] == "illiquid"
    assert "price floor" in records["ILLIQUID"]["reason"]
    assert records["THIN"]["status"] == "illiquid"
    assert "volume" in records["THIN"]["reason"]
    assert records["NO_SETUP"]["status"] == "no_setup"
    assert records["NO_SETUP"]["reason"] == "No daily setup tag"
    assert review["counts"]["requested"] == 6
    assert review["counts"]["setup"] == 0


def test_completed_session_selection_uses_calendar_and_close_time():
    calendar = Calendar([SESSION, NEXT_SESSION])

    assert last_completed_session(datetime(2026, 12, 7, 9, 0, tzinfo=IST), calendar) == SESSION
    assert last_completed_session(datetime(2026, 12, 7, 16, 0, tzinfo=IST), calendar) == NEXT_SESSION
    assert last_completed_session(datetime(2026, 12, 6, 12, 0, tzinfo=IST), calendar) == SESSION


def test_stale_provider_data_stays_retryable(tmp_path):
    now = datetime(2026, 12, 7, 16, 0, tzinfo=IST)  # after close; session is NEXT_SESSION
    fresh = frame([100.0] * 29 + [121.0], start=NEXT_SESSION - timedelta(days=29))
    stale = frame([100.0] * 30, start=NEXT_SESSION - timedelta(days=31))
    response = {"frame": stale}
    calls = []

    def fetch(symbol, period, interval):
        calls.append(symbol)
        return response["frame"]

    discovery = DailyDiscovery(tmp_path / "discovery.json", symbols=["TEST"], fetch=fetch)
    calendar = Calendar([SESSION, NEXT_SESSION])

    first = discovery.run(now, calendar=calendar)
    assert first["status"] == "awaiting_session_data"
    assert first["complete"] is False
    assert first["counts"]["stale_data"] == 1

    discovery.run(now + timedelta(minutes=1), calendar=calendar)
    assert len(calls) == 1
    assert discovery.review()["status"] == "retry_pending"

    response["frame"] = fresh
    retried = discovery.run(now + timedelta(minutes=6), calendar=calendar)
    assert len(calls) == 2
    assert retried["status"] == "scanned"
    assert retried["complete"] is True
    assert retried["setups"][0]["symbol"] == "TEST"


def test_stored_runs_are_pruned_and_reviewable_by_session(tmp_path):
    now = datetime(2026, 12, 7, 8, 0, tzinfo=IST)
    discovery = DailyDiscovery(
        tmp_path / "discovery.json",
        symbols=["TEST"],
        fetch=lambda symbol, period, interval: frame(SETUP_CLOSES["breakout_20d"]),
    )
    discovery.run(now, calendar=Calendar([SESSION, NEXT_SESSION]))
    for index in range(70):
        key = "2025-%02d-%02d" % (index // 28 + 1, index % 28 + 1)
        discovery.state["runs"][key] = {"session_date": key, "counts": {}, "candidates": {}}
    discovery._prune()
    assert len(discovery.state["runs"]) == 60
    assert "2025-01-01" not in discovery.state["runs"]

    old = discovery.review("2025-01-02")
    assert old["candidates"] == []
    assert discovery.review("1999-01-01")["last_session_date"] == "1999-01-01"
