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
