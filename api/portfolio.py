from fastapi import APIRouter, HTTPException, Depends, Path, Query
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from core.portfolio import (
    get_portfolio, add_holding, remove_holding, sell_holding, get_realized_trades,
    add_dividend, apply_corp_action, get_dividend_records,
    get_watchlist, add_to_watchlist, remove_from_watchlist
)
from core.data_fetcher import get_live_price, SECTOR_MAP
from core import upstox_data
from core.auth import verify_api_key

router = APIRouter(prefix="/api", tags=["portfolio"])


class HoldingRequest(BaseModel):
    symbol: str = Field(..., example="RELIANCE.NS", description="NSE/BSE symbol with exchange suffix")
    quantity: float = Field(..., gt=0, example=10.0, description="Number of shares bought")
    buy_price: float = Field(..., gt=0, example=2500.50, description="Price at which shares were bought")


class SellRequest(BaseModel):
    quantity: float = Field(..., gt=0, example=5.0, description="Number of shares to sell")
    price: Optional[float] = Field(None, gt=0, example=2600.0, description="Selling price (defaults to live price if null)")


class DividendRequest(BaseModel):
    amount: float = Field(..., gt=0, example=15.0, description="Dividend amount per share")
    date: Optional[str] = Field(None, example="2024-03-25", description="Date of dividend credit (YYYY-MM-DD)")
    note: Optional[str] = Field("", example="Final Dividend FY24")


class CorpActionRequest(BaseModel):
    ratio: float = Field(..., gt=0, example=0.5, description="Action ratio (e.g., 0.5 for 1:2 split)")
    type: str = Field("split", example="split", description="Action type: split, bonus, or merge")
    date: Optional[str] = Field(None, example="2024-03-25", description="Effective date (YYYY-MM-DD)")


class WatchlistRequest(BaseModel):
    symbol: str = Field(..., example="TCS.NS")
    name: Optional[str] = Field("", example="Tata Consultancy Services")


class PortfolioSummary(BaseModel):
    totalValue: float = Field(..., example=125000.50)
    totalInvested: float = Field(..., example=110000.00)
    totalPnl: float = Field(..., example=15000.50)
    totalDayPnl: float = Field(..., example=500.25)
    totalReturn: float = Field(..., example=13.64)


class PortfolioResponse(BaseModel):
    holdings: List[Dict[str, Any]]
    summary: PortfolioSummary


def _enrich_holdings():
    holdings = get_portfolio()
    quotes = upstox_data.get_quotes([holding["symbol"] for holding in holdings])
    rows = []
    for holding in holdings:
        symbol = holding["symbol"]
        quantity = holding["quantity"]
        cost = quantity * holding["buyPrice"]
        quote = quotes.get(symbol)
        price = quote["price"] if quote and quote["price"] > 0 else None
        value = round(price * quantity, 2) if price is not None else None
        pnl = round(value - cost, 2) if value is not None else None
        rows.append({
            **holding,
            "name": symbol.removesuffix(".NS").removesuffix(".BO"),
            "sector": SECTOR_MAP.get(symbol, "Others"),
            "currentPrice": price,
            "tradeTimestamp": quote.get("tradeTimestamp") if price is not None else None,
            "invested": round(cost, 2),
            "currentValue": value,
            "pnl": pnl,
            "pnlPercent": round(pnl / cost * 100, 2) if pnl is not None and cost else None,
            "returnPercent": round(pnl / cost * 100, 2) if pnl is not None and cost else None,
            "dayChange": round(quote["change"] * quantity, 2) if price is not None else None,
            "dayChangePnl": round(quote["change"] * quantity, 2) if price is not None else None,
            "dayChangePercent": quote["changePercent"] if price is not None else None,
        })

    priced = [row for row in rows if row["currentValue"] is not None]
    total_invested = sum(row["invested"] for row in priced)
    total_value = sum(row["currentValue"] for row in priced)
    pnl = total_value - total_invested
    return {"holdings": rows, "summary": {
        "totalValue": round(total_value, 2),
        "totalInvested": round(total_invested, 2),
        "totalPnl": round(pnl, 2),
        "totalDayPnl": round(sum(row["dayChange"] for row in priced), 2),
        "totalReturn": round(pnl / total_invested * 100, 2) if total_invested else 0,
    }}


