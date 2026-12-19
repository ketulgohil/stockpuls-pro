"""Read-only NSE constituent validation and Upstox five-minute data."""
import csv
import math
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx

from core.trader_core.calendar import IST
from core.upstox.client import UpstoxClient

NSE_LIST = "https://archives.nseindia.com/content/indices/ind_nifty50list.csv"


async def constituents(client, day):
    async with httpx.AsyncClient(timeout=15) as http:
        response = await http.get(NSE_LIST)
        response.raise_for_status()
    modified = parsedate_to_datetime(response.headers["last-modified"]).astimezone(IST).date()
    if not 0 <= (day - modified).days <= 5:
        raise ValueError(f"Unexpected NSE file date: {modified}")
    rows = list(csv.DictReader(response.text.lstrip("\ufeff").splitlines()))
    keys = {row["Symbol"]: "NSE_EQ|" + row["ISIN Code"] for row in rows if row["Series"] == "EQ"}
    if len(rows) != 50 or len(keys) != 50 or len(set(keys.values())) != 50:
        raise ValueError("Expected 50 distinct NSE cash equities")
    mismatches = [s for s, key in keys.items() if client.resolve_instrument_key(s) != key]
    if mismatches:
        raise ValueError("NSE instrument mismatch: " + ", ".join(mismatches))
    return modified.isoformat(), keys, {row["Symbol"]: row["Industry"] for row in rows}


class MarketData(UpstoxClient):
    async def get_candles(self, symbol, interval="5minute", to_date=None, from_date=None):
        if interval != "5minute" or not from_date or not to_date:
            raise ValueError("Experiment history requires dated five-minute candles")
        key = quote(self.resolve_instrument_key(symbol), safe="")
        base = "https://api.upstox.com/v3/historical-candle"
        today = datetime.now(IST).date().isoformat()
        if from_date == to_date == today:
            url = f"{base}/intraday/{key}/minutes/5"
        else:
            url = f"{base}/{key}/minutes/5/{to_date}/{from_date}"
        async with httpx.AsyncClient(timeout=12) as http:
            response = await http.get(url, headers=self._get_headers())
            response.raise_for_status()
        bars = []
        for row in response.json()["data"]["candles"]:
            stamp = datetime.fromisoformat(row[0]).astimezone(IST)
            if not from_date <= stamp.date().isoformat() <= to_date:
                continue
            if time(9, 15) <= stamp.time() < time(15, 30):
                bars.append(dict(timestamp=stamp.isoformat(), open=row[1], high=row[2],
                                 low=row[3], close=row[4], volume=row[5]))
        return sorted(bars, key=lambda b: b["timestamp"])


async def benchmark(client, day: date):
    bars = await client.get_candles("^NSEI", from_date=day.isoformat(), to_date=day.isoformat())
    start = datetime.combine(day, time(9, 15), tzinfo=IST)
    expected = [start + timedelta(minutes=5*i) for i in range(75)]
    if [datetime.fromisoformat(b["timestamp"]) for b in bars] != expected:
        raise ValueError("Incomplete NIFTY 50 session")
    prices = float(bars[0]["open"]), float(bars[-1]["close"])
    if not all(math.isfinite(p) and p > 0 for p in prices):
        raise ValueError("Invalid NIFTY 50 prices")
    return prices
