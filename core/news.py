from core import upstox_data


def _map_news_item(item: dict) -> dict:
    """Map an Upstox/Downstox news item to the legacy output shape."""
    return {
        "title": item.get("title") or "No title",
        "summary": item.get("summary") or "No summary",
        "link": item.get("link") or "#",
        "source": item.get("publisher") or "Unknown",
        "published": item.get("publishedAt") or "",
        "thumbnail": "",
    }


def get_stock_news(symbol: str, limit: int = 10) -> list[dict]:
    try:
        # Market-wide requests arrive here with no symbol / a market marker.
        if not symbol or str(symbol).strip().lower() in {"market", "none", "^nsei", "^bsesn"}:
            return [
                {
                    "title": item.get("title") or "No title",
                    "summary": item.get("summary") or "No summary",
                    "link": item.get("link") or "#",
                    "source": item.get("publisher") or "Unknown",
                    "published": item.get("publishedAt") or "",
                    "thumbnail": "",
                }
                for item in upstox_data.get_market_news(limit=limit)
            ]

        news = upstox_data.get_instrument_news(symbol, limit=limit) or []
        return [_map_news_item(item) for item in news[:limit]]
    except Exception as e:
        print(f"Error fetching news for {symbol}: {e}")
        return []


def fetch_market_news(limit: int = 20) -> list[dict] | None:
    news = upstox_data.fetch_market_news(limit=limit)
    if news is None:
        return None
    return [
        {**_map_news_item(item), "id": item.get("id"), "relatedSymbol": "",
         "symbols": item.get("symbols") or [], "category": item.get("category"),
         "sentiment": item.get("sentiment")}
        for item in news
    ]


def get_market_news(limit: int = 20) -> list[dict]:
    return fetch_market_news(limit) or []