@router.get(
    "/portfolio",
    response_model=PortfolioResponse,
    summary="Get Portfolio Holdings",
    description="Returns all current holdings enriched with live prices and P&L calculations."
)
def portfolio(auth: bool = Depends(verify_api_key)):
    return _enrich_holdings()


@router.post(
    "/portfolio",
    summary="Add Portfolio Holding",
    description="Add a new stock purchase to the portfolio."
)
def add_portfolio_holding(request: HoldingRequest, auth: bool = Depends(verify_api_key)):
    holding = add_holding(request.symbol, request.quantity, request.buy_price)
    return holding


@router.delete(
    "/portfolio/{symbol}",
    summary="Remove Portfolio Holding",
    description="Completely remove a symbol from the portfolio regardless of quantity."
)
def remove_portfolio_holding(
    symbol: str = Path(..., example="RELIANCE.NS"),
    auth: bool = Depends(verify_api_key)
):
    removed = remove_holding(symbol)
    if not removed:
        raise HTTPException(status_code=404, detail="Holding not found")
    return {"message": f"Removed {symbol} from portfolio"}


@router.post(
    "/portfolio/{symbol}/sell",
    summary="Sell Holding Partially/Fully",
    description="Record a sale of shares. Updates quantity and logs realized P&L."
)
def sell_portfolio_holding(
    symbol: str = Path(..., example="RELIANCE.NS"),
    request: SellRequest = None,
    auth: bool = Depends(verify_api_key)
):
    result = sell_holding(symbol, request.quantity, request.price)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get(
    "/portfolio/realized",
    summary="Get Realized P&L Trades",
    description="Returns history of all closed or partially closed trades with final P&L."
)
def portfolio_realized(auth: bool = Depends(verify_api_key)):
    trades = get_realized_trades()
    total = round(sum(t.get("realizedPnl") or 0 for t in trades), 2)
    trades_sorted = sorted(trades, key=lambda t: t.get("soldAt") or "", reverse=True)
    return {"trades": trades_sorted, "totalRealizedPnl": total, "tradeCount": len(trades)}


@router.get(
    "/portfolio/dividends",
    summary="Get Dividend History",
    description="Returns history of all recorded dividends."
)
def portfolio_dividends(auth: bool = Depends(verify_api_key)):
    return get_dividend_records()


@router.get(
    "/portfolio/benchmark",
    summary="Compare with Benchmark",
    description="Compares portfolio performance against Nifty 50 for the specified period."
)
def portfolio_benchmark(
    period: str = Query("1Y", regex="^(1D|5D|1M|3M|6M|1Y|2Y|5Y|ALL)$", example="1Y"),
    auth: bool = Depends(verify_api_key)
):
    from core.portfolio_analytics import get_portfolio_benchmark
    result = get_portfolio_benchmark(period)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get(
    "/portfolio/events",
    summary="Get Corporate Action Suggestions",
    description="Auto-detected dividend, split, or bonus suggestions for held stocks based on market news."
)
def portfolio_events(auth: bool = Depends(verify_api_key)):
    from core.portfolio_events import get_portfolio_event_suggestions
    return get_portfolio_event_suggestions()


