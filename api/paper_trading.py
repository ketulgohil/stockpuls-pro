"""Paper trading API endpoints."""
from fastapi import APIRouter, HTTPException, Query, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List
from datetime import datetime, timedelta, timezone
import csv
import io
import logging
import math
import uuid

logger = logging.getLogger("paper_trading_api")

from core.intraday.paper_trial import PaperTrialDesk
from core.intraday.paper_trading import stable_scan_id
from core.trader_core.calendar import IST
from core.trader_core.service import MarketDataService
from api.market import market_sessions
from core.paper_trading_repo import MANUAL_STARTING_CAPITAL, IdempotencyConflictError, PaperTradingRepo, trade_fingerprint
from core.state_store import PersistenceError
from core.paper_trading_analytics import calculate_performance_metrics
from core.paper_backtest_compare import compare_paper_vs_backtest
from core.auth import require_operator, verify_api_key
from core.intraday.backtest import IntradayBacktester
from core.upstox.client import UpstoxClient
from core.upstox.stream import quote_trade_time, upstox_engine

# Import the global paper_desk instance from upstox_trading
from api.upstox_trading import (
    PaperOrderRequest, PaperPersistenceRoute, execute_paper_order, marked_manual_portfolio,
    paper_desk, paper_repo as repo, reset_paper_portfolio,
)

router = APIRouter(prefix="/api/paper", tags=["paper-trading"], route_class=PaperPersistenceRoute)


def _normalize_quote_timestamp(value):
    """Return a UTC ISO timestamp for Upstox epoch or ISO timestamp forms."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(float(value)):
                return None
            numeric = float(value)
            seconds = numeric / 1000.0 if abs(numeric) >= 100_000_000_000 else numeric
            parsed = datetime.fromtimestamp(seconds, timezone.utc)
        else:
            raw = str(value).strip()
            if not raw:
                return None
            if raw.isdigit() or (raw.startswith("-") and raw[1:].isdigit()):
                numeric = float(raw)
                seconds = numeric / 1000.0 if abs(numeric) >= 100_000_000_000 else numeric
                parsed = datetime.fromtimestamp(seconds, timezone.utc)
            else:
                try:
                    numeric = float(raw)
                except ValueError:
                    parsed = quote_trade_time(raw)
                else:
                    if not math.isfinite(numeric):
                        return None
                    seconds = numeric / 1000.0 if abs(numeric) >= 100_000_000_000 else numeric
                    parsed = datetime.fromtimestamp(seconds, timezone.utc)
                if parsed is None:
                    return None
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return parsed.astimezone(timezone.utc).isoformat()



def _current_paper_equity(desk, cash: Optional[float] = None) -> float:
    """Return the desk's current marked equity for HWM synchronization."""
    equity = float(cash if cash is not None else desk.cash)
    for position in desk.positions:
        if str(position.get("status") or "OPEN").upper() != "OPEN":
            continue
        price = position.get("current_price")
        if price is None:
            price = position.get("entry_price")
        try:
            equity += float(price) * float(position.get("quantity") or 0.0)
        except (TypeError, ValueError):
            continue
    return equity


