"""FastAPI routes exposing official NSE India MCP market data."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Path, Query

from core.nse_mcp import SERVER_URLS, nse_mcp_client

router = APIRouter(prefix="/api/nse-mcp", tags=["nse-mcp"])


def _safe_call(server: str, tool: str, args: Optional[dict[str, Any]] = None, *, ttl: int = 60, refresh: bool = False):
    try:
        return nse_mcp_client.call_tool(server, tool, args or {}, ttl_seconds=ttl, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"NSE MCP call failed ({server}/{tool}): {exc}")


@router.get("/tools", summary="List available NSE MCP tools")
def list_nse_mcp_tools(server: Optional[str] = Query(None, description="Optional filter: bhavcopy or cm-market")):
    servers = [server] if server else list(SERVER_URLS.keys())
    out: dict[str, Any] = {}
    for srv in servers:
        if srv not in SERVER_URLS:
            raise HTTPException(400, f"server must be one of {list(SERVER_URLS.keys())}")
        try:
            res = nse_mcp_client.list_tools(srv)
            tools = res.get("tools", [])
            out[srv] = [{"name": t.get("name"), "description": (t.get("description") or "").splitlines()[0]} for t in tools]
        except Exception as exc:
            out[srv] = {"error": str(exc)}
    return {"servers": out}


@router.get("/status", summary="Check NSE live market data freshness")
def get_nse_data_status(refresh: bool = False):
    return _safe_call("cm-market", "cm_get_data_status", ttl=30, refresh=refresh)


@router.get("/gainers", summary="Get NSE top gainers")
def get_nse_gainers(limit: int = Query(10, ge=1, le=50), date: Optional[str] = None, refresh: bool = False):
    from datetime import datetime
    from core.trader_core import IST
    target_date = date or datetime.now(IST).date().isoformat()
    return _safe_call("bhavcopy", "get_top_movers", {"date": target_date, "n": limit, "direction": "gain"}, ttl=60, refresh=refresh)


@router.get("/losers", summary="Get NSE top losers")
def get_nse_losers(limit: int = Query(10, ge=1, le=50), date: Optional[str] = None, refresh: bool = False):
    from datetime import datetime
    from core.trader_core import IST
    target_date = date or datetime.now(IST).date().isoformat()
    return _safe_call("bhavcopy", "get_top_movers", {"date": target_date, "n": limit, "direction": "loss"}, ttl=60, refresh=refresh)


@router.get("/quote/{symbol}", summary="Get live NSE equity quote")
def get_nse_quote(symbol: str = Path(..., min_length=1), refresh: bool = False):
    clean = symbol.upper().removesuffix(".NS").removesuffix(".BO").strip()
    return _safe_call("cm-market", "cm_get_stock_quote", {"symbol": clean}, ttl=15, refresh=refresh)


@router.get("/index/{name}", summary="Get live NSE index quote")
def get_nse_index_quote(name: str = Path(..., min_length=1), refresh: bool = False):
    return _safe_call("cm-market", "cm_get_index_quote", {"index_name": name}, ttl=30, refresh=refresh)


@router.get("/wrap/{kind}", summary="Get NSE Open Bell / Closing Bell / Market Wrap")
def get_nse_market_wrap(kind: str = Path(..., pattern="^(open-bell|closing-bell|market-wrap)$"), refresh: bool = False):
    tool_map = {
        "open-bell": "cm_get_open_bell",
        "closing-bell": "cm_get_closing_bell",
        "market-wrap": "cm_get_market_wrap",
    }
    return _safe_call("cm-market", tool_map[kind], ttl=120, refresh=refresh)


@router.get("/breadth", summary="Get exchange-wide NSE market breadth")
def get_nse_market_breadth(date: Optional[str] = None, refresh: bool = False):
    args = {"date": date} if date else {}
    return _safe_call("bhavcopy", "get_market_breadth", args, ttl=300, refresh=refresh)


@router.get("/mood", summary="Get NSE market mood and India VIX")
def get_nse_market_mood(date: Optional[str] = None, refresh: bool = False):
    args = {"date": date} if date else {}
    return _safe_call("bhavcopy", "get_market_mood", args, ttl=300, refresh=refresh)


@router.get("/valuation/{index_name}", summary="Get official NSE index P/E, P/B, dividend yield")
def get_nse_index_valuation(index_name: str, months: int = Query(0, ge=0, le=60), refresh: bool = False):
    return _safe_call(
        "bhavcopy",
        "get_index_valuation",
        {"indexName": index_name, "months": months, "date": "today"},
        ttl=900,
        refresh=refresh,
    )


@router.get("/corporate-actions/{symbol}", summary="Get NSE corporate actions for a stock")
def get_nse_corporate_actions(symbol: str, refresh: bool = False):
    clean = symbol.upper().removesuffix(".NS").removesuffix(".BO").strip()
    return _safe_call("bhavcopy", "get_corporate_actions", {"symbol": clean}, ttl=900, refresh=refresh)


@router.get("/history/{symbol}", summary="Get daily OHLCV history from NSE Bhavcopy")
def get_nse_stock_history(symbol: str, days: int = Query(30, ge=1, le=365), refresh: bool = False):
    clean = symbol.upper().removesuffix(".NS").removesuffix(".BO").strip()
    return _safe_call("bhavcopy", "get_stock_history", {"symbol": clean, "days": days}, ttl=600, refresh=refresh)
