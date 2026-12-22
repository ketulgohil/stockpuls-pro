"""Paper trading API endpoints."""
from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, timedelta
import csv
import io

from core.intraday.paper_trial import PaperTrialDesk
from core.trader_core.calendar import IST
from core.trader_core.service import MarketDataService
from api.market import market_sessions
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

# The review trial has its own ledger and never submits broker orders.
trial_desk = PaperTrialDesk("data/paper_auto_trial.json")


class TrialControl(BaseModel):
    enabled: bool


class StrategyModesRequest(BaseModel):
    modes: dict[str, str]


@router.get("/eligible-stocks")
async def get_eligible_stocks(indicator: Optional[str] = None):
    """Return stocks currently eligible for each configured indicator/strategy."""
    from pathlib import Path
    import json
    from core.intraday.paper_trial import STRATEGY_LABELS, _load_video_watchlist

    runs = trial_desk.discovery.state.get("runs", {})
    latest_complete = next(
        (day for day in sorted(runs.keys(), reverse=True) if runs[day].get("complete")),
        None,
    )
    video_watch = _load_video_watchlist()
    quotes = upstox_engine.get_latest_quotes() or {}

    def _quote_for(sym: str) -> dict:
        clean = sym.upper().removesuffix(".NS")
        return quotes.get(clean) or quotes.get(f"{clean}.NS") or {}

    items_by_symbol: dict[str, dict] = {}

    def _ensure(sym: str) -> dict:
        clean = sym.upper().removesuffix(".NS")
        if clean not in items_by_symbol:
            q = _quote_for(clean)
            ltp = q.get("last_price") or q.get("ltp") or q.get("close")
            chg_pct = q.get("change_percent")
            items_by_symbol[clean] = {
                "symbol": clean,
                "ltp": float(ltp) if ltp else None,
                "change_percent": float(chg_pct) if chg_pct is not None else None,
                "indicators": [],
                "video_watch": clean in video_watch,
                "session_date": latest_complete,
                "reference_levels": {},
                "signals": [],
            }
        return items_by_symbol[clean]

    # 1. Latest completed daily discovery setups
    if latest_complete:
        for sym, rec in (runs[latest_complete].get("candidates") or {}).items():
            if rec.get("status") != "setup":
                continue
            tags = rec.get("setup_tags") or []
            if not tags:
                continue
            item = _ensure(sym)
            item["reference_levels"] = rec.get("reference_levels") or {}
            if item["ltp"] is None and item["reference_levels"].get("close"):
                item["ltp"] = float(item["reference_levels"]["close"])
            for tag in tags:
                if tag not in item["indicators"]:
                    item["indicators"].append(tag)

    # 2. Video watchlist stocks
    for sym in sorted(video_watch):
        item = _ensure(sym)
        if "video_watch" not in item["indicators"]:
            item["indicators"].append("video_watch")

    # 3. Current/live trial candidates (agp123r, confluence, orb, etc.)
    for cand in (trial_desk.candidates or []):
        sym = cand.get("symbol")
        strat = cand.get("strategy")
        if not sym or not strat:
            continue
        item = _ensure(sym)
        if strat not in item["indicators"]:
            item["indicators"].append(strat)
        item["signals"].append({
            "strategy": strat,
            "mode": cand.get("mode", "shadow"),
            "entry_price": cand.get("entry_price"),
            "stop_loss": cand.get("stop_loss"),
            "target": cand.get("target"),
            "result": cand.get("result"),
        })

    rows = list(items_by_symbol.values())
    if indicator and indicator != "all":
        rows = [r for r in rows if indicator in r["indicators"]]

    # Sort: video watchlist first, then most matching indicators, then RSI descending
    rows.sort(
        key=lambda r: (
            -int(r["video_watch"]),
            -len(r["indicators"]),
            -(float(r["reference_levels"].get("rsi") or 0.0)),
            r["symbol"],
        )
    )

    counts: dict[str, int] = {}
    for r in items_by_symbol.values():
        for tag in r["indicators"]:
            counts[tag] = counts.get(tag, 0) + 1

    return {
        "session_date": latest_complete,
        "total": len(rows),
        "all_count": len(items_by_symbol),
        "counts": counts,
        "labels": {
            **STRATEGY_LABELS,
            "video_watch": "Video Watchlist",
        },
        "modes": trial_desk.strategy_modes,
        "stocks": rows,
    }


@router.get("/auto-trial")
async def get_auto_trial(auth: bool = Depends(verify_api_key)):
    return trial_desk.review()