def _risk_inputs(desk, engine=None):
    """Build server-owned, read-only inputs for the portfolio risk calculator."""
    from core.data_fetcher import SECTOR_MAP

    sector_map = {
        str(symbol).upper().removesuffix(".NS"): sector
        for symbol, sector in SECTOR_MAP.items()
        if sector
    }
    quotes = engine.get_latest_quotes() if engine is not None else {}
    quotes = quotes or {}
    positions = []
    latest_mark_time = None
    for position in desk.positions:
        snapshot = dict(position)
        symbol = str(snapshot.get("symbol") or "").upper().removesuffix(".NS")
        quote = quotes.get(symbol) or quotes.get(f"{symbol}.NS") or {}
        if isinstance(quote, dict):
            if quote.get("last_price") is not None:
                snapshot["current_price"] = quote["last_price"]
            mark_time = (
                quote.get("last_trade_time")
                or quote.get("provider_timestamp")
                or quote.get("timestamp")
            )
            normalized_time = _normalize_quote_timestamp(mark_time)
            if normalized_time:
                snapshot["mark_timestamp"] = normalized_time
                normalized_dt = datetime.fromisoformat(normalized_time)
                if latest_mark_time is None or normalized_dt > latest_mark_time:
                    latest_mark_time = normalized_dt
            elif mark_time is not None:
                # Keep the mark explicitly un-timestamped without forwarding
                # the malformed provider value to the risk calculator.
                snapshot["mark_timestamp"] = ""
        positions.append(snapshot)
    return {
        "positions": positions,
        "sector_map": sector_map,
        "correlation_returns": getattr(desk, "correlation_returns", None),
        "mark_freshness_seconds": 90.0,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


class CapitalRequest(BaseModel):
    amount: float = Field(..., gt=0)
    note: Optional[str] = ""
    idempotency_key: Optional[str] = None


@router.get("/capital")
async def get_capital(auth: bool = Depends(verify_api_key)):
    account = await repo.get_authoritative_account_state()
    view = paper_desk.draft(account or {})
    summary = view.get_summary()
    return {
        "status": "success",
        "data": {
            "cash": summary["cash"],
            "initial_capital": summary["initial_capital"],
            "total_value": _current_paper_equity(view),
            "unrealized_pnl": summary["unrealized_pnl"],
            "realized_pnl": summary["realized_pnl"],
        }
    }


@router.post("/capital/add")
async def add_capital(req: CapitalRequest, auth: bool = Depends(verify_api_key)):
    order_id = req.idempotency_key or f"DEP_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

    try:
        _order, created, new_cash = await repo.apply_capital_movement(
            order_id=order_id,
            side="DEPOSIT",
            amount=req.amount,
            available_cash=MANUAL_STARTING_CAPITAL,
            initial_capital=MANUAL_STARTING_CAPITAL,
            project_account=paper_desk.project_account,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    if created:
        invalidate_reporting_cache()
    return {
        "status": "success",
        "data": {
            "order_id": order_id,
            "cash": new_cash,
            "duplicate": not created,
            "message": f"Added ₹{req.amount:,.2f}" if created else "Duplicate deposit ignored",
        },
    }


@router.post("/capital/withdraw")
async def withdraw_capital(req: CapitalRequest, auth: bool = Depends(verify_api_key)):
    order_id = req.idempotency_key or f"WDR_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

    # Fast-path idempotency replay (and parameter match) BEFORE balance validation.
    if req.idempotency_key:
        existing = await repo.get_order(req.idempotency_key, for_execution=True)
        if existing is not None:
            if (
                str(existing.symbol).upper() != "CASH"
                or str(existing.side).upper() != "WITHDRAWAL"
                or str(existing.order_type).upper() != "WITHDRAWAL"
                or abs(float(existing.quantity) - float(req.amount)) > 1e-9
            ):
                raise HTTPException(
                    409,
                    f"Idempotency key '{req.idempotency_key}' already used with different order parameters",
                )
            account = await repo.get_authoritative_account_state()
            return {
                "status": "success",
                "data": {
                    "cash": float(account["cash"]) if account else paper_desk.cash,
                    "duplicate": True,
                    "message": "Duplicate withdrawal ignored",
                },
            }

    try:
        _order, created, new_cash = await repo.apply_capital_movement(
            order_id=order_id,
            side="WITHDRAWAL",
            amount=req.amount,
            available_cash=MANUAL_STARTING_CAPITAL,
            initial_capital=MANUAL_STARTING_CAPITAL,
            project_account=paper_desk.project_account,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    if created:
        invalidate_reporting_cache()
    return {
        "status": "success",
        "data": {
            "order_id": order_id,
            "cash": new_cash,
            "duplicate": not created,
            "message": f"Withdrew ₹{req.amount:,.2f}" if created else "Duplicate withdrawal ignored",
        },
    }


@router.post("/capital/reset")
async def reset_capital(
    initial_capital: float = 1000000.0,
    idempotency_key: Optional[str] = None,
    auth: bool = Depends(verify_api_key),
):
    result = await reset_paper_portfolio(initial_capital, idempotency_key, auth)
    return {"status": "success", "data": result["summary"]}


class JournalNoteRequest(BaseModel):
    account_id: str = Field("auto_trial", min_length=1, max_length=64)
    note: str = Field("", max_length=2000)
    tags: Optional[List[str]] = None


@router.get("/journal/summary")
async def get_journal_summary(
    account_id: str = Query("auto_trial"),
    session_day: Optional[str] = Query(None),
    auth: bool = Depends(verify_api_key),
):
    """Deterministic daily summary over existing account-scoped decision/fill records."""
    from core.intraday.trade_journal import JournalAnnotationStore, build_journal_entries, summarize_journal_day

    ann_store = JournalAnnotationStore()
    decisions = trial_desk.decision_log if account_id == "auto_trial" else []
    entries = build_journal_entries(
        decisions,
        account_id=account_id,
        annotations=ann_store.get_for_account(account_id),
    )
    return summarize_journal_day(entries, account_id=account_id, session_day=session_day)


@router.post("/journal/{decision_id}/notes")
async def save_journal_note(
    decision_id: str,
    req: JournalNoteRequest,
    request: Request,
    auth: bool = Depends(verify_api_key),
):
    """Save operator note/tags separately from immutable execution records."""
    from core.intraday.trade_journal import JournalAnnotationStore

    ann_store = JournalAnnotationStore()
    actor = getattr(request.state, "auth_identity", None)
    try:
        record = ann_store.set_note(
            account_id=req.account_id,
            decision_id=decision_id,
            note=req.note,
            tags=req.tags,
            updated_by=actor,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"status": "success", "annotation": record}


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


_reporting_l1_cache = {}


def _reporting_cache_ttl() -> float:
    import os as _os
    try:
        return max(5.0, min(300.0, float(_os.getenv("PAPER_REPORTING_CACHE_TTL_SECONDS", "30"))))
    except (TypeError, ValueError):
        return 30.0


def _reporting_cache_get(key: str):
    import time as _time
    entry = _reporting_l1_cache.get(key)
    if entry is not None and _time.monotonic() < entry[1]:
        return entry[0]
    return None


def _reporting_cache_set(key: str, value):
    import time as _time
    ttl = _reporting_cache_ttl()
    if len(_reporting_l1_cache) >= 64:
        _reporting_l1_cache.clear()
    _reporting_l1_cache[key] = (value, _time.monotonic() + ttl)


def invalidate_reporting_cache() -> None:
    """Clear short-lived L1 reporting cache after account mutations."""
    _reporting_l1_cache.clear()


def _reporting_cache_is_bypassed() -> bool:
    """Never serve cached reporting data when the manual paper execution control is blocked."""
    try:
        from api import upstox_trading
        control = getattr(upstox_trading.paper_repo, "_controls", {}).get("manual_desk")
        if control is not None and control.locally_blocked:
            return True
    except Exception:
        pass
    return False


@router.get("/analytics")
async def get_analytics(auth: bool = Depends(verify_api_key)):
    cached = None if _reporting_cache_is_bypassed() else _reporting_cache_get("analytics")
    if cached is not None:
        return cached
    account, trades, _ = await repo.load_manual_reporting_snapshot()
    summary = paper_desk.draft(account).get_summary()
    metrics = calculate_performance_metrics(trades, initial_capital=summary["initial_capital"])

    # Add current portfolio metrics
    metrics.update({
        "current_cash": summary["cash"],
        "current_invested": summary["invested"],
        "current_unrealized": summary["unrealized_pnl"],
        "open_positions": summary["open_positions_count"],
        "total_portfolio_value": summary["total_portfolio_value"],
    })
    response = {"status": "success", "data": metrics}
    _reporting_cache_set("analytics", response)
    return response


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
    cache_key = f"equity_curve:{days}"
    cached = None if _reporting_cache_is_bypassed() else _reporting_cache_get(cache_key)
    if cached is not None:
        return cached
    account, trades, cash_flows = await repo.load_manual_reporting_snapshot(include_cash_flows=True)
    summary = paper_desk.draft(account).get_summary()
    equity = PaperTradingRepo.compute_equity_curve_from_events(
        trades,
        cash_flows,
        summary["initial_capital"],
        summary["total_portfolio_value"],
        days=days,
    )
    response = {"status": "success", "data": {"equity": equity}}
    _reporting_cache_set(cache_key, response)
    return response


def _risk_hwm_metadata(desk):
    """Expose persisted HWM state without trusting caller-supplied inputs."""
    hwm_at = getattr(desk, "equity_high_water_mark_at", None)
    legacy_initialized = bool(
        getattr(desk, "equity_high_water_mark_legacy_initialized", False)
    )
    persisted = bool(getattr(desk, "equity_high_water_mark_persisted", False))
    if not legacy_initialized and getattr(desk, "equity_high_water_mark", None) is not None:
        # Both HWM fields identify persisted desk state even if the scalar
        # metadata was replaced independently.
        persisted = persisted or hwm_at is not None
    return hwm_at, persisted, legacy_initialized


@router.get("/risk-summary")
async def get_portfolio_risk_summary(
    account_id: str = Query("auto_trial"),
    auth: bool = Depends(verify_api_key),
):
    """Read-only Portfolio Risk Intelligence snapshot scoped to one paper account."""
    from core.intraday.portfolio_risk import compute_portfolio_risk_summary

    if account_id == "auto_trial":
        inputs = _risk_inputs(trial_desk, upstox_engine)
        hwm_at, hwm_persisted, hwm_legacy_initialized = _risk_hwm_metadata(trial_desk)
        return compute_portfolio_risk_summary(
            account_id="auto_trial",
            cash=trial_desk.cash,
            initial_capital=trial_desk.initial_capital,
            positions=inputs["positions"],
            risk_config=trial_desk.risk_config,
            sector_map=inputs["sector_map"],
            high_water_equity=trial_desk.equity_high_water_mark,
            high_water_equity_persisted=hwm_persisted,
            high_water_equity_legacy_initialized=hwm_legacy_initialized,
            equity_high_water_mark_at=hwm_at,
            as_of=inputs["as_of"],
            mark_freshness_seconds=inputs["mark_freshness_seconds"],
            correlation_returns=inputs["correlation_returns"],
            now=inputs["as_of"],
        )
    if account_id == "manual_desk":
        account = await repo.get_authoritative_account_state()
        view = paper_desk.draft(account or {})
        inputs = _risk_inputs(view, upstox_engine)
        hwm_at, hwm_persisted, hwm_legacy_initialized = _risk_hwm_metadata(view)
        return compute_portfolio_risk_summary(
            account_id="manual_desk",
            cash=view.cash,
            initial_capital=view.initial_capital,
            positions=inputs["positions"],
            risk_config={},
            sector_map=inputs["sector_map"],
            high_water_equity=view.equity_high_water_mark,
            high_water_equity_persisted=hwm_persisted,
            high_water_equity_legacy_initialized=hwm_legacy_initialized,
            equity_high_water_mark_at=hwm_at,
            as_of=inputs["as_of"],
            mark_freshness_seconds=inputs["mark_freshness_seconds"],
            correlation_returns=inputs["correlation_returns"],
            now=inputs["as_of"],
        )
    raise HTTPException(400, f"Unsupported account_id: {account_id}")


@router.get("/portfolio")
async def get_paper_portfolio(auth: bool = Depends(verify_api_key)):
    summary = await marked_manual_portfolio()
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
    product_type: str = "MIS"

@router.get("/auto-trade/config")
async def get_auto_trade_config(auth: bool = Depends(verify_api_key)):
    account = await repo.load_manual_account()
    return {"status": "success", "data": {
        "enabled": account.get("auto_trade_enabled", False),
        "config": account.get("auto_trade_config", paper_desk.auto_trade_config),
    }}

@router.post("/auto-trade/config")
async def set_auto_trade_config(req: AutoTradeConfig, auth: bool = Depends(verify_api_key)):
    account = await repo.set_manual_auto_trade_config(req.model_dump())
    paper_desk.project_account(account)
    return {"status": "success", "data": {"enabled": req.enabled}}

@router.post("/auto-trade/scan-now")
async def auto_trade_scan_now(
    scan_id: Optional[str] = Query(None, min_length=1, max_length=128),
    auth: bool = Depends(verify_api_key),
):
    """Manually trigger auto-trade scan."""
    if scan_id is None:
        scan_id = stable_scan_id(upstox_engine)
    account = await repo.load_manual_account(for_execution=True)
    paper_desk.project_account(account)
    if not account.get("auto_trade_enabled", False):
        raise HTTPException(400, "Auto-trade not enabled")

    async def execute(**order):
        payload = {
            **order,
            "idempotency_key": order["idempotency_key"],
        }
        await execute_paper_order(PaperOrderRequest(**payload), auth)

    executed = await paper_desk.auto_trade_scan(upstox_engine, execute=execute, scan_id=scan_id)
    return {"status": "success", "data": {"executed": executed}}

# The review trial has its own ledger and never submits broker orders.
trial_desk = PaperTrialDesk("data/paper_auto_trial.json", db_key="paper_auto_trial")


class TrialControl(BaseModel):
    model_config = ConfigDict(strict=True)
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
        "modes": {k: trial_desk.strategy_mode(k) for k in trial_desk.strategy_modes},
        "stocks": rows,
    }


@router.get("/auto-trial")
async def get_auto_trial(auth: bool = Depends(verify_api_key)):
    import asyncio

    view = await asyncio.to_thread(trial_desk.portfolio_view)
    if view is None:
        raise HTTPException(503, {
            "data_status": "unavailable", "data_source": "none",
            "execution_suspended": True, "requires_reconciliation": True,
            "message": "Portfolio data unavailable",
        })
    return view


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


class ManualTrialOrderRequest(BaseModel):
    symbol: str
    side: str
    quantity: int
    price: float
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    tag: Optional[str] = None
    idempotency_key: str = Field(..., min_length=1, max_length=128)


class UpdatePositionLevelsRequest(BaseModel):
    stop_loss: Optional[float] = None
    target: Optional[float] = None


@router.patch("/auto-trial/positions/{position_id}")
async def update_auto_trial_position_levels(
    position_id: str,
    req: UpdatePositionLevelsRequest,
    auth: bool = Depends(verify_api_key),
):
    """Update stop-loss and/or target for an OPEN paper auto-trial position."""
    try:
        updated = trial_desk.update_position_levels(
            position_id,
            stop_loss=req.stop_loss,
            target=req.target,
        )
        return {"status": "success", "position": updated, "account": trial_desk.review()}
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/auto-trial/order")
async def place_manual_trial_order(
    req: ManualTrialOrderRequest,
    auth: bool = Depends(verify_api_key),
):
    """Place a manual paper BUY/SELL order against the unified auto-trial ledger."""
    clean_symbol = req.symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    side = req.side.upper().strip()
    if not clean_symbol:
        raise HTTPException(400, "Valid symbol is required")
    if side not in ("BUY", "SELL"):
        raise HTTPException(400, "side must be BUY or SELL")
    if req.quantity <= 0:
        raise HTTPException(400, "Quantity must be positive")
    if not math.isfinite(req.price) or req.price <= 0:
        raise HTTPException(400, "Valid price is required")

    def execute():
        now_iso = datetime.now(IST).isoformat()
        if side == "BUY":
            stop_loss = float(req.stop_loss) if req.stop_loss and req.stop_loss > 0 else round(req.price * 0.95, 2)
            target = float(req.target) if req.target and req.target > 0 else round(req.price * 1.10, 2)
            notes = (req.tag or "").strip() or "Manual order"
            return trial_desk.execute_buy(
                clean_symbol,
                int(req.quantity),
                stop_loss,
                target,
                notes=notes,
                entry_price=float(req.price),
                entry_time=now_iso,
                price_source="manual_order",
                fee=req.price * req.quantity * trial_desk._execution_config()["fee_bps"] / 10_000,
                metadata={
                    "session_day": now_iso[:10],
                    "strategy": "manual",
                    "signal_source": notes,
                    "direction": "LONG",
                    "product_type": "CNC",
                },
            )
        # Manual trial exits close one complete position.
        open_match = next(
            (p for p in trial_desk.positions
             if p.get("status") == "OPEN" and p.get("symbol") == clean_symbol and p["quantity"] == req.quantity),
            None,
        )
        if not open_match:
            raise ValueError(f"No open paper position for {req.quantity} shares of {clean_symbol} to sell")
        return trial_desk.close_position(
            open_match["id"],
            exit_price=float(req.price),
            reason="MANUAL_EXIT",
            exit_time=now_iso,
        )

    try:
        fingerprint = trade_fingerprint({
            **req.model_dump(exclude={"idempotency_key", "symbol", "side"}),
            "symbol": clean_symbol, "side": side,
        })
        position, replay = trial_desk.apply_manual_order(req.idempotency_key, fingerprint, execute)
        return {"status": "success", "position": position, "account": trial_desk.review(), "duplicate": replay}
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except PersistenceError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.put("/auto-trial")
async def set_auto_trial(req: TrialControl, auth: bool = Depends(verify_api_key)):
    trial_desk.set_enabled(req.enabled)
    return trial_desk.review()


class TrialCapitalRequest(BaseModel):
    initial_capital: float = Field(..., gt=0)


@router.put("/auto-trial/capital")
async def set_auto_trial_capital(req: TrialCapitalRequest, auth: bool = Depends(verify_api_key)):
    try:
        trial_desk.set_initial_capital(req.initial_capital)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return trial_desk.review()


@router.post("/auto-trial/reconcile-resume")
async def reconcile_auto_trial(_operator=Depends(require_operator)):
    trial_desk.reconcile_and_resume()
    return trial_desk.review()


@router.put("/auto-trial/strategies")
async def set_auto_trial_strategies(req: StrategyModesRequest, auth: bool = Depends(verify_api_key)):
    """Move individual strategies between shadow and live paper execution."""
    try:
        trial_desk.set_strategy_modes(req.modes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return trial_desk.review()


class StrategyConfigUpdate(BaseModel):
    label: Optional[str] = None
    enabled: Optional[bool] = None
    mode: Optional[str] = None
    direction: Optional[str] = None
    timeframe: Optional[str] = None
    htf_timeframe: Optional[str] = None
    min_alignment_score: Optional[float] = None
    exit_alignment_threshold: Optional[float] = None
    entry_conditions: Optional[list[dict]] = None
    exit_conditions: Optional[list[str]] = None
    stop_loss_type: Optional[str] = None
    stop_loss_atr_mult: Optional[float] = None
    reward_risk: Optional[float] = None
    trailing_stop_enabled: Optional[bool] = None
    trailing_stop_atr_mult: Optional[float] = None
    max_holding_minutes: Optional[int] = None
    risk_per_trade_pct: Optional[float] = None
    max_positions: Optional[int] = None
    max_trades_per_day: Optional[int] = None

    @field_validator("enabled", "trailing_stop_enabled", mode="before")
    @classmethod
    def _strict_bool(cls, v):
        if v is not None and type(v) is not bool:
            raise ValueError("must be a boolean")
        return v


class RiskConfigUpdate(BaseModel):
    selection_mode: Optional[str] = None
    fixed_strategy_id: Optional[str] = None
    product_type: Optional[str] = None
    risk_config: Optional[dict] = None


class KillSwitchRequest(BaseModel):
    active: bool
    reason: Optional[str] = "Manual emergency kill switch"
    close_existing: Optional[bool] = None


class IndicatorBacktestRequest(BaseModel):
    strategy_id: str
    symbol: str = "RELIANCE"
    interval: str = "5minute"
    initial_capital: float = 50000.0


@router.get("/auto-trial/indicators/catalog")
async def get_indicator_catalog(auth: bool = Depends(verify_api_key)):
    """Return available indicators, exit conditions, and market regimes for the strategy builder."""
    from core.intraday.indicator_rules import (
        CONDITION_CATALOG,
        EXIT_CONDITION_CATALOG,
        MARKET_REGIMES,
        REGIME_STRATEGY_MAP,
        SELECTION_MODES,
    )
    return {
        "entry_conditions": CONDITION_CATALOG,
        "exit_conditions": EXIT_CONDITION_CATALOG,
        "market_regimes": list(MARKET_REGIMES),
        "regime_strategy_map": REGIME_STRATEGY_MAP,
        "selection_modes": list(SELECTION_MODES),
    }


@router.get("/auto-trial/regime")
async def get_market_regime_snapshot(
    symbol: str = Query("RELIANCE"),
    timeframe: str = Query("5m"),
    auth: bool = Depends(verify_api_key),
):
    """Read-only Market Regime Engine v2 snapshot for an instrument.

    Regime classification is a research/filtering input only and never grants
    strategy approval or execution permission.
    """
    from core.indicators import compute_indicator_snapshot
    from core.intraday.indicator_rules import detect_market_regime, select_strategies_for_regime

    clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    bars = upstox_engine.get_5m_candles(clean_sym) or []
    snap = compute_indicator_snapshot(bars) if bars else {"valid": False, "bar_count": 0}
    as_of = bars[-1].get("timestamp") if bars else None
    prev = (trial_desk.market_regimes or {}).get(clean_sym, {})
    prev_regime = prev.get("regime") if isinstance(prev, dict) else (prev if isinstance(prev, str) else None)
    regime_info = detect_market_regime(
        snap,
        scope="market" if clean_sym in {"NIFTY", "NIFTY50", "BANKNIFTY"} else "instrument",
        instrument_id=clean_sym,
        timeframe=timeframe,
        as_of=as_of,
        previous_regime=prev_regime,
    )
    matched = select_strategies_for_regime(
        trial_desk.strategy_configs,
        regime_info["regime"],
        selection_mode="regime_auto",
    )
    eligible_ids = []
    blocked_reasons = []
    for cfg in matched:
        sid = cfg["strategy_id"]
        approval = trial_desk.strategy_approvals.get(sid) or {}
        if approval.get("status") == "approved" and bool(approval.get("verified")):
            eligible_ids.append(sid)
        else:
            blocked_reasons.append({"strategy_id": sid, "reason": "approval_required"})
    regime_info["eligible_strategy_ids"] = eligible_ids
    regime_info["blocked_reasons"] = blocked_reasons
    return regime_info


class StrategyApproveRequest(BaseModel):
    verified: Optional[bool] = None
    approved_by: Optional[str] = None
    activate_live: bool = False
    reason: Optional[str] = None
    expected_version: Optional[int] = None
    expected_config_hash: Optional[str] = None
    artifact_id: Optional[str] = None
    artifact_hash: Optional[str] = None


class StrategyRevokeRequest(BaseModel):
    revoked_by: Optional[str] = None
    reason: Optional[str] = None


@router.get("/auto-trial/strategies/configs")
async def get_strategy_configs(auth: bool = Depends(verify_api_key)):
    """Return all configurable indicator-driven strategies, versions, and approvals."""
    return {
        "selection_mode": trial_desk.selection_mode,
        "fixed_strategy_id": trial_desk.fixed_strategy_id,
        "strategies": trial_desk.strategy_configs,
        "approvals": trial_desk.strategy_approvals,
    }


@router.post("/auto-trial/strategies/{strategy_id}/approve")
async def approve_trial_strategy_endpoint(
    strategy_id: str,
    req: StrategyApproveRequest,
    request: Request,
    _op=Depends(require_operator),
):
    """Operator endpoint to explicitly approve a built-in trial strategy version."""
    auth_identity = getattr(request.state, "auth_identity", None)
    try:
        approval = trial_desk.approve_trial_strategy(
            strategy_id,
            approved_by=req.approved_by,
            authenticated_identity=auth_identity,
            verified=req.verified,
            reason=req.reason,
            expected_version=req.expected_version,
            expected_config_hash=req.expected_config_hash,
            artifact_id=req.artifact_id,
            artifact_hash=req.artifact_hash,
            activate_live=req.activate_live,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {
        "status": "success",
        "approval": approval,
        "mode": trial_desk.strategy_mode(strategy_id),
    }


@router.post("/auto-trial/strategies/{strategy_id}/revoke")
async def revoke_trial_strategy_endpoint(
    strategy_id: str,
    req: StrategyRevokeRequest,
    request: Request,
    _op=Depends(require_operator),
):
    """Operator endpoint to revoke a trial strategy approval and demote it to shadow."""
    auth_identity = getattr(request.state, "auth_identity", None)
    try:
        approval = trial_desk.revoke_trial_strategy(
            strategy_id,
            revoked_by=req.revoked_by,
            authenticated_identity=auth_identity,
            reason=req.reason,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {
        "status": "success",
        "approval": approval,
        "mode": trial_desk.strategy_mode(strategy_id),
    }


@router.put("/auto-trial/strategies/{strategy_id}")
async def update_strategy_config(
    strategy_id: str,
    req: StrategyConfigUpdate,
    auth: bool = Depends(verify_api_key),
):
    """Update and version a configurable indicator strategy."""
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if "mode" in updates and updates["mode"] not in ("shadow", "live"):
        raise HTTPException(400, "mode must be 'shadow' or 'live'")
    try:
        updated = trial_desk.update_strategy_config(strategy_id, updates)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"status": "success", "strategy": updated}


@router.get("/auto-trial/risk-config")
async def get_risk_config(auth: bool = Depends(verify_api_key)):
    return {
        "selection_mode": trial_desk.selection_mode,
        "fixed_strategy_id": trial_desk.fixed_strategy_id,
        "product_type": trial_desk.product_type,
        "risk_config": trial_desk.risk_config,
        "kill_switch": trial_desk.kill_switch,
    }


@router.put("/auto-trial/risk-config")
async def update_risk_config(req: RiskConfigUpdate, auth: bool = Depends(verify_api_key)):
    try:
        trial_desk.update_risk_controls(
            req.selection_mode, req.fixed_strategy_id, req.product_type, req.risk_config,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {
        "status": "success",
        "selection_mode": trial_desk.selection_mode,
        "fixed_strategy_id": trial_desk.fixed_strategy_id,
        "product_type": trial_desk.product_type,
        "risk_config": trial_desk.risk_config,
    }


@router.post("/auto-trial/kill-switch")
async def set_kill_switch(req: KillSwitchRequest, auth: bool = Depends(verify_api_key)):
    if req.active:
        state = trial_desk.trigger_kill_switch(
            reason=req.reason or "Manual emergency kill switch",
            close_existing=req.close_existing,
        )
    else:
        state = trial_desk.reset_kill_switch()
    return {"status": "success", "kill_switch": state, "engine_status": trial_desk.status}


@router.get("/auto-trial/decisions")
async def get_trade_decisions(
    symbol: Optional[str] = None,
    strategy: Optional[str] = None,
    action: Optional[str] = None,
    limit: int = Query(100, ge=1, le=200),
    auth: bool = Depends(verify_api_key),
):
    """Return explainable decision transparency history for generated, rejected, and closed trades."""
    rows = list(reversed(trial_desk.decision_log))
    if symbol:
        clean = symbol.upper().removesuffix(".NS")
        rows = [r for r in rows if str(r.get("symbol", "")).upper() == clean]
    if strategy:
        rows = [r for r in rows if r.get("strategy") == strategy]
    if action:
        rows = [r for r in rows if r.get("action") == action.upper()]
    return {"count": len(rows[:limit]), "decisions": rows[:limit]}


@router.get("/auto-trial/analytics/strategies")
async def get_strategy_analytics(auth: bool = Depends(verify_api_key)):
    """Compare performance metrics across all strategies in the auto paper trial."""
    from core.intraday.replay import trade_costs

    by_strategy: dict[str, list[dict]] = {}
    for pos in trial_desk.positions:
        if pos.get("status") != "CLOSED":
            continue
        strat = pos.get("strategy") or "unknown"
        by_strategy.setdefault(strat, []).append(pos)

    summary = []
    for strat, trades in sorted(by_strategy.items()):
        pnls = [float(t.get("realized_pnl") or 0.0) for t in trades]
        costs = [
            trade_costs(
                float(t.get("entry_price") or 0.0),
                float(t.get("exit_price") or t.get("entry_price") or 0.0),
                int(t.get("quantity") or 0),
                str(t.get("session_day") or str(t.get("closed_at") or "")[:10] or "2026-01-01"),
            )
            for t in trades
        ]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        pf = (gross_profit / gross_loss) if gross_loss > 0 else ("inf" if gross_profit > 0 else 0.0)
        win_rate = (len(wins) / len(trades) * 100.0) if trades else 0.0
        avg_win = (gross_profit / len(wins)) if wins else 0.0
        avg_loss = (gross_loss / len(losses)) if losses else 0.0
        expectancy = (win_rate / 100.0 * avg_win) - ((100.0 - win_rate) / 100.0 * avg_loss)
        by_regime: dict[str, dict] = {}
        for t, p in zip(trades, pnls):
            reg = t.get("market_regime") or "UNKNOWN"
            b = by_regime.setdefault(reg, {"trades": 0, "net_pnl": 0.0})
            b["trades"] += 1
            b["net_pnl"] = round(b["net_pnl"] + p, 2)
        summary.append({
            "strategy": strat,
            "total_trades": len(trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate": round(win_rate, 2),
            "gross_pnl": round(sum(pnls), 2),
            "estimated_costs": round(sum(costs), 2),
            "net_pnl": round(sum(pnls) - sum(costs), 2),
            "profit_factor": round(pf, 2) if isinstance(pf, float) else pf,
            "expectancy": round(expectancy, 2),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "by_regime": by_regime,
        })
    return {"strategies": summary}


@router.post("/auto-trial/backtest")
async def run_indicator_strategy_backtest(
    req: IndicatorBacktestRequest,
    auth: bool = Depends(verify_api_key),
):
    """Backtest an indicator strategy using the exact same shared rule engine."""
    clean_sym = req.symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    candles = []
    try:
        candles = await upstox_client.get_candles(clean_sym, interval=req.interval)
    except Exception:
        candles = []
    if not candles or len(candles) < 20:
        candles = upstox_engine.get_5m_candles(clean_sym)
    try:
        result = trial_desk.backtest_indicator_strategy(
            req.strategy_id, clean_sym, candles, initial_capital=req.initial_capital
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"status": "success", "data": result}


async def paper_discovery_loop():
    """Shadow daily discovery on its own task so it never delays intraday scans."""
    import asyncio
    import logging

    logger = logging.getLogger(__name__)
    while True:
        try:
            from core.db_usage import should_run_optional_background
            if should_run_optional_background():
                await asyncio.to_thread(trial_desk.run_discovery, datetime.now(IST))
        except Exception:
            logger.exception("Daily setup discovery failed")
        from core.db_usage import optional_background_interval
        await asyncio.sleep(optional_background_interval(60))


async def paper_trial_loop():
    import asyncio
    import logging

    logger = logging.getLogger(__name__)
    next_schedule_attempt = None
    schedule_day = None
    windows = []
    while True:
        now = datetime.now(IST)
        trial_desk.refresh_suspension()
        if not trial_desk.execution_suspended and (
            trial_desk.auto_trade_enabled or any(p["status"] == "OPEN" for p in trial_desk.positions)
        ):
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
                try:
                    trial_desk.scan(upstox_engine, now, windows if trial_desk.schedule_available else [])
                except PersistenceError:
                    logger.exception("Paper trial execution suspended")
                else:
                    if not trial_desk.schedule_available:
                        trial_desk.status = "schedule_unavailable"
            except PersistenceError:
                logger.exception("Paper trial execution suspended")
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
        if (not trial_desk.execution_suspended and trial_desk.auto_trade_enabled
                and trial_desk.status in {"scanning", "warming_up"}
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
