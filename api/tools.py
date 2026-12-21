from datetime import date, datetime
from math import isfinite

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from core import upstox_data
from core.trader_core import IST

router = APIRouter(prefix="/api/tools", tags=["tools"])


def _contract_number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value):
        return value
    return None


@router.get("/option-contracts")
def option_contracts(symbol: str = Query("NIFTY", min_length=1, max_length=60), expiry: Optional[date] = None):
    ticker = symbol.strip().upper()
    instrument_key = upstox_data.normalize_symbol(ticker)
    if not instrument_key:
        raise HTTPException(400, "Enter an NSE or BSE underlying symbol")
    rows = upstox_data.fetch_option_contracts(instrument_key)
    if rows is None:
        raise HTTPException(503, "Upstox option contracts unavailable for this symbol")

    today = datetime.now(IST).date()
    by_expiry = {}
    for row in rows:
        try:
            day = date.fromisoformat(row["expiry"])
        except (KeyError, TypeError, ValueError):
            continue
        if day < today or not row.get("instrument_key"):
            continue
        by_expiry.setdefault(day, {})[row["instrument_key"]] = row

    expiries = sorted(by_expiry)
    selected = expiry if expiry is not None else (expiries[0] if expiries else None)
    contracts = []
    for key, row in by_expiry.get(selected, {}).items():
        contracts.append({
            "instrument_key": key, "trading_symbol": row.get("trading_symbol"),
            "type": row.get("instrument_type"), "strike": _contract_number(row.get("strike_price")),
            "lot_size": _contract_number(row.get("lot_size")), "tick_size": _contract_number(row.get("tick_size")),
            "weekly": row.get("weekly") if isinstance(row.get("weekly"), bool) else None,
        })
    contracts.sort(key=lambda row: (row["strike"] is None, row["strike"] or 0, row["instrument_key"]))
    return {"symbol": ticker, "expiries": expiries, "selected_expiry": selected, "contracts": contracts}


class RiskCalcRequest(BaseModel):
    account_size: float
    risk_percent: float
    entry_price: float
    stop_loss: float


class PositionSizeRequest(BaseModel):
    account_size: float
    risk_percent: float
    entry_price: float
    stop_loss: float
    current_price: Optional[float] = None


@router.post("/risk-calculator")
def calculate_risk(request: RiskCalcRequest):
    risk_amount = request.account_size * (request.risk_percent / 100)
    risk_per_share = abs(request.entry_price - request.stop_loss)

    if risk_per_share == 0:
        return {"error": "Entry and stop loss cannot be same"}

    position_size = int(risk_amount / risk_per_share)
    total_investment = position_size * request.entry_price
    potential_loss = position_size * risk_per_share

    return {
        "account_size": request.account_size,
        "risk_percent": request.risk_percent,
        "risk_amount": round(risk_amount, 2),
        "entry_price": request.entry_price,
        "stop_loss": request.stop_loss,
        "risk_per_share": round(risk_per_share, 2),
        "position_size": position_size,
        "total_investment": round(total_investment, 2),
        "potential_loss": round(potential_loss, 2),
        "risk_reward": "Calculate manually"
    }


@router.post("/position-size")
def calculate_position_size(request: PositionSizeRequest):
    risk_amount = request.account_size * (request.risk_percent / 100)
    risk_per_share = abs(request.entry_price - request.stop_loss)

    if risk_per_share == 0:
        return {"error": "Entry and stop loss cannot be same"}

    position_size = int(risk_amount / risk_per_share)
    total_investment = position_size * request.entry_price

    current_price = request.current_price or request.entry_price
    unrealized_pnl = (current_price - request.entry_price) * position_size

    return {
        "account_size": request.account_size,
        "risk_percent": request.risk_percent,
        "risk_amount": round(risk_amount, 2),
        "entry_price": request.entry_price,
        "stop_loss": request.stop_loss,
        "current_price": current_price,
        "risk_per_share": round(risk_per_share, 2),
        "position_size": position_size,
        "total_investment": round(total_investment, 2),
        "unrealized_pnl": round(unrealized_pnl, 2)
    }


@router.get("/fibonacci/{symbol}")
def get_fibonacci_levels(symbol: str):
    from core.data_fetcher import get_stock_data
    from core.indicators import fibonacci_levels

    df = get_stock_data(symbol, period="6mo")
    if df is None:
        return {"error": "No data found"}

    fib = fibonacci_levels(df)
    return {"symbol": symbol, **fib}
