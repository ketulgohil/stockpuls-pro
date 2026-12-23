"""Dynamic NIFTY 50 constituent fetcher using the official NSE archive CSV.

Falls back cleanly to the static ``NIFTY50_SYMBOLS`` list in ``core.data_fetcher``
if NSE is unreachable.
"""

from __future__ import annotations

import csv
import io
import time
from typing import Any, Dict, List

import httpx

NSE_NIFTY50_CSV_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv"
_CACHE_TTL_SECONDS = 24 * 60 * 60
_cache: Dict[str, Any] = {"fetched_at": 0.0, "data": None}


def fetch_live_nifty50(*, force_refresh: bool = False) -> Dict[str, Any]:
    """Return current NIFTY 50 constituents from NSE with 24-hour caching."""
    now = time.time()
    if (
        not force_refresh
        and _cache["data"] is not None
        and (now - _cache["fetched_at"]) < _CACHE_TTL_SECONDS
    ):
        return _cache["data"]

    try:
        resp = httpx.get(
            NSE_NIFTY50_CSV_URL,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10.0,
            follow_redirects=True,
        )
        if resp.status_code == 200 and resp.text.strip():
            reader = csv.DictReader(io.StringIO(resp.text.strip()))
            constituents: List[Dict[str, str]] = []
            for row in reader:
                sym = (row.get("Symbol") or "").strip().upper()
                if not sym:
                    continue
                constituents.append({
                    "symbol": f"{sym}.NS",
                    "name": (row.get("Company Name") or sym).strip(),
                    "industry": (row.get("Industry") or "").strip(),
                    "isin": (row.get("ISIN Code") or "").strip(),
                })
            if len(constituents) >= 45:
                result = {
                    "source": "nse_live",
                    "count": len(constituents),
                    "constituents": constituents,
                }
                _cache["data"] = result
                _cache["fetched_at"] = now
                return result
    except Exception:
        pass

    from core.data_fetcher import NIFTY50_SYMBOLS
    fallback = [
        {"symbol": s, "name": s.removesuffix(".NS"), "industry": "", "isin": ""}
        for s in NIFTY50_SYMBOLS
    ]
    return {
        "source": "fallback",
        "count": len(fallback),
        "constituents": fallback,
    }
