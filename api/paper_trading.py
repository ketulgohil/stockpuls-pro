"""Paper trading API endpoints."""
from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
import csv
import io

from core.intraday.paper_trading import PaperTradingDesk
from core.paper_trading_repo import PaperTradingRepo
from core.paper_trading_analytics import calculate_performance_metrics
from core.paper_backtest_compare import compare_paper_vs_backtest
from core.auth import verify_api_key
from core.intraday.backtest import IntradayBacktester
from core.upstox.client import UpstoxClient
from core.upstox.stream import upstox_engine

# Import the global paper_desk instance from upstox_trading
from api.upstox_trading import paper_desk

router = APIRouter(prefix="/api/paper", tags=["paper-trading"])

repo = PaperTradingRepo()


class CapitalRequest(BaseModel):
    amount: float = Field(..., gt=0)
    note: Optional[str] = ""


@router.get("/capital")
async def get_capital(auth: bool = Depends(verify_api_key)):
    summary = paper_desk.get_summary()
    return {
        "status": "success",
        "data": {
            "cash": summary["cash"],
            "initial_capital": summary["initial_capital"],
            "total_value": summary["total_portfolio_value"],
            "unrealized_pnl": summary["unrealized_pnl"],
            "realized_pnl": summary["realized_pnl"],
        }
    }


@router.post("/capital/add")
async def add_capital(req: CapitalRequest, auth: bool = Depends(verify_api_key)):
    paper_desk.cash += req.amount
    paper_desk.initial_capital += req.amount
    paper_desk._save_state()

    # Log as journal entry
    await repo.add_order(
        order_id=f"DEP_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        symbol="CASH", side="DEPOSIT", qty=req.amount, price=1.0,
        order_type="DEPOSIT"
    )

    summary = paper_desk.get_summary()
    return {"status": "success", "data": {"cash": summary["cash"], "message": f"Added ₹{req.amount:,.2f}"}}


@router.post("/capital/withdraw")
async def withdraw_capital(req: CapitalRequest, auth: bool = Depends(verify_api_key)):
    if paper_desk.cash < req.amount:
        raise HTTPException(400, "Insufficient cash for withdrawal")

    paper_desk.cash -= req.amount
    paper_desk.initial_capital -= req.amount
    paper_desk._save_state()

    await repo.add_order(
        order_id=f"WDR_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        symbol="CASH", side="WITHDRAWAL", qty=req.amount, price=1.0,
        order_type="WITHDRAWAL"
    )

    summary = paper_desk.get_summary()
    return {"status": "success", "data": {"cash": summary["cash"], "message": f"Withdrew ₹{req.amount:,.2f}"}}


@router.post("/capital/reset")
async def reset_capital(initial_capital: float = 1000000.0, auth: bool = Depends(verify_api_key)):
    paper_desk.cash = initial_capital
    paper_desk.initial_capital = initial_capital
    paper_desk.positions = []
    paper_desk._save_state()

    summary = paper_desk.get_summary()
    return {"status": "success", "data": summary}


@router.get("/journal")
async def get_journal(
    symbol: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    side: Optional[str] = None,
    limit: int = 100,
    auth: bool = Depends(verify_api_key)
):
    orders = await repo.get_orders(symbol=symbol, limit=limit)
    entries = []
    for o in orders:
        if side and o.side != side:
            continue
        if start_date and o.filled_at.date().isoformat() < start_date:
            continue
        if end_date and o.filled_at.date().isoformat() > end_date:
            continue
        entries.append({
            "id": o.id,
            "symbol": o.symbol,
            "side": o.side,
            "quantity": o.quantity,
            "price": o.price,
            "order_type": o.order_type,
            "fees": o.fees,
            "timestamp": o.filled_at.isoformat(),
            "value": o.quantity * o.price,
        })
    return {"status": "success", "data": {"entries": entries, "count": len(entries)}}


@router.get("/analytics")
async def get_analytics(auth: bool = Depends(verify_api_key)):
    trades = await repo.get_closed_trades()
    summary = paper_desk.get_summary()
    metrics = calculate_performance_metrics(trades, initial_capital=summary["initial_capital"])

    # Add current portfolio metrics
    metrics.update({
        "current_cash": summary["cash"],
        "current_invested": summary["invested"],
        "current_unrealized": summary["unrealized_pnl"],
        "open_positions": summary["open_positions_count"],
        "total_portfolio_value": summary["total_portfolio_value"],
    })
    return {"status": "success", "data": metrics}


