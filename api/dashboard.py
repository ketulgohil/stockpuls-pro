"""Dashboard API (port of trader_core.dashboard from Indian Day Trader).

Provides macro overview, signals, and stock detail endpoints backed by the
DashboardAggregator.

Endpoints:
  GET /api/dashboard/macro        Market overview (indices, breadth, session)
  GET /api/dashboard/signals      Confluence signals for watchlist stocks
  GET /api/dashboard/stock/{symbol} Deep-dive stock detail
"""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, Field
from typing import Any, Optional

from core.cache import Cache, cached, record_db_query, record_db_result_bytes
from core.exceptions import ExternalServiceError, StockPulseError
from core.trader_core.dashboard.aggregator import DashboardAggregator

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

_aggregator = DashboardAggregator(offline=False, demo=False)

# Conservation mode
_CONSERVATION_MODE = os.getenv("CACHE_CONSERVATION_MODE", "false").lower() == "true"

# Cache instances
_macro_cache = Cache(ttl_seconds=30, namespace="dashboard-macro")
_signals_cache = Cache(ttl_seconds=60, namespace="dashboard-signals")
_stock_detail_cache = Cache(ttl_seconds=60, namespace="dashboard-stock-detail")


class MacroOverviewResponse(BaseModel):
    """Market overview response with indices, breadth, and session status."""
    indices: dict[str, Any] = Field(..., description="Current index values (Nifty 50, Bank Nifty, Sensex)")
    breadth: dict[str, Any] = Field(..., description="Market breadth metrics (advances, declines, advance-decline ratio)")
    session: dict[str, Any] = Field(..., description="Current trading session status and phase")

    model_config = {
        "json_schema_extra": {
            "example": {
                "indices": {
                    "NIFTY 50": 22450.75,
                    "BANK NIFTY": 48200.50,
                    "SENSEX": 74100.25
                },
                "breadth": {
                    "advances": 2345,
                    "declines": 1234,
                    "advance_decline_ratio": 1.90
                },
                "session": {
                    "phase": "market_open",
                    "is_trading_day": True,
                    "next_open": "2026-11-26T09:15:00"
                }
            }
        }
    }


class SignalResponse(BaseModel):
    """Confluence signal response."""
    symbol: str = Field(..., description="Stock symbol (e.g., RELIANCE.NS)")
    signal: str = Field(..., description="Signal type: BUY / SELL / HOLD")
    strength: str = Field(..., description="Signal strength: strong / moderate / weak")
    indicator: str = Field(..., description="Primary indicator triggering the signal")
    price: float = Field(..., description="Current price at signal generation")

    model_config = {
        "json_schema_extra": {
            "example": {
                "symbol": "RELIANCE.NS",
                "signal": "BUY",
                "strength": "moderate",
                "indicator": "RSI + MACD Confluence",
                "price": 2845.50
            }
        }
    }


class StockDetailResponse(BaseModel):
    """Deep-dive stock detail with technicals, fundamentals, and candles."""
    symbol: str = Field(..., description="Stock symbol")
    name: str = Field(..., description="Company name")
    sector: str = Field(..., description="Industry sector")
    price: float = Field(..., description="Current price")
    change: float = Field(..., description="Absolute price change")
    change_percent: float = Field(..., description="Percentage price change")
    technicals: dict[str, Any] = Field(..., description="Technical indicators (RSI, MACD, SMA, etc.)")
    fundamentals: dict[str, Any] = Field(..., description="Fundamental metrics (P/E, market cap, etc.)")
    candles: list[dict[str, Any]] = Field(..., description="OHLCV candle data")

    model_config = {
        "json_schema_extra": {
            "example": {
                "symbol": "RELIANCE.NS",
                "name": "Reliance Industries Ltd",
                "sector": "Oil & Gas",
                "price": 2845.50,
                "change": 45.25,
                "change_percent": 1.62,
                "technicals": {
                    "rsi": 62.5,
                    "macd": 12.3,
                    "sma_20": 2820.0,
                    "sma_50": 2780.0
                },
                "fundamentals": {
                    "pe": 28.4,
                    "market_cap": 1920000000000,
                    "dividend_yield": 0.45
                },
                "candles": [
                    {
                        "timestamp": "2026-11-25T09:15:00",
                        "open": 2800.0,
                        "high": 2855.0,
                        "low": 2795.0,
                        "close": 2845.5,
                        "volume": 1250000
                    }
                ]
            }
        }
    }


@cached(_macro_cache)
def _dashboard_macro_cached():
    result = _aggregator.get_macro_overview()
    record_db_query("dashboard_macro", result_bytes=len(json.dumps(result, separators=(",", ":"))))
    return result


@router.get(
    "/macro",
    response_model=MacroOverviewResponse,
    summary="Market Overview",
    description="Get current market overview with indices, breadth metrics, and trading session status.",
    response_description="Market macro data including index values, advance-decline ratio, and session phase.",
    tags=["dashboard"],
)
def dashboard_macro():
    """Market overview with indices, breadth, and session status."""
    try:
        if _CONSERVATION_MODE:
            return _dashboard_macro_cached.__wrapped__()  # type: ignore[attr-defined]
        return _dashboard_macro_cached()
    except StockPulseError:
        raise
    except Exception as e:
        raise ExternalServiceError("DashboardAggregator", str(e), original_error=e)


@cached(_signals_cache)
def _dashboard_signals_cached():
    result = {"signals": _aggregator.get_signals()}
    record_db_query("dashboard_signals", result_bytes=len(json.dumps(result, separators=(",", ":"))))
    return result


@router.get(
    "/signals",
    response_model=list[SignalResponse],
    summary="Confluence Signals",
    description="Get confluence technical signals for all watchlist symbols.",
    response_description="List of BUY/SELL/HOLD signals with strength and triggering indicator.",
    tags=["dashboard"],
)
def dashboard_signals():
    """Confluence signals for all watchlist symbols."""
    try:
        if _CONSERVATION_MODE:
            return _dashboard_signals_cached.__wrapped__()  # type: ignore[attr-defined]
        return _dashboard_signals_cached()
    except StockPulseError:
        raise
    except Exception as e:
        raise ExternalServiceError("DashboardAggregator", str(e), original_error=e)


def _stock_detail_key(symbol: str) -> str:
    return f"stock_detail:{symbol.upper()}"


@cached(_stock_detail_cache)
def _dashboard_stock_cached(symbol: str):
    result = _aggregator.get_stock_detail(symbol)
    record_db_query("dashboard_stock_detail", result_bytes=len(json.dumps(result, separators=(",", ":"))))
    return result


@router.get(
    "/stock/{symbol}",
    response_model=StockDetailResponse,
    summary="Stock Deep-Dive",
    description="Get detailed stock information including technicals, fundamentals, and recent candles.",
    response_description="Comprehensive stock detail with price, indicators, fundamentals, and candle history.",
    tags=["dashboard"],
)
def dashboard_stock(symbol: str):
    """Deep-dive stock detail with technicals, fundamentals, and candles."""
    try:
        if _CONSERVATION_MODE:
            return _dashboard_stock_cached.__wrapped__(symbol)  # type: ignore[attr-defined]
        return _dashboard_stock_cached(symbol)
    except StockPulseError:
        raise
    except Exception as e:
        raise ExternalServiceError("DashboardAggregator", str(e), original_error=e)