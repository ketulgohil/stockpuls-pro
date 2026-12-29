"""Bounded candle retrieval for the chart workspace."""

from collections import OrderedDict, deque
from datetime import date, datetime, timedelta
from threading import Lock
from time import monotonic
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException

from core.upstox_data import get_client, run_async

IST = ZoneInfo("Asia/Kolkata")
RESOLUTIONS = {
    **{f"{n}m": ("minutes", n, 28 if n <= 15 else 84) for n in (1, 3, 5, 15, 30)},
    **{f"{n}h": ("hours", n, 84) for n in (1, 2, 4)},
    "1d": ("days", 1, 3650),
    "1wk": ("weeks", 1, 3650),
    "1mo": ("months", 1, 3650),
}
_chunks = OrderedDict()
_requests = deque()
_lock = Lock()
_SESSION_REFRESH_COOLDOWN = 2


async def _download(client, url):
    async with httpx.AsyncClient(timeout=10) as session:
        response = await session.get(url, headers=client._get_headers())
        response.raise_for_status()
        return response.json()["data"]["candles"]


def _chunk(client, instrument, unit, interval, start=None, end=None, *, refresh=False):
    key = (instrument, unit, interval, start, end)
    with _lock:
        now = monotonic()
        request_started = now
        cached = _chunks.get(key)
        if cached and cached[0] > now and (not refresh or now - cached[2] < _SESSION_REFRESH_COOLDOWN):
            _chunks.move_to_end(key)
            return cached[1]
        while _requests and _requests[0] <= now - 60:
            _requests.popleft()
        if len(_requests) >= 60 or sum(t > now - 1 for t in _requests) >= 10:
            raise HTTPException(429, "Candle request limit reached", headers={"Retry-After": "60"})
        _requests.append(now)

    base = "https://api.upstox.com/v3/historical-candle"
    path = f"{quote(instrument, safe='')}/{unit}/{interval}"
    url = f"{base}/{path}/{end}/{start}" if start else f"{base}/intraday/{path}"
    try:
        rows = run_async(_download(client, url))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(429, "Upstox candle request limit reached", headers={"Retry-After": "60"}) from exc
        raise HTTPException(502, "Upstox could not return candles") from exc
    except (httpx.RequestError, ValueError, KeyError) as exc:
        raise HTTPException(502, "Upstox could not return candles") from exc
    with _lock:
        cached = _chunks.get(key)
        if cached and cached[2] > request_started:
            return cached[1]
        _chunks[key] = (monotonic() + 60, rows, request_started)
        _chunks.move_to_end(key)
        if len(_chunks) > 128:
            _chunks.popitem(last=False)
    return rows


def chart_history(symbol, resolution, start, end, limit, *, refresh_session=False):
    if resolution not in RESOLUTIONS:
        raise HTTPException(422, "Unsupported candle resolution")
    if not start or not end or start.utcoffset() is None or end.utcoffset() is None:
        raise HTTPException(422, "Supply timezone aware from and to timestamps")
    start, end = start.astimezone(IST), end.astimezone(IST)
    now = datetime.now(IST)
    if start >= end or end - start > timedelta(days=3650) or start > now:
        raise HTTPException(422, "Choose an ordered range of up to 3650 days starting in the past")
    unit, interval, days = RESOLUTIONS[resolution]
    from core import twelvedata
    if twelvedata.is_twelvedata_symbol(symbol):
        try:
            return twelvedata.get_candles(
                symbol,
                resolution=resolution,
                start=start,
                end=end,
                limit=limit,
                refresh=refresh_session,
            )
        except twelvedata.TwelveDataError as exc:
            headers = {"Retry-After": "60"} if exc.status_code == 429 else None
            raise HTTPException(exc.status_code, str(exc), headers=headers) from exc

    client = get_client()
    instrument = client.resolve_instrument_key(symbol)
    if not instrument:
        raise HTTPException(404, "Instrument not found")
    candles = {}
    segment = instrument.split("|")[0]

    def collect(rows):
        for row in rows:
            time = datetime.fromisoformat(row[0]).astimezone(IST)
            if start <= time < end:
                candles[time] = dict(time=time.isoformat(), open=row[1], high=row[2],
                                     low=row[3], close=row[4], volume=row[5])
                if len(row) > 6 and segment in {"NSE_FO", "BSE_FO", "MCX_FO"}:
                    candles[time]["open_interest"] = row[6]

    today = now.date()
    session_error = None
    if (end - timedelta(microseconds=1)).date() >= today and unit in ("minutes", "hours", "days"):
        try:
            collect(_chunk(client, instrument, unit, interval, refresh=refresh_session))
        except HTTPException as exc:
            if refresh_session:
                raise
            # A failed current session request can still leave completed candles available.
            session_error = exc
    last = min((end - timedelta(microseconds=1)).date(), today if unit in ("weeks", "months") else today - timedelta(days=1))
    earliest = date(2022 if unit in ("minutes", "hours") else 2000, 1, 1)
    first_day = max(start.date(), earliest)
    for _ in range(6):
        if last < first_day or len(candles) > limit:
            break
        first = max(first_day, last - timedelta(days=days - 1))
        refresh_current_period = refresh_session and unit in ("weeks", "months") and last == today
        collect(_chunk(client, instrument, unit, interval, first, last, refresh=refresh_current_period))
        last = first - timedelta(days=1)

    if session_error and not candles:
        raise session_error

    times = sorted(candles)
    page = times[-limit:]
    next_to = None
    if len(times) > limit:
        next_to = page[0].isoformat()
    elif last >= first_day:
        next_to = datetime.combine(last + timedelta(days=1), datetime.min.time(), IST).isoformat()
    return {
        "symbol": symbol,
        "exchange": segment.split("_")[0],
        "resolution": resolution,
        "timezone": IST.key,
        "data_as_of": page[-1].isoformat() if page else None,
        "next_to": next_to,
        "candles": [candles[time] for time in page],
    }
