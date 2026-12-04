from fastapi import APIRouter, HTTPException
from core.data_fetcher import get_sector_data, get_sector_stocks, get_stock_info
from core import upstox_data
from core.upstox.stream import upstox_engine

router = APIRouter(prefix="/api/sector", tags=["sector"])


@router.get("")
def list_sectors():
    sectors = get_sector_data()
    # Get fresh quotes directly from the engine, falling back to REST quotes if missing
    quotes = upstox_engine.get_latest_quotes()
    rest_quotes = None
    all_sector_symbols = [sym for syms in sectors.values() for sym in syms]

    result = []
    for sector, stocks in sectors.items():
        stock_changes: list[tuple[str, float]] = []
        advancing = 0
        declining = 0
        unchanged = 0

        for sym in stocks:
            clean_sym = sym.upper().replace(".NS", "").replace(".BO", "").strip()
            q = quotes.get(clean_sym)
            raw_change = q.get("change_percent") if q else None
            if raw_change is None:
                if rest_quotes is None:
                    rest_quotes = upstox_data.get_quotes(all_sector_symbols)
                rq = rest_quotes.get(sym) or rest_quotes.get(clean_sym)
                raw_change = rq.get("changePercent") if rq else None
            if raw_change is None:
                continue
            try:
                pct = float(raw_change)
            except (TypeError, ValueError):
                continue
            stock_changes.append((clean_sym, pct))
            if pct > 0:
                advancing += 1
            elif pct < 0:
                declining += 1
            else:
                unchanged += 1

        avg_change = round(sum(p for _, p in stock_changes) / len(stock_changes), 2) if stock_changes else 0.0
        top_gainer = None
        top_loser = None
        if stock_changes:
            best_sym, best_pct = max(stock_changes, key=lambda x: x[1])
            worst_sym, worst_pct = min(stock_changes, key=lambda x: x[1])
            top_gainer = {"symbol": best_sym, "changePct": round(best_pct, 2)}
            top_loser = {"symbol": worst_sym, "changePct": round(worst_pct, 2)}

        result.append({
            # Legacy keys (used by static/js/app.js)
            "name": sector,
            "stockCount": len(stocks),
            "symbols": stocks[:5],
            "change": avg_change,
            # Frontend SectorPerformance keys
            "sector": sector,
            "changePct": avg_change,
            "stocks": len(stocks),
            "advancing": advancing,
            "declining": declining,
            "unchanged": unchanged,
            "topGainer": top_gainer,
            "topLoser": top_loser,
        })
    return sorted(result, key=lambda x: x["stockCount"], reverse=True)


@router.get("/{sector}")
def sector_detail(sector: str):
    stocks = get_sector_stocks(sector)
    if not stocks:
        raise HTTPException(status_code=404, detail=f"Sector {sector} not found")

    results = []
    for stock in stocks[:10]:
        try:
            info = get_stock_info(stock["symbol"])
            if info:
                results.append({
                    "symbol": stock["symbol"],
                    "name": stock["name"],
                    "price": info.get("currentPrice"),
                    "pe": info.get("pe"),
                    "marketCap": info.get("marketCap"),
                    "sector": sector
                })
        except:
            continue

    return {
        "sector": sector,
        "stocks": results,
        "totalStocks": len(stocks)
    }
