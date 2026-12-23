from datetime import datetime, timedelta
from typing import Optional
import json
import re
import urllib.request
import urllib.error

from core import upstox_data
from core.data_fetcher import get_stock_info


DOWNSTOX_IPO_URL = "https://downstox.com/api/ipo/gmp"
DOWNSTOX_IPO_LIST_URL = "https://downstox.com/api/ipo"


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def _normalize_company_key(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    for suffix in ("limited", "ltd", "india"):
        if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
            cleaned = cleaned[: -len(suffix)]
    return cleaned


def _format_gmp(gmp) -> str:
    if isinstance(gmp, dict):
        gmp = gmp.get("gmp")
    if gmp is None:
        return "-"
    try:
        value = float(gmp)
    except (TypeError, ValueError):
        return "-"
    if value > 0:
        return f"+₹{int(value) if value.is_integer() else value}"
    if value < 0:
        return f"-₹{int(abs(value)) if abs(value).is_integer() else abs(value)}"
    return "₹0"


def _format_price_band(price_band) -> str:
    if price_band is None or price_band == "":
        return "TBA"
    if isinstance(price_band, (int, float)):
        return f"₹{price_band}"
    text = str(price_band).strip()
    text = re.sub(r"Rs\.?\s*", "₹", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+to\s+", " - ", text, flags=re.IGNORECASE)
    return text


def get_ipo_data() -> list[dict]:
    gmp_data = {}
    list_data = {}

    try:
        gmp_data = _fetch_json(DOWNSTOX_IPO_URL)
    except Exception as e:
        print(f"Error fetching IPO GMP data from Downstox: {e}")

    try:
        list_data = _fetch_json(DOWNSTOX_IPO_LIST_URL)
    except Exception as e:
        print(f"Error fetching IPO list data from Downstox: {e}")

    gmp_rows = gmp_data.get("rows") if gmp_data.get("success") else []
    gmp_by_key = {}
    for row in gmp_rows or []:
        key = _normalize_company_key(row.get("norm") or row.get("company") or "")
        if key:
            gmp_by_key[key] = row

    updated_at = list_data.get("updatedAt") or gmp_data.get("updatedAt")
    ipos: list[dict] = []
    seen_keys: set[str] = set()

    if list_data.get("success"):
        for bucket, default_status in (("open", "Open"), ("upcoming", "Upcoming"), ("closed", "Closed")):
            for row in list_data.get(bucket) or []:
                key = _normalize_company_key(row.get("company") or row.get("symbol") or "")
                if key:
                    seen_keys.add(key)
                raw_gmp = row.get("gmp")
                nested_gmp = raw_gmp if isinstance(raw_gmp, dict) else {}
                gmp_row = {**gmp_by_key.get(key, {}), **{k: v for k, v in nested_gmp.items() if v is not None}}

                gmp = nested_gmp.get("gmp") if isinstance(raw_gmp, dict) else raw_gmp
                if gmp is None:
                    gmp = gmp_row.get("gmp")
                gain_pct = gmp_row.get("gainPct")
                est_listing = gmp_row.get("estListing")
                open_date = row.get("openDate")
                close_date = row.get("closeDate")
                date_str = f"{open_date} - {close_date}" if open_date and close_date else (open_date or close_date or "TBA")
                sub_x = row.get("subscriptionX")

                ipos.append({
                    "name": row.get("company", "Unknown"),
                    "symbol": (row.get("symbol") or gmp_row.get("norm") or "").upper(),
                    "price_band": _format_price_band(row.get("priceBand") or gmp_row.get("priceBand")),
                    "lot_size": row.get("lotSize") or 0,
                    "min_investment": row.get("minInvestment"),
                    "face_value": row.get("faceValue"),
                    "issue_size": row.get("issueSizeShares") or 0,
                    "issue_size_text": (row.get("issueSizeText") or "").strip('"'),
                    "gmp": _format_gmp(gmp),
                    "gmp_pct": f"{gain_pct}%" if gain_pct is not None else "-",
                    "est_listing": f"₹{est_listing}" if est_listing is not None else "-",
                    "date": date_str,
                    "type": row.get("segment") or gmp_row.get("type") or "Mainboard",
                    "status": row.get("status") or default_status,
                    "registrar": row.get("registrar") or "TBA",
                    "last_updated": updated_at or row.get("status") or default_status,
                    "subscription": {"total": float(sub_x)} if sub_x is not None else None,
                })

    for row in gmp_rows or []:
        key = _normalize_company_key(row.get("norm") or row.get("company") or "")
        if key and key in seen_keys:
            continue
        gmp = row.get("gmp")
        est_listing = row.get("estListing")
        gain_pct = row.get("gainPct")
        status = row.get("status") or "Upcoming"

        ipos.append({
            "name": row.get("company", "Unknown"),
            "symbol": (row.get("norm") or "").upper(),
            "price_band": _format_price_band(row.get("priceBand")),
            "lot_size": 0,
            "min_investment": None,
            "face_value": None,
            "issue_size": 0,
            "issue_size_text": "",
            "gmp": _format_gmp(gmp),
            "gmp_pct": f"{gain_pct}%" if gain_pct is not None else "-",
            "est_listing": f"₹{est_listing}" if est_listing is not None else "-",
            "date": row.get("date") or "TBA",
            "type": row.get("type") or "Mainboard",
            "status": status,
            "registrar": "TBA",
            "last_updated": gmp_data.get("updatedAt") or status,
            "subscription": None,
        })

    return ipos


def get_stock_financials(symbol: str) -> dict:
    """Fundamentals sourced from Upstox via get_stock_info."""
    try:
        info = get_stock_info(symbol)
        if not info:
            return {"symbol": symbol, "error": "Could not fetch financials"}

        return {
            "symbol": symbol,
            "name": info.get("name", symbol),
            "marketCap": info.get("marketCap"),
            "enterpriseValue": None,
            "trailingPE": info.get("pe"),
            "forwardPE": None,
            "pegRatio": None,
            "priceToBook": info.get("pb"),
            "priceToSales": None,
            "dividendYield": info.get("dividendYield"),
            "profitMargins": None,
            "returnOnEquity": info.get("roe"),
            "returnOnAssets": None,
            "revenueGrowth": None,
            "earningsGrowth": None,
            "debtToEquity": None,
            "currentRatio": None,
            "quickRatio": None,
            "freeCashflow": None,
            "operatingCashflow": None,
            "totalRevenue": None,
            "totalDebt": None,
            "totalCash": None,
            "bookValue": info.get("bookValue"),
            "earningsPerShare": None,
            "revenuePerShare": None,
            "quarterlyRevenue": [],
        }
    except Exception as e:
        return {"error": str(e)}


def get_dividend_history(symbol: str) -> dict:
    """Dividend history is not available from Upstox / Downstox."""
    return {
        "symbol": symbol,
        "name": symbol.replace(".NS", ""),
        "dividendYield": None,
        "dividendRate": None,
        "exDividendDate": None,
        "payoutRatio": None,
        "history": [],
        "available": False,
        "error": "Dividend history is not available with the current data provider.",
    }


def get_market_status() -> dict:
    now = datetime.now()
    ist_offset = timedelta(hours=5, minutes=30)
    ist_time = now + ist_offset

    market_open = ist_time.replace(hour=9, minute=15, second=0, microsecond=0)
    market_close = ist_time.replace(hour=15, minute=30, second=0, microsecond=0)
    pre_market_start = ist_time.replace(hour=9, minute=0, second=0, microsecond=0)

    is_weekday = ist_time.weekday() < 5

    if not is_weekday:
        status = "CLOSED"
        message = "Market closed (Weekend)"
    elif market_open <= ist_time <= market_close:
        status = "OPEN"
        message = "Market is open for trading"
    elif pre_market_start <= ist_time < market_open:
        status = "PRE_MARKET"
        message = "Pre-market session"
    elif ist_time > market_close:
        status = "AFTER_HOURS"
        message = "Market closed for today"
    else:
        status = "CLOSED"
        message = "Market opens at 9:15 AM IST"

    return {
        "status": status,
        "message": message,
        "currentTime": ist_time.strftime("%Y-%m-%d %H:%M:%S IST"),
        "marketOpen": "09:15 AM IST",
        "marketClose": "03:30 PM IST"
    }


def get_economic_calendar() -> list[dict]:
    today = datetime.now()
    events = []

    rbi_dates = [
        ("2026-10-01", "RBI Monetary Policy Decision", "High", "Rate decision"),
        ("2026-12-01", "RBI Policy Review", "High", "-"),
        ("2027-02-01", "Union Budget 2027", "High", "-"),
        ("2027-04-01", "RBI Policy Review", "High", "-"),
    ]

    for date_str, event, importance, expected in rbi_dates:
        event_date = datetime.strptime(date_str, "%Y-%m-%d")
        if event_date >= today:
            events.append({
                "date": date_str,
                "event": event,
                "importance": importance,
                "expected": expected,
                "daysUntil": (event_date - today).days,
            })

    monthly_events = [
        ("CPI Inflation", "High", "3.5-4.5%"),
        ("IIP Data", "Medium", "3.0-4.0%"),
        ("GST Collections", "Medium", "₹1.6-1.8 Lakh Cr"),
        ("Trade Deficit Data", "Medium", "-"),
    ]

    from datetime import timedelta
    for i in range(1, 6):
        month = today.month + i
        year = today.year + (month - 1) // 12
        month = ((month - 1) % 12) + 1
        for event_name, importance, expected in monthly_events:
            events.append({
                "date": f"{year}-{month:02d}-15",
                "event": f"{event_name} ({datetime(year, month, 1).strftime('%b %Y')})",
                "importance": importance,
                "expected": expected,
                "daysUntil": (datetime(year, month, 15) - today).days,
            })

    events.sort(key=lambda x: x["daysUntil"])
    return [e for e in events if e["daysUntil"] >= 0][:15]
