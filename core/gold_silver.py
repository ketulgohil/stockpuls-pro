from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from threading import Lock
from time import monotonic
from typing import Optional
from urllib.request import urlopen


GOLD_UNAVAILABLE_ERROR = "Spot gold data is not available with the current data provider."
METALS_UNAVAILABLE_ERROR = "Spot metals data is not available with the current data provider."

_METALS = (
    ("XAU", "Gold", "troy ounce"),
    ("XAG", "Silver", "troy ounce"),
    ("XPT", "Platinum", "troy ounce"),
    ("XPD", "Palladium", "troy ounce"),
    ("HG", "Copper", None),
)
_CACHE_SECONDS = 30
_CACHE_LOCK = Lock()
_cached_until = 0.0
_cached_quotes = {}


def _fetch_metal(metal, previous):
    symbol, name, unit = metal
    base = {"symbol": symbol, "name": name, "currency": "USD", "unit": unit}
    try:
        with urlopen(f"https://api.gold-api.com/price/{symbol}", timeout=5) as response:
            data = json.load(response)
        price = data["price"]
        updated = datetime.fromisoformat(data["updatedAt"])
        if (data.get("symbol") != symbol or data.get("currency") != "USD"
                or type(price) not in (float, int) or not math.isfinite(price) or price <= 0
                or updated.utcoffset() is None):
            raise ValueError("Invalid metal quote")
        updated_at = updated.astimezone(timezone.utc).isoformat()
        if previous.get("updatedAt", "") > updated_at:
            return {**previous, "stale": True}
        return {**base, "price": price, "updatedAt": updated_at, "available": True}
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        if previous.get("available"):
            return {**previous, "stale": True}
        return {**base, "available": False, "error": f"{name} price unavailable from Gold API."}


def get_metals_prices():
    global _cached_until, _cached_quotes
    with _CACHE_LOCK:
        if monotonic() >= _cached_until:
            with ThreadPoolExecutor(max_workers=len(_METALS)) as pool:
                quotes = pool.map(lambda metal: _fetch_metal(metal, _cached_quotes.get(metal[0], {})), _METALS)
                _cached_quotes = {quote["symbol"]: quote for quote in quotes}
            _cached_until = monotonic() + _CACHE_SECONDS
        now = datetime.now(timezone.utc)
        return [
            {**quote, "stale": bool(quote.get("stale")) or (
                quote["available"] and (now - datetime.fromisoformat(quote["updatedAt"])).total_seconds() > 300
            )}
            for quote in _cached_quotes.values()
        ]


def get_gold_prices() -> dict:
    return get_metals_prices()[0]


def get_silver_prices() -> dict:
    return get_metals_prices()[1]


def get_gold_etfs() -> list[dict]:
    # No free spot-metals/ETF source is wired into the current data provider.
    return []


def get_gold_nifty_ratio() -> dict:
    return {
        "available": False,
        "error": METALS_UNAVAILABLE_ERROR,
    }


def calculate_gold_value(weight_grams: float, purity: str = "24K") -> dict:
    purity_map = {
        "24K": 0.999,
        "22K": 0.916,
        "18K": 0.750,
        "14K": 0.585,
    }

    return {
        "available": False,
        "weight_grams": weight_grams,
        "purity": purity,
        "purity_factor": purity_map.get(purity, 0.999),
        "error": GOLD_UNAVAILABLE_ERROR,
    }