@router.post(
    "/portfolio/events/{event_id}/dismiss",
    summary="Dismiss Corporate Action Suggestion"
)
def dismiss_portfolio_event(
    event_id: str = Path(..., example="evt_123"),
    auth: bool = Depends(verify_api_key)
):
    from core.portfolio_events import dismiss_event
    result = dismiss_event(event_id)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post(
    "/portfolio/{symbol}/dividend",
    summary="Record Dividend",
    description="Manually record a dividend credit for a specific stock."
)
def add_dividend_endpoint(
    symbol: str = Path(..., example="RELIANCE.NS"),
    request: DividendRequest = None,
    auth: bool = Depends(verify_api_key)
):
    result = add_dividend(symbol, request.amount, request.date, request.note or "")
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post(
    "/portfolio/{symbol}/corp-action",
    summary="Apply Corporate Action",
    description="Manually apply a stock split, bonus, or merge to update holdings."
)
def corp_action_endpoint(
    symbol: str = Path(..., example="RELIANCE.NS"),
    request: CorpActionRequest = None,
    auth: bool = Depends(verify_api_key)
):
    result = apply_corp_action(symbol, request.ratio, request.type, request.date)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get(
    "/watchlist",
    summary="Get Watchlist",
    description="Returns all symbols in user watchlist with live price changes."
)
def watchlist(auth: bool = Depends(verify_api_key), include_quotes: bool = True):
    symbols = get_watchlist()
    if not include_quotes:
        return {"watchlist": symbols}
    for item in symbols:
        price_data = get_live_price(item["symbol"])
        if price_data and price_data.get("price") is not None and price_data.get("previousClose"):
            item["price"] = price_data["price"]
            item["change"] = round(price_data["price"] - price_data["previousClose"], 2)
            item["changePercent"] = round((price_data["price"] - price_data["previousClose"]) / price_data["previousClose"] * 100, 2)
    return {"watchlist": symbols}


@router.post(
    "/watchlist",
    summary="Add to Watchlist"
)
def add_to_watchlist_endpoint(request: WatchlistRequest, auth: bool = Depends(verify_api_key)):
    if not request.symbol.strip():
        raise HTTPException(400, "Enter a stock symbol")
    item = add_to_watchlist(request.symbol, request.name)
    return item


@router.delete(
    "/watchlist/{symbol}",
    summary="Remove from Watchlist"
)
def remove_from_watchlist_endpoint(
    symbol: str = Path(..., example="TCS.NS"),
    auth: bool = Depends(verify_api_key)
):
    removed = remove_from_watchlist(symbol)
    if not removed:
        raise HTTPException(status_code=404, detail="Symbol not found in watchlist")
    return {"message": f"Removed {symbol} from watchlist"}


@router.get(
    "/nifty50",
    summary="Get live NIFTY 50 constituents",
    description="Fetches current NIFTY 50 constituents from the official NSE archive CSV (cached 24h) with fallback."
)
def get_live_nifty50(refresh: bool = False):
    from core.nifty50 import fetch_live_nifty50
    return fetch_live_nifty50(force_refresh=refresh)


@router.post(
    "/watchlist/sync-nifty50",
    summary="Sync NIFTY 50 into watchlist",
    description="Fetches live NIFTY 50 constituents from NSE and adds any missing symbols to the saved watchlist."
)
def sync_nifty50_watchlist(refresh: bool = False, auth: bool = Depends(verify_api_key)):
    from core.nifty50 import fetch_live_nifty50
    data = fetch_live_nifty50(force_refresh=refresh)
    existing = {item.get("symbol", "").upper() for item in get_watchlist()}
    added = []
    for row in data["constituents"]:
        sym = row["symbol"].upper()
        if sym not in existing:
            add_to_watchlist(sym, row["name"])
            existing.add(sym)
            added.append(sym)
    return {
        "status": "success",
        "source": data["source"],
        "added_count": len(added),
        "added": added,
        "total_watchlist": len(get_watchlist()),
    }


@router.get(
    "/portfolio/live-pnl",
    response_model=PortfolioResponse,
    summary="Get Real-time Portfolio P&L"
)
def portfolio_live_pnl(auth: bool = Depends(verify_api_key)):
    return _enrich_holdings()
