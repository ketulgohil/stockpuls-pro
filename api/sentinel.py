from datetime import datetime
from math import isfinite
import re

import pandas as pd
from fastapi import APIRouter, HTTPException, Depends

from core.data_fetcher import get_stock_data
from core.indicators import add_all_indicators
from core.intraday.daily_discovery import last_completed_session
from core.sentinel.desks.activity_desk import ActivityDesk
from core.sentinel.desks.fundamentals_desk import FundamentalsDesk
from core.sentinel.desks.news_desk import NewsDesk
from core.sentinel.desks.technical_desk import TechnicalDesk
from core.sentinel.engine import ROUTINE_SCHEDULE, sentinel_engine
from core.sentinel.dispatcher import dispatcher
from core.sentinel.synthesizer import GeminiSynthesizer, RESEARCH_MODEL
from core.sentinel.types import DeskFinding, SentinelAlert
from core.auth import verify_api_key
from core.trader_core import IST

router = APIRouter(prefix="/api/sentinel", tags=["sentinel"])

@router.get("/feed")
def get_sentinel_feed():
    return {"alerts": dispatcher.get_alerts()}

@router.get("/digests")
def get_sentinel_digests():
    return {"digests": [row for row in dispatcher.get_digests() if row.get("source") and row.get("data_as_of")]}


@router.post("/research/{symbol}")
def research_stock(symbol: str, auth: bool = Depends(verify_api_key)):
    """Build a dated dossier from provider evidence without publishing an alert."""
    ticker = symbol.strip().upper().removesuffix(".NS")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9&-]{0,29}", ticker):
        raise HTTPException(400, "Enter an NSE equity symbol")
    ticker += ".NS"
    expected = last_completed_session(datetime.now(IST))
    frame = get_stock_data(ticker, period="3mo", interval="1d")
    if expected is None or frame is None or frame.empty:
        raise HTTPException(503, "Completed daily candles unavailable for this stock")

    dates = pd.to_datetime(frame.index, format="mixed", errors="coerce", utc=True).tz_convert(IST)
    frame = frame.set_axis(dates).sort_index()
    frame = frame.loc[frame.index.date <= expected].copy()
    if frame.empty:
        raise HTTPException(503, "Completed daily candles unavailable for this stock")
    source_session = frame.index[-1].date()
    close = float(frame["Close"].iloc[-1])
    if not isfinite(close) or close <= 0:
        raise HTTPException(503, "Latest candle has no usable closing price")

    frame = add_all_indicators(frame)
    technical = TechnicalDesk.scan(ticker, frame)
    rsi = frame["RSI"].iloc[-1]
    if not technical and isfinite(rsi):
        technical = [DeskFinding(desk="TECHNICAL", symbol=ticker, significance="LOW",
                                 headline=f"Daily RSI: {rsi:.1f} on {source_session}",
                                 timestamp=source_session.isoformat())]
    findings = ActivityDesk.scan(ticker, frame) + technical + NewsDesk.scan(ticker) + FundamentalsDesk.scan(ticker)
    review = GeminiSynthesizer.research_review(ticker, findings)
    return {
        "symbol": ticker, "generated_at": datetime.now(IST).isoformat(), "reference_close": close,
        "session_date": source_session.isoformat(), "expected_session": expected.isoformat(),
        "findings": findings, "review": review, "model": RESEARCH_MODEL if review else None,
    }

@router.post("/analyze/{symbol}")
def analyze_stock_sentinel(symbol: str):
    alert = sentinel_engine.scan_symbol(symbol)
    if alert:
        return alert.model_dump()
    # Force on-demand synthesis if no high trigger was found
    from core.data_fetcher import get_stock_data
    from core.indicators import add_all_indicators
    from core.sentinel.desks.technical_desk import TechnicalDesk
    from core.sentinel.desks.news_desk import NewsDesk
    from core.sentinel.synthesizer import GeminiSynthesizer
    from datetime import datetime

    df = get_stock_data(symbol, period="1mo", interval="1d")
    if df is not None and not df.empty:
        df = add_all_indicators(df)
    tech = TechnicalDesk.scan(symbol, df)
    news = NewsDesk.scan(symbol)
    all_findings = tech + news
    price = float(df.iloc[-1]['Close']) if (df is not None and not df.empty) else 0.0
    review = GeminiSynthesizer.synthesize_alert(symbol, price, all_findings)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return SentinelAlert(
        id=f"ondemand_{symbol}_{int(datetime.now().timestamp())}",
        symbol=symbol,
        title=f"{symbol.replace('.NS', '')}: Research Desk Dossier",
        summary="On-demand comprehensive multi-desk intelligence analysis",
        severity="INFO",
        findings=all_findings,
        analysis=review,
        created_at=now_str,
        data_as_of=now_str
    ).model_dump()

@router.post("/routine/{routine_type}")
async def trigger_routine(routine_type: str, auth: bool = Depends(verify_api_key)):
    if routine_type not in ("PRE_MARKET", "MIDDAY_PULSE", "POST_MARKET_WRAP"):
        raise HTTPException(status_code=400, detail="Invalid routine type")
    digest = await sentinel_engine.run_routine(routine_type)
    if digest is None:
        raise HTTPException(status_code=503, detail="No timestamped index observations available")
    return {"message": f"Routine {routine_type} triggered successfully"}

@router.get("/config")
def get_config():
    return {
        "is_running": sentinel_engine.is_running,
        "tracked_symbols": sentinel_engine.tracked_symbols,
        "routine_schedule": ROUTINE_SCHEDULE,
    }
