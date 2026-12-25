import json
from datetime import date, timedelta

import pytest

from core.intraday.replay import (
    SESSION_SLOTS,
    STRATEGY_ORDER,
    daily_record,
    run_replay,
)

OPEN_MIN = 9 * 60 + 15


def business_days(start, count):
    days, current = [], start
    while len(days) < count:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def daily_rows(start, count, base=100.0):
    return [(day.isoformat(), base, 100_000) for day in business_days(start, count)]


def next_business_day(day):
    current = day + timedelta(days=1)
    while current.weekday() >= 5:
        current += timedelta(days=1)
    return current


def timestamp(session, slot):
    minutes = OPEN_MIN + 5 * slot
    return "%sT%02d:%02d:00+05:30" % (session, minutes // 60, minutes % 60)


def session_bars(session, rows):
    """rows: list of (open, high, low, close, volume) for slots 0..n-1."""
    bars = {}
    for slot, (open_price, high, low, close, volume) in enumerate(rows):
        bars[slot] = {
            "timestamp": timestamp(session, slot), "slot": slot,
            "open": open_price, "high": high, "low": low,
            "close": close, "volume": volume,
        }
    return bars


def flat_bars(session, price=100.0, count=SESSION_SLOTS):
    return session_bars(session, [(price, price + 0.5, price - 0.5, price, 100_000)] * count)


def breakout_fixture():
    """A breakout daily record plus a session that confirms and fills it."""
    days = business_days(date(2026, 10, 1), 34)
    rows = [(day.isoformat(), 110.0, 100_000) for day in days[:-1]]
    rows.append((days[-1].isoformat(), 130.0, 100_000))
    trade_day = next_business_day(days[-1])
    session = trade_day.isoformat()
    bars = session_bars(session, [
        (130.0, 131.0, 129.5, 130.5, 100_000),   # signal bar
        (131.0, 131.4, 130.8, 131.2, 100_000),   # fill bar, then drift up
    ] + [(131.2 + 0.1 * i, 131.6 + 0.1 * i, 131.0 + 0.1 * i, 131.4 + 0.1 * i, 100_000)
         for i in range(SESSION_SLOTS - 2)])
    return rows, session, bars


def test_daily_record_uses_only_candles_before_the_session():
    rows = daily_rows(date(2026, 10, 1), 31, base=100.0)
    session = next_business_day(date.fromisoformat(rows[-1][0])).isoformat()
    # A future candle that would dominate every level if it leaked in.
    leaked = rows + [("2099-01-01", 999.0, 999_999_999)]

    record = daily_record("TEST.NS", session, leaked)

    assert record["session_date"] == rows[-1][0]
    assert record["reference_levels"]["close"] == 100.0
    assert record["reference_levels"]["high20"] == 100.0
    assert record["liquidity"]["price"] == 100.0


def test_missing_history_is_reported_not_guessed():
    record = daily_record("TEST.NS", "2026-11-10", [("2026-11-09", 100.0, 100_000)])

    assert record["status"] == "short_history"
    assert record["setup_tags"] == []
    assert "completed candles" in record["reason"]


def test_confirmation_fills_at_the_next_bar_open():
    rows, session, bars = breakout_fixture()
    result = run_replay(
        {"TEST.NS": {session: bars}},
        {"TEST.NS": rows},
        strategies=["breakout_20d"],
        slippage=0.0005,
    )

    report = result["strategies"]["breakout_20d"]
    assert report["fills"] == 1
    assert report["skips"] == 0
    assert "already_signaled" not in report["skip_reasons"]
    trade = report["trades"][0]
    assert trade["signal_slot"] == 0
    assert trade["signal_time"] == timestamp(session, 0)
    assert trade["fill_slot"] == 1
    assert trade["fill_time"] == timestamp(session, 1)
    assert trade["entry"] == pytest.approx(131.0 * 1.0005)
    assert trade["level"] == 110.0
    assert trade["gross_pnl"] == pytest.approx((trade["exit_price"] - trade["entry"]) * trade["qty"], abs=0.01)
    assert report["estimated_costs"] > 0
    assert report["net_pnl"] == pytest.approx(report["gross_pnl"] - report["estimated_costs"], abs=0.05)
    assert report["max_drawdown"] >= 0


def test_a_bar_touching_stop_and_target_resolves_as_a_stop():
    rows, session, _ = breakout_fixture()
    bars = session_bars(session, [
        (130.0, 131.0, 129.5, 130.5, 100_000),   # signal bar, stop = 129.5
        (131.0, 140.0, 120.0, 130.0, 100_000),   # touches both
    ] + [(130.0, 130.5, 129.8, 130.0, 100_000)] * (SESSION_SLOTS - 2))
    result = run_replay(
        {"TEST.NS": {session: bars}}, {"TEST.NS": rows},
        strategies=["breakout_20d"], slippage=0.0005,
    )

    trade = result["strategies"]["breakout_20d"]["trades"][0]
    assert trade["outcome"] == "STOP_LOSS_HIT"
    assert trade["exit_price"] == pytest.approx(129.5 * (1 - 0.0005))
    assert trade["net_pnl"] < 0


def test_a_fill_below_the_confirmation_level_is_skipped():
    rows, session, _ = breakout_fixture()
    bars = session_bars(session, [
        (130.0, 131.0, 129.5, 130.5, 100_000),
        (105.0, 106.0, 104.0, 105.5, 100_000),   # gapped back under 110
    ] + [(105.5, 106.0, 105.0, 105.5, 100_000)] * (SESSION_SLOTS - 2))
    result = run_replay(
        {"TEST.NS": {session: bars}}, {"TEST.NS": rows},
        strategies=["breakout_20d"],
    )

    report = result["strategies"]["breakout_20d"]
    assert report["fills"] == 0
    assert report["skip_reasons"]["fill_below_level"] >= 1


def test_overlapping_confirmation_tags_do_not_fill_the_same_symbol_twice():
    rows, session, bars = breakout_fixture()
    # A dip and then a jump satisfies the MA20 reclaim rule as well.
    base = [(day, 110.0, 100_000) for day, _, _ in rows[:-1]]
    base[-1] = (base[-1][0], 90.0, 100_000)
    rows = base + [(rows[-1][0], 130.0, 100_000)]
    result = run_replay(
        {"TEST.NS": {session: bars}}, {"TEST.NS": rows},
        strategies=["breakout_20d", "reclaim_ma20"],
    )

    for report in result["strategies"].values():
        assert report["fills"] <= 1
    assert result["strategies"]["breakout_20d"]["fills"] == 1
    assert result["strategies"]["reclaim_ma20"]["fills"] == 1


def test_every_strategy_reports_the_comparison_fields():
    rows, session, bars = breakout_fixture()
    result = run_replay({"TEST.NS": {session: bars}}, {"TEST.NS": rows})

    assert [row["strategy"] for row in result["comparison"]] == list(STRATEGY_ORDER)
    for row in result["comparison"]:
        assert set(row) >= {
            "strategy", "label", "fills", "skips", "gross_pnl",
            "estimated_costs", "net_pnl", "win_rate", "profit_factor",
            "avg_r", "max_drawdown",
        }
    assert result["starting_capital"] == 50_000.0
    assert result["session_count"] == 1
    assert result["notes"]["stop_and_target_same_bar"].startswith("Resolved as stop first")
    # The API returns this payload directly, so it must contain no inf/NaN.
    json.dumps(result, allow_nan=False)


def test_replay_rejects_unknown_strategies_and_negative_slippage():
    rows, session, bars = breakout_fixture()
    with pytest.raises(ValueError, match="unknown strategies"):
        run_replay({"TEST.NS": {session: bars}}, {"TEST.NS": rows}, strategies=["nope"])
    with pytest.raises(ValueError, match="slippage"):
        run_replay({"TEST.NS": {session: bars}}, {"TEST.NS": rows}, slippage=-0.1)


def test_oversold_only_records_stay_on_the_watchlist():
    days = business_days(date(2026, 10, 1), 34)
    # A long slide leaves RSI under 30 with no up day, so only the oversold tag.
    closes = [100.0 - 0.9 * i for i in range(34)]
    rows = [(day.isoformat(), close, 100_000) for day, close in zip(days, closes)]
    session = next_business_day(days[-1]).isoformat()
    record = daily_record("TEST.NS", session, rows)
    assert "oversold" in record["setup_tags"]
    assert "oversold_bounce" not in record["setup_tags"]

    result = run_replay(
        {"TEST.NS": {session: flat_bars(session, price=72.0)}},
        {"TEST.NS": rows},
        strategies=["oversold_bounce"],
    )
    report = result["strategies"]["oversold_bounce"]
    assert report["fills"] == 0
    assert report["watchlist"] == 1


def test_replay_endpoint_delegates_and_saves_a_summary(monkeypatch):
    from api import timemachine

    captured = {}

    def fake_build(symbols, bars_fetch, daily_fetch, from_date=None, to_date=None):
        captured["symbols"] = symbols
        captured["window"] = (from_date, to_date)
        return {"TEST": {}}, {"TEST": []}

    def fake_run(sessions, daily, **kwargs):
        captured["kwargs"] = kwargs
        return {
            "instruments": ["TEST"], "session_count": 1, "comparison": [],
            "notes": {"fills": "next bar"}, "starting_capital": 50_000.0,
        }

    monkeypatch.setattr(timemachine, "build_market_data", fake_build)
    monkeypatch.setattr(timemachine, "run_replay", fake_run)
    monkeypatch.setattr(timemachine, "_save_tm", lambda doc: captured.setdefault("saved", doc))

    request = timemachine.StrategyReplayRequest(
        symbols=["TEST.NS"], strategies=["breakout_20d"],
        from_date="2026-11-01", to_date="2026-12-01",
    )
    result = timemachine.timemachine_replay(request, auth=True)

    assert result["session_count"] == 1
    assert captured["symbols"] == ["TEST.NS"]
    assert captured["window"] == ("2026-11-01", "2026-12-01")
    assert captured["kwargs"]["starting_capital"] == 50_000.0
    assert captured["kwargs"]["strategies"] == ["breakout_20d"]
    assert captured["saved"]["created_by"] == "paper-trial-replay"


def test_replay_endpoint_rejects_a_backwards_date_window(monkeypatch):
    from fastapi import HTTPException
    from api import timemachine

    request = timemachine.StrategyReplayRequest(
        from_date="2026-12-01", to_date="2026-11-01",
    )
    with pytest.raises(HTTPException) as error:
        timemachine.timemachine_replay(request, auth=True)
    assert error.value.status_code == 400
    assert "from_date" in error.value.detail


def test_market_data_requests_bounded_history_and_excludes_incomplete_candles():
    from datetime import datetime

    from core.intraday.replay import build_market_data
    from core.trader_core import Candle, IST

    windows = []

    def bars(symbol, start, end):
        windows.append((start.date(), end.date()))
        return [
            Candle(start, 100, 101, 99, 100, 1_000),
            Candle(start + timedelta(minutes=5), 100, 101, 99, 100, 1_000, is_complete=False),
        ]

    def daily(symbol, interval, start, end):
        assert interval == "day"
        assert start.date() == date(2025, 9, 3)
        assert end.date() == date(2026, 2, 2)
        stamp = datetime(2025, 12, 31, tzinfo=IST)
        return [Candle(stamp, 100, 101, 99, 100, 100_000)]

    sessions, daily_rows_by_symbol = build_market_data(
        ["TEST.NS"], bars, daily, from_date="2026-01-01", to_date="2026-02-02")
    assert windows == [(date(2026, 1, 1), date(2026, 1, 25)), (date(2026, 1, 26), date(2026, 2, 2))]
    assert list(sessions["TEST"]["2026-01-01"]) == [0]
    assert daily_rows_by_symbol["TEST"] == [("2025-12-31", 100.0, 100_000)]


def test_walk_forward_uses_disjoint_windows_and_reports_coverage():
    days = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19"]
    result = run_replay(
        {"TEST": {day: flat_bars(day) for day in days}},
        {}, strategies=["orb"], split_ratio=0.5, embargo_sessions=1,
    )

    split = result["walk_forward"]
    assert split["in_sample"]["sessions"] == days[:2]
    assert split["out_of_sample"]["sessions"] == days[-1:]
    assert split["embargo_sessions"] == 1
    assert split["out_of_sample"]["comparison"][0]["strategy"] == "orb"
    assert result["sessions_by_symbol"] == {"TEST": days}
    summary = result["validation_summary"]
    assert summary["split_disjoint"] is True
    assert summary["in_sample_range"] == {"start_date": "2026-11-16", "end_date": "2026-11-17"}
    assert summary["out_of_sample_range"] == {"start_date": "2026-11-19", "end_date": "2026-11-19"}
    assert summary["embargo_sessions"] == 1
    assert len(summary["data_hash"]) == 64


def test_replay_counts_stale_daily_candle_as_skip(monkeypatch):
    rows, session, bars = breakout_fixture()
    monkeypatch.setattr(
        "core.intraday.replay.preceding_session", lambda day: date.fromisoformat(rows[-1][0]))
    result = run_replay(
        {"TEST": {session: bars}}, {"TEST": rows[:-1]}, strategies=["breakout_20d"])

    report = result["strategies"]["breakout_20d"]
    assert report["fills"] == 0
    assert report["skip_reasons"] == {"stale_data": 1}