@router.get("/auto-trial/discovery")
async def get_auto_trial_discovery(session: Optional[str] = None, auth: bool = Depends(verify_api_key)):
    """Shadow-mode daily setup discovery for a completed session."""
    if session and session not in trial_desk.discovery.state.get("runs", {}):
        raise HTTPException(404, "No discovery run stored for %s" % session)
    return trial_desk.discovery.review(session)


@router.get("/auto-trial/review")
async def get_auto_trial_review(
    session: Optional[str] = None,
    strategy: Optional[str] = None,
    auth: bool = Depends(verify_api_key),
):
    """Persisted candidate decisions, fills, exits, and costs by session."""
    if session:
        try:
            datetime.strptime(session, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, "session wants YYYY-MM-DD, not %r" % session)
    return trial_desk.review_history.review(session, strategy)


@router.put("/auto-trial")
async def set_auto_trial(req: TrialControl, auth: bool = Depends(verify_api_key)):
    trial_desk.set_enabled(req.enabled)
    return trial_desk.review()


@router.put("/auto-trial/strategies")
async def set_auto_trial_strategies(req: StrategyModesRequest, auth: bool = Depends(verify_api_key)):
    """Move individual strategies between shadow and live paper execution."""
    try:
        trial_desk.set_strategy_modes(req.modes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return trial_desk.review()


async def paper_discovery_loop():
    """Shadow daily discovery on its own task so it never delays intraday scans."""
    import asyncio
    import logging

    logger = logging.getLogger(__name__)
    while True:
        try:
            await asyncio.to_thread(trial_desk.run_discovery, datetime.now(IST))
        except Exception:
            logger.exception("Daily setup discovery failed")
        await asyncio.sleep(60)


async def paper_trial_loop():
    import asyncio
    import logging

    logger = logging.getLogger(__name__)
    next_schedule_attempt = None
    schedule_day = None
    windows = []
    while True:
        now = datetime.now(IST)
        if trial_desk.auto_trade_enabled or any(p["status"] == "OPEN" for p in trial_desk.positions):
            try:
                if next_schedule_attempt is None or now >= next_schedule_attempt:
                    next_schedule_attempt = now + timedelta(minutes=5)
                    payload = await asyncio.to_thread(market_sessions, now.date())
                    windows = [
                        (datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"]))
                        for row in payload["exchanges"].get("NSE", [])
                    ]
                    schedule_day = now.date()
                    trial_desk.schedule_available = True
                if trial_desk.schedule_available:
                    trial_desk.scan(upstox_engine, datetime.now(IST), windows)
                else:
                    trial_desk.scan(upstox_engine, now, [])
                    trial_desk.status = "schedule_unavailable"
            except HTTPException:
                trial_desk.schedule_available = schedule_day == now.date()
                trial_desk.scan(upstox_engine, now, windows if trial_desk.schedule_available else [])
                if not trial_desk.schedule_available:
                    trial_desk.status = "schedule_unavailable"
            except Exception:
                trial_desk.status = "scan_error"
                logger.exception("Paper trial scan failed")
        await asyncio.sleep(15)


async def paper_trial_backfill_loop():
    """Recover completed candles independently of quote and exit monitoring."""
    import asyncio
    import logging

    logger = logging.getLogger(__name__)
    tape_start = None
    attempted = {}
    while True:
        tape = trial_desk.tape
        now = datetime.now(IST)
        if tape and tape.start != tape_start:
            tape_start = tape.start
            attempted.clear()
        if (trial_desk.auto_trade_enabled and trial_desk.status in {"scanning", "warming_up"}
                and tape and tape.end and tape.start + timedelta(minutes=15) <= now < tape.end):
            symbols = [symbol for symbol in tape.quotes if tape.has_candle_gap(symbol, now)
                       and now - attempted.get(symbol, tape.start) >= timedelta(minutes=2)]
            symbols.sort(key=lambda symbol: (attempted.get(symbol, tape.start), symbol))
            if symbols:
                provider = MarketDataService()
                batch = symbols[:4]
                attempted.update(dict.fromkeys(batch, now))
                results = await asyncio.gather(*(
                    asyncio.to_thread(provider.get_intraday_bars, symbol, start=tape.start, end=now)
                    for symbol in batch
                ), return_exceptions=True)
                if trial_desk.tape is tape:
                    for symbol, result in zip(batch, results):
                        if isinstance(result, Exception):
                            logger.warning("Paper trial candle recovery failed for %s: %s", symbol, result)
                        else:
                            tape.restore_bars(symbol, result, now)
                            upstox_engine.set_recovered_bars(symbol, [
                                row for row in tape.get_5m_candles(symbol) if row.get("verified")
                            ])
        await asyncio.sleep(5)
