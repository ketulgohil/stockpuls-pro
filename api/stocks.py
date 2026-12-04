from datetime import datetime
from api.chart_history import chart_history
from fastapi import APIRouter, HTTPException, Query, Path
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from core.data_fetcher import get_stock_list, get_stock_data, get_stock_info, get_live_price, search_stocks
from core.indicators import add_all_indicators, get_latest_indicators, calculate_support_resistance

router = APIRouter(prefix="/api/stocks", tags=["stocks"])


class StockBasicInfo(BaseModel):
    symbol: str = Field(..., example="RELIANCE.NS")
    name: Optional[str] = Field(None, example="RELIANCE INDS")
    currentPrice: Optional[float] = Field(None, example=2500.50)
    change: Optional[float] = Field(None, example=15.20)
    changePercent: Optional[float] = Field(None, example=0.61)


class StockHistoryPoint(BaseModel):
    date: str = Field(..., example="2024-01-01T00:00:00")
    open: float = Field(..., example=2480.00)
    high: float = Field(..., example=2510.00)
    low: float = Field(..., example=2475.00)
    close: float = Field(..., example=2500.50)
    volume: int = Field(..., example=5000000)
    rsi: Optional[float] = Field(None, example=55.4)
    macd: Optional[float] = Field(None, example=12.5)
    sma_20: Optional[float] = Field(None, example=2490.00)


class StockHistoryResponse(BaseModel):
    symbol: str = Field(..., example="RELIANCE.NS")
    data: List[StockHistoryPoint]


class ChartHistoryResponse(BaseModel):
    symbol: str
    exchange: str
    resolution: str
    timezone: str
    data_as_of: Optional[str]
    next_to: Optional[str]
    candles: List[Dict[str, Any]]


class StockAnalysisResponse(BaseModel):
    symbol: str = Field(..., example="RELIANCE.NS")
    info: Dict[str, Any]
    indicators: Dict[str, Any]
    supportResistance: Dict[str, List[float]]


@router.get(
    "",
    response_model=List[StockBasicInfo],
    summary="List available stocks",
    description="Returns a list of popular Indian stocks with basic price info."
)
def list_stocks():
    return get_stock_list()


@router.get(
    "/search",
    response_model=List[StockBasicInfo],
    summary="Search for stocks",
    description="Search for stocks by symbol or name."
)
def search(query: str = Query(..., min_length=1, description="Search query (e.g., 'RELIANCE' or 'REL')")):
    return search_stocks(query)


@router.get(
    "/{symbol}",
    response_model=Dict[str, Any],
    summary="Get stock details",
    description="Returns detailed info about a specific stock including fundamentals and profile."
)
def stock_detail(symbol: str = Path(..., example="RELIANCE.NS")):
    info = get_stock_info(symbol)
    if not info or not info.get('currentPrice'):
        raise HTTPException(status_code=404, detail=f"Stock {symbol} not found")
    return info


@router.get(
    "/{symbol}/history",
    response_model=StockHistoryResponse | ChartHistoryResponse,
    summary="Get stock historical data",
    description="Returns OHLC and technical indicator history for a stock."
)
def stock_history(
    symbol: str = Path(..., example="RELIANCE.NS"),
    period: str = Query(
        default="6mo",
        pattern="^(1d|5d|1mo|3mo|6mo|1y|2y|5y|1m|3m|5m|15m|30m|1h|2h|4h)$",
        description="Time period (e.g., 6mo, 1y)"
    ),
    interval: str = Query(
        default="1d",
        pattern="^(1d|1wk|1mo|1m|3m|5m|15m|30m|1h|2h|4h)$",
        description="Data interval (e.g., 1d, 1h, 15m)"
    ),
    resolution: Optional[str] = Query(None),
    start: Optional[datetime] = Query(None, alias="from"),
    end: Optional[datetime] = Query(None, alias="to"),
    limit: Optional[int] = Query(None, ge=1, le=5000),
    refresh_session: bool = Query(False, description="Refresh the current exchange session candles"),
):
    if resolution is not None or start is not None or end is not None or limit is not None or refresh_session:
        return chart_history(symbol, resolution, start, end, limit or 5000, refresh_session=refresh_session)
    df = get_stock_data(symbol, period=period, interval=interval)
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No data found for {symbol}")

    df = add_all_indicators(df)

    data = []
    for date, row in df.iterrows():
        point = {
            "date": date,
            "open": round(float(row["Open"]), 2),
            "high": round(float(row["High"]), 2),
            "low": round(float(row["Low"]), 2),
            "close": round(float(row["Close"]), 2),
            "volume": int(row["Volume"]),
        }
        for col in ["SMA_20", "SMA_50", "SMA_200", "BB_Upper", "BB_Lower", "RSI", "MACD", "MACD_Signal"]:
            if col in row.index and not df[col].isna().all():
                point[col.lower()] = round(float(row[col]), 2) if not row[col] != row[col] else None
            else:
                point[col.lower()] = None
        data.append(point)

    return {"symbol": symbol, "data": data}


@router.get(
    "/{symbol}/analyze",
    response_model=StockAnalysisResponse,
    summary="Get technical analysis",
    description="Returns comprehensive technical indicators and support/resistance levels."
)
def stock_analysis(symbol: str = Path(..., example="RELIANCE.NS")):
    df = get_stock_data(symbol, period="6mo")
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No data found for {symbol}")

    df = add_all_indicators(df)
    indicators = get_latest_indicators(df)
    sr_levels = calculate_support_resistance(df)
    info = get_stock_info(symbol)

    return {
        "symbol": symbol,
        "info": info,
        "indicators": indicators,
        "supportResistance": sr_levels
    }


@router.get(
    "/{symbol}/live",
    summary="Get live price",
    description="Quickly fetch the latest live price and day change for a symbol."
)
def stock_live(symbol: str = Path(..., example="RELIANCE.NS")):
    price = get_live_price(symbol)
    if not price:
        raise HTTPException(status_code=404, detail=f"No live price for {symbol}")
    return price
