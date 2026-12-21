import asyncio

from api import chart_history


def test_refresh_session_revalidates_live_chunk_and_reuses_recent_result(monkeypatch):
    monkeypatch.setattr(chart_history, "_chunks", chart_history.OrderedDict())
    monkeypatch.setattr(chart_history, "_requests", chart_history.deque())
    current_time = 100.0
    calls = []
    monkeypatch.setattr(chart_history, "monotonic", lambda: current_time)

    async def download(client, url):
        calls.append(url)
        return [len(calls)]

    monkeypatch.setattr(chart_history, "_download", download)
    monkeypatch.setattr(chart_history, "run_async", asyncio.run)
    args = (object(), "NSE_EQ|INE002A01018", "minutes", 5)
    assert chart_history._chunk(*args, "2026-12-03", "2026-12-03") == [1]
    assert chart_history._chunk(*args) == [2]
    current_time += 10
    assert chart_history._chunk(*args) == [2]
    assert chart_history._chunk(*args, refresh=True) == [3]
    assert chart_history._chunk(*args, refresh=True) == [3]
    assert chart_history._chunk(*args, "2026-12-03", "2026-12-03") == [1]
    assert len(calls) == 3


def test_chart_history_preserves_derivatives_open_interest(monkeypatch):
    from datetime import datetime, time, timedelta
    from types import SimpleNamespace

    day = datetime.now(chart_history.IST).date() - timedelta(days=2)
    start = datetime.combine(day, time(9, 15), chart_history.IST)
    end = start + timedelta(minutes=3)
    rows = [
        [start.isoformat(), 10, 12, 9, 11, 500, 1234],
        [(start + timedelta(minutes=1)).isoformat(), 11, 12, 10, 11, 400, 0],
        [(start + timedelta(minutes=2)).isoformat(), 11, 12, 10, 11, 400],
    ]
    monkeypatch.setattr(chart_history, "get_client", lambda: SimpleNamespace(resolve_instrument_key=lambda key: key))
    monkeypatch.setattr(chart_history, "_chunk", lambda *args, **kwargs: rows)

    derivatives = chart_history.chart_history("NSE_FO|12345", "1m", start, end, 10)
    assert [candle.get("open_interest") for candle in derivatives["candles"]] == [1234, 0, None]

    equity = chart_history.chart_history("NSE_EQ|INE002A01018", "1m", start, end, 10)
    assert all("open_interest" not in candle for candle in equity["candles"])