@router.get("/export")
async def export_trades(format: str = Query("csv", pattern="^(csv|json)$"), auth: bool = Depends(verify_api_key)):
    trades = await repo.get_closed_trades()
    orders = await repo.get_orders(limit=2000)

    if format == "json":
        return {"status": "success", "data": {"trades": trades, "orders": [o.__dict__ for o in orders]}}

    # CSV
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Symbol", "Side", "Quantity", "Price", "Value", "P&L", "Fees", "Order Type"])
    for o in orders:
        pnl = ""
        writer.writerow([
            o.filled_at.date().isoformat(),
            o.symbol,
            o.side,
            o.quantity,
            o.price,
            o.quantity * o.price,
            pnl,
            o.fees,
            o.order_type
        ])

    from fastapi.responses import StreamingResponse
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode()),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=paper_trades_{datetime.now().strftime('%Y%m%d')}.csv"}
    )


@router.get("/equity-curve")
async def get_equity_curve(days: int = Query(30, ge=1, le=365), auth: bool = Depends(verify_api_key)):
    trades = await repo.get_closed_trades()
    summary = paper_desk.get_summary()

    # Reconstruct equity from trades
    equity = [{"date": "2024-01-01", "value": summary["initial_capital"]}]
    running = summary["initial_capital"]
    for t in sorted(trades, key=lambda x: x.get("exit_date", "")):
        running += t.get("realized_pnl", 0)
        equity.append({"date": t["exit_date"], "value": round(running, 2)})
    equity.append({"date": datetime.now().date().isoformat(), "value": summary["total_portfolio_value"]})

    return {"status": "success", "data": {"equity": equity[-days:]}}


# Reuse existing portfolio endpoint
@router.get("/portfolio")
async def get_paper_portfolio(auth: bool = Depends(verify_api_key)):
    quotes = upstox_engine.get_latest_quotes()
    paper_desk.update_mtm(quotes, engine=upstox_engine)
    summary = paper_desk.get_summary()
    summary["virtual_cash"] = summary.get("cash", 0.0)
    return summary


# --- Backtest Comparison ---
backtester = IntradayBacktester()
upstox_client = UpstoxClient()

@router.get("/compare/backtest")
async def compare_with_backtest(
    symbol: str = Query(None),
    days: int = Query(30, ge=1, le=180),
    auth: bool = Depends(verify_api_key)
):
    # Get paper trades
    trades = await repo.get_closed_trades()
    if symbol:
        trades = [t for t in trades if t["symbol"] == symbol]
    # Filter by date
    from datetime import datetime, timedelta
    cutoff = (datetime.now() - timedelta(days=days)).date().isoformat()
    trades = [t for t in trades if t.get("exit_date", "") >= cutoff]

    # Run backtest for same symbols/period
    symbols = set(t["symbol"] for t in trades) or {"RELIANCE"}
    all_signals = []
    for sym in symbols:
        try:
            candles = await upstox_client.get_candles(sym, interval="5minute")
            if candles:
                result = backtester.run_orb_backtest(sym, candles)
                for bt in result.get("trades", []):
                    all_signals.append({
                        "symbol": sym,
                        "date": bt.get("entry_time", "").split("T")[0],
                        "signal": "BUY",
                        "entry": bt.get("entry_price"),
                        "exit": bt.get("exit_price"),
                        "pnl": bt.get("pnl", 0)
                    })
        except Exception as e:
            pass

    comparison = compare_paper_vs_backtest(trades, all_signals)
    return {"status": "success", "data": comparison}


# --- Auto-Trade Configuration ---
class AutoTradeConfig(BaseModel):
    enabled: bool
    signal_sources: List[str] = ["orb", "confluence"]
    min_confluence_score: int = 7
    max_positions: int = 5
    position_size_pct: float = 0.15

@router.get("/auto-trade/config")
async def get_auto_trade_config(auth: bool = Depends(verify_api_key)):
    return {"status": "success", "data": {
        "enabled": paper_desk.auto_trade_enabled if hasattr(paper_desk, 'auto_trade_enabled') else False,
        "config": paper_desk.auto_trade_config if hasattr(paper_desk, 'auto_trade_config') else {}
    }}

@router.post("/auto-trade/config")
async def set_auto_trade_config(req: AutoTradeConfig, auth: bool = Depends(verify_api_key)):
    paper_desk.auto_trade_enabled = req.enabled
    paper_desk.auto_trade_config = req.dict()
    paper_desk._save_state()
    return {"status": "success", "data": {"enabled": req.enabled}}

@router.post("/auto-trade/scan-now")
async def auto_trade_scan_now(auth: bool = Depends(verify_api_key)):
    """Manually trigger auto-trade scan."""
    if not getattr(paper_desk, 'auto_trade_enabled', False):
        raise HTTPException(400, "Auto-trade not enabled")
    executed = await paper_desk.auto_trade_scan(upstox_engine)
    return {"status": "success", "data": {"executed": executed}}