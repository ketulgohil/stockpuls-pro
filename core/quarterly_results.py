from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from core.data_fetcher import get_stock_info
from core.downstox import fetch_announcements


TOP_STOCKS = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "HINDUNILVR",
    "SBIN", "BHARTIARTL", "ITC", "KOTAKBANK", "LT", "AXISBANK",
    "BAJFINANCE", "MARUTI", "TITAN", "SUNPHARMA", "ASIANPAINT", "WIPRO",
    "TMPV", "HCLTECH", "ULTRACEMCO", "NTPC", "POWERGRID", "ONGC",
    "TATASTEEL", "JSWSTEEL", "ADANIPORTS", "TECHM", "INDUSINDBK", "DRREDDY"
]


def get_upcoming_results() -> list:
    """Earnings calendar is not available from Upstox / Downstox."""
    return []


_RESULTS = re.compile(r"\b(?:financial\s+results?|quarterly\s+results?|integrated\s+filing[\s–—-]+financials?)\b", re.I)
_MEETING = re.compile(r"\b(?:board\s+meeting|meeting\s+of\s+the\s+board)\b", re.I)
_NOTICE = re.compile(r"\b(?:intimation|notice)\b", re.I)
_MEETING_OUTCOME = re.compile(r"\boutcome\b", re.I)


def get_result_notices() -> list[dict] | None:
    """Return recent exchange notices, preserving publication time and filing links."""
    announcements = fetch_announcements()
    if announcements is None:
        return None

    rows = {}
    for item in announcements:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip().upper()
        subject = str(item.get("subject") or "").strip()
        category = str(item.get("category") or "")
        text = f"{category} {subject}"
        if not symbol or not subject or not _RESULTS.search(text):
            continue
        is_meeting_notice = _MEETING.search(text) and _NOTICE.search(text) and not _MEETING_OUTCOME.search(text)
        kind = "meeting_notice" if is_meeting_notice else "results_notice"
        try:
            published = datetime.fromisoformat(item.get("publishedAt") or "")
            published = published.astimezone(timezone.utc) if published.utcoffset() is not None else None
        except (TypeError, ValueError):
            published = None
        link = item.get("pdfUrl")
        try:
            parts = urlsplit(link or "")
            if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
                link = None
        except (TypeError, ValueError):
            link = None
        exchange = str(item.get("exchange") or "")
        published_at = published.isoformat() if published else None
        key = (exchange, symbol, kind, published_at, link or subject)
        rows[key] = {"symbol": symbol, "company": item.get("company") or symbol, "exchange": exchange,
                     "subject": subject, "kind": kind, "published_at": published_at, "filing_url": link}
    return sorted(rows.values(), key=lambda row: row["published_at"] or "", reverse=True)


def get_stock_financials(symbol: str) -> dict:
    try:
        info = get_stock_info(f"{symbol}.NS") or {}
        return {
            "symbol": symbol,
            "name": info.get("name", symbol),
            "marketCap": info.get("marketCap", 0),
            "trailingPE": info.get("pe"),
            "forwardPE": None,
            "priceToBook": info.get("pb"),
            "revenueGrowth": None,
            "earningsGrowth": None,
            "profitMargins": None,
            "returnOnEquity": info.get("roe"),
            "debtToEquity": None,
            "currentRatio": None,
            "earningsPerShare": None,
            "bookValue": info.get("bookValue"),
            "dividendYield": info.get("dividendYield"),
            "revenue": None,
            "netIncome": None,
            "totalDebt": None,
            "totalCash": None,
            "freeCashflow": None,
        }
    except Exception:
        return {"symbol": symbol, "error": "Could not fetch financials"}
