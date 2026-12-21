from datetime import datetime

from fastapi import APIRouter, HTTPException

from core.signals import generate_signals, get_all_signals, get_daily_signals
from core.trader_core import IST

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("")
def all_signals():
    signals = get_all_signals()
    return {"signals": signals, "count": len(signals)}


@router.get("/daily")
def daily_signals():
    feed = get_daily_signals(datetime.now(IST))
    if feed is None:
        raise HTTPException(503, "No completed NSE session is available")
    return feed


@router.get("/{symbol}")
def stock_signals(symbol: str):
    signals = generate_signals(symbol)
    return {"symbol": symbol, "signals": signals, "count": len(signals)}
