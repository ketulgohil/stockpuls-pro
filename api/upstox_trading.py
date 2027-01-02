import logging
from fastapi import APIRouter, HTTPException, Query, Path, WebSocket, WebSocketDisconnect, Depends
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime, time, timedelta, timezone

from core.execution_policy import calculate_fill_price
from core.upstox.client import UpstoxClient
from core.upstox.stream import upstox_engine, quote_trade_time
from core.intraday.orb import ORBScanner
from core.intraday.signals import ConfluenceSignalEngine
from core.intraday.paper_trading import PaperTradingDesk
from core.paper_trading_repo import (
    MANUAL_STARTING_CAPITAL, IdempotencyConflictError, PaperTradingRepo,
    trade_fingerprint, trade_order_id,
)
from core.state_store import PersistenceError
from core.intraday.paper_trial import _fresh_quotes
from core.intraday.backtest import IntradayBacktester
from core.auth import require_operator, verify_api_key
from core.trader_core import IST, get_default_calendar

class PaperPersistenceRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except PersistenceError as exc:
                raise HTTPException(503, str(exc)) from exc

        return handle


router = APIRouter(prefix="/api/upstox", tags=["upstox"], route_class=PaperPersistenceRoute)

upstox_client = UpstoxClient()
paper_desk = PaperTradingDesk(authoritative=True)
paper_repo = PaperTradingRepo()
orb_scanner = ORBScanner()
signal_engine = ConfluenceSignalEngine()
backtester = IntradayBacktester()


class IntradayScanView:
    """Limit the terminal to fresh quotes and completed bars from this session."""

    def __init__(self, engine, now):
        self.engine = engine
        self.now = now
        self.start = datetime.combine(now.date(), time(9, 15), IST)
        self.started_at = max(self.start, engine.started_at or self.start)
        phase = get_default_calendar().get_session_phase(now)
        self.session_open = phase in {"orb", "active", "pre-close"}
        self.quotes = _fresh_quotes(engine.get_latest_quotes(), now, self.start) if self.session_open else {}
        self.symbols = list(self.quotes)
        self.candles = {symbol: self._completed_candles(symbol) for symbol in self.symbols}

    def get_latest_quotes(self):
        return self.quotes

    def get_5m_candles(self, symbol):
        return self.candles.get(symbol, [])

    def _completed_candles(self, symbol):
        completed_through = self.now - timedelta(minutes=5)
        rows = {}
        for bar in self.engine.get_5m_candles(symbol):
            stamp = quote_trade_time(bar.get("timestamp"))
            if stamp and self.started_at <= stamp <= completed_through:
                rows[stamp] = dict(bar)
        for bar in self.engine.get_recovered_bars(symbol):
            stamp = quote_trade_time(bar.get("timestamp"))
            if stamp and self.start <= stamp <= completed_through:
                rows[stamp] = bar
        if not rows or self.now - max(rows) >= timedelta(minutes=10):
            return []
        return [rows[stamp] for stamp in sorted(rows)]

    def get_opening_range(self, symbol):
        bars = self.get_5m_candles(symbol)[:3]
        times = [quote_trade_time(bar["timestamp"]) for bar in bars]
        if times != [self.start + timedelta(minutes=offset) for offset in (0, 5, 10)]:
            return {}
        return {"locked": True, "high": max(bar["high"] for bar in bars),
                "low": min(bar["low"] for bar in bars)}

    def metadata(self):
        return {"session_date": self.now.date().isoformat(), "session_open": self.session_open,
                "quotes_available": len(self.quotes)}

class PaperOrderRequest(BaseModel):
    symbol: str = Field(..., example="RELIANCE")
    quantity: int = Field(..., gt=0, example=10)
    stop_loss: float = Field(..., example=2500.0)
    target: float = Field(..., example=2600.0)
    notes: Optional[str] = Field("", example="Intraday ORB breakout")
    entry_price: Optional[float] = Field(None, example=2550.0)
    idempotency_key: str = Field(..., min_length=1, max_length=128)

class PaperCloseRequest(BaseModel):
    exit_price: Optional[float] = Field(None, example=2580.0)
    reason: Optional[str] = Field("MANUAL", example="TARGET_HIT")
    idempotency_key: str = Field(..., min_length=1, max_length=128)

class BacktestApiRequest(BaseModel):
    symbol: str = Field("RELIANCE", example="SBIN")
    period: str = Field("1d", example="1mo")
    interval: str = Field("5minute", example="15minute")

@router.get(
    "/status",
    summary="Get Upstox engine status",
    description="Check connectivity, subscription counts, and engine heartbeat."
)
def get_upstox_status():
    return {
        "status": "active" if upstox_engine.is_running else "stopped",
        "engine_running": upstox_engine.is_running,
        "token_configured": upstox_client.is_authenticated,
        "tracked_symbols_count": len(upstox_engine.symbols),
        "latest_quotes_count": len(upstox_engine.get_latest_quotes()),
        "timestamp": datetime.now().isoformat()
    }

@router.get(
    "/quotes",
    summary="Get all latest quotes",
    description="Returns the current cached quotes for all tracked symbols."
)
async def get_upstox_quotes():
    quotes = upstox_engine.get_latest_quotes()
    if not quotes and upstox_client.is_authenticated:
        quotes = await upstox_client.get_quotes(upstox_engine.symbols)
    return {"quotes": quotes, "count": len(quotes)}

@router.get(
    "/quote/{symbol}",
    summary="Get detailed quote & depth",
    description="Fetches full market depth and latest OHLC for a single symbol."
)
async def get_upstox_quote_detail(symbol: str = Path(..., example="INFY")):
    clean_sym = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    depth = await upstox_client.get_market_depth(clean_sym)
    quotes = upstox_engine.get_latest_quotes()
    q = quotes.get(clean_sym) or quotes.get(symbol)
    if q:
        depth.update({
            "last_price": q.get("last_price") or q.get("currentPrice", 0.0),
            "vwap": q.get("vwap", 0.0),
            "volume": q.get("volume", 0),
            "net_change": q.get("net_change", 0.0),
            "change_percent": q.get("change_percent", 0.0)
        })
    return depth

@router.get(
    "/scanner/orb",
    summary="Get ORB scanner results",
    description="Scans all tracked symbols for Opening Range Breakouts."
)
def get_orb_scanner_results():
    view = IntradayScanView(upstox_engine, datetime.now(IST))
    breakouts = orb_scanner.scan_all(engine=view)
    return {"breakouts": breakouts, "count": len(breakouts), **view.metadata(),
            "ranges_available": sum(bool(view.get_opening_range(symbol)) for symbol in view.symbols)}

@router.get(
    "/scanner/signals",
    summary="Get confluence signals",
    description="Aggregates technical signals across multiple timeframes."
)
def get_signals_scanner_results():
    view = IntradayScanView(upstox_engine, datetime.now(IST))
    signals = signal_engine.scan_all(engine=view)
    for signal in signals:
        signal["signal_bar"] = view.get_5m_candles(signal["symbol"])[-1]["timestamp"]
    return {"signals": signals, "count": len(signals), **view.metadata(),
            "symbols_ready": sum(len(view.get_5m_candles(symbol)) >= 20 for symbol in view.symbols)}

@router.get(
    "/paper/portfolio",
    summary="Get paper trading portfolio",
    description="Calculates live MTM for all open paper positions."
)
async def get_paper_portfolio(auth: bool = Depends(verify_api_key)):
    try:
        summary = await marked_manual_portfolio()
    except PersistenceError:
        from core.paper_read_snapshot import read_verified_snapshot

        snapshot = read_verified_snapshot("manual_desk", paper_desk.storage_file)
        if snapshot is None:
            raise HTTPException(503, {
                "data_status": "unavailable", "data_source": "none",
                "execution_suspended": True, "requires_reconciliation": True,
                "message": "Portfolio data unavailable",
            }) from None
        summary = paper_desk.draft(snapshot["payload"]).get_summary()
        summary.update({
            "data_status": "stale", "data_source": "local_snapshot",
            "snapshot_at": snapshot["snapshot_at"],
            "last_successful_sync_at": snapshot["snapshot_at"],
            "execution_suspended": True,
            "suspension_reason": "database_unavailable",
            "requires_reconciliation": True,
        })
    else:
        suspended = paper_repo._execution_control("manual_desk").locally_blocked
        summary.update({
            "data_status": "fresh", "data_source": "postgres",
            "snapshot_at": None, "last_successful_sync_at": datetime.now(timezone.utc).isoformat(),
            "execution_suspended": suspended,
            "suspension_reason": "persistence_failure" if suspended else None,
            "requires_reconciliation": suspended,
        })
    summary["virtual_cash"] = summary.get("cash", 0.0)
    return summary


def _initial_cash():
    if paper_desk.authoritative:
        return MANUAL_STARTING_CAPITAL, MANUAL_STARTING_CAPITAL
    return paper_desk.cash, paper_desk.initial_capital


def _project_manual_account(account: Dict[str, Any]) -> None:
    """Post-commit callback: project desk state, risk projection, and invalidate reporting cache."""
    paper_desk.project_account(account)
    update_manual_risk_projection(account)
    try:
        from api import paper_trading
        paper_trading.invalidate_reporting_cache()
    except Exception:
        pass


async def _commit_manual_trade(order_id, fingerprint, symbol, side, quantity, price, change):
    available_cash, initial_capital = _initial_cash()
    fee = price * quantity * paper_desk._execution_config()["fee_bps"] / 10_000
    position = None

    def position_change(account, charged_fee):
        nonlocal position
        draft = paper_desk.draft(account)
        position = change(draft, charged_fee)
        return position, draft.positions

    _, created, cash = await paper_repo.apply_trade_cash_movement(
        order_id=order_id, symbol=symbol, side=side, quantity=quantity, price=price,
        available_cash=available_cash, initial_capital=initial_capital, fees=fee,
        fingerprint=fingerprint, position_change=position_change,
        project_account=_project_manual_account, require_positions=paper_desk.authoritative,
    )
    if not created:
        return await paper_repo.lookup_trade(order_id, fingerprint), True
    if position is None:
        if paper_desk.authoritative:
            raise PersistenceError("The committed paper position could not be projected")
        # An offline desk can be paired with a cash-only repository adapter.
        draft = paper_desk.draft({})
        position = change(draft, fee)
        _project_manual_account({**draft._account_payload(), "cash": cash})
    return position, False


def _trade_response(position, replay=False):
    return {"status": "success", "position": position, "duplicate": replay}


@router.post(
    "/paper/order",
    summary="Place paper order",
    description="Executes a virtual buy order and starts tracking P&L."
)
async def execute_paper_order(req: PaperOrderRequest, auth: bool = Depends(verify_api_key)):
    try:
        symbol = req.symbol.strip().upper().removesuffix(".NS").removesuffix(".BO")
        if not symbol or len(symbol) > 32:
            raise ValueError("Valid symbol is required")
        fingerprint = trade_fingerprint({
            "side": "BUY", **req.model_dump(exclude={"idempotency_key", "symbol"}), "symbol": symbol,
        })
        order_id = trade_order_id(f"key:{req.idempotency_key}")
        replay = await paper_repo.lookup_trade(order_id, fingerprint)
        if replay is not None:
            return _trade_response(replay, True)
        quote = paper_desk._validated_engine_quote(symbol, upstox_engine)
        if req.entry_price is not None and float(req.entry_price) != quote["last_price"]:
            raise ValueError("client price disagrees with validated engine quote")
        price = calculate_fill_price(
            quote["last_price"], "BUY", paper_desk._execution_config()["slippage_bps"]
        )
        def buy(draft, fee):
            return draft.execute_buy(
                symbol, req.quantity, req.stop_loss, req.target, notes=req.notes or "",
                entry_price=price, price_source="market_quote", fee=fee,
            )

        position, replay = await _commit_manual_trade(order_id, fingerprint, symbol, "BUY", req.quantity, price, buy)
        return _trade_response(position, replay)
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except PersistenceError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@router.post(
    "/paper/close/{position_id}",
    summary="Close paper position",
    description="Exits a virtual trade at current price or specified exit price."
)
async def close_paper_position(
    position_id: str = Path(..., example="pos_123"),
    req: PaperCloseRequest = None,
    auth: bool = Depends(verify_api_key)
):
    try:
        if req is None:
            raise HTTPException(422, "idempotency_key is required")
        fingerprint = trade_fingerprint({
            "side": "SELL", "position_id": position_id, **req.model_dump(exclude={"idempotency_key"}),
        })
        order_id = trade_order_id(f"key:{req.idempotency_key}")
        replay = await paper_repo.lookup_trade(order_id, fingerprint)
        if replay is not None:
            return _trade_response(replay, True)
        if paper_desk.authoritative:
            account = await paper_repo.load_manual_account(for_execution=True)
            positions = account.get("positions", [])
        else:
            positions = paper_desk.positions
        target = next(
            (p for p in positions
             if p["id"] == position_id and p["status"] == "OPEN"),
            None,
        )
        if target is None:
            replay = await paper_repo.lookup_trade(order_id, fingerprint)
            if replay is not None:
                return _trade_response(replay, True)
            raise ValueError(f"Open position with ID {position_id} not found")
        quote = paper_desk._validated_engine_quote(target["symbol"], upstox_engine)
        if req and req.exit_price is not None and float(req.exit_price) != quote["last_price"]:
            raise ValueError("client price disagrees with validated engine quote")
        price = calculate_fill_price(
            quote["last_price"], "SELL", paper_desk._execution_config()["slippage_bps"]
        )
        def close(draft, fee):
            return draft.close_position(position_id, exit_price=price, reason=req.reason, fee=fee)

        closed, replay = await _commit_manual_trade(
            order_id, fingerprint, target["symbol"], "SELL", target["quantity"], price, close,
        )
        return _trade_response(closed, replay)
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except PersistenceError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


async def marked_manual_portfolio():
    """Strictly read-only mark-to-market projection on a detached draft.

    Never executes stop-loss or target fills on GET requests and never requires
    execution authorization to inspect committed portfolio state.
    """
    quotes = upstox_engine.get_latest_quotes()
    account = await paper_repo.load_manual_account(for_execution=False)
    draft = paper_desk.draft(account)
    for pos in draft.positions:
        if pos["status"] != "OPEN":
            continue
        quote = quotes.get(pos["symbol"]) or quotes.get(f"{pos['symbol']}.NS")
        if not quote:
            continue
        price = quote.get("last_price") or quote.get("ltp")
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        pos["current_price"] = price
        pos["unrealized_pnl"] = (price - pos["entry_price"]) * pos["quantity"]

    # Bootstrap verified snapshot from committed read without requiring a trade.
    if isinstance(account, dict) and "positions" in account:
        from core.paper_read_snapshot import write_verified_snapshot
        try:
            write_verified_snapshot(
                "manual_desk",
                paper_desk.storage_file,
                account,
                int(account.get("version", 0)),
                int(account.get("reset_generation", 0)),
            )
        except Exception:
            pass
    return draft.get_summary()


_MANUAL_RISK_LAST_DB_SYNC = 0.0
_MANUAL_RISK_RECONCILE_SECONDS = 60.0
_MANUAL_RISK_PROJECTION: Optional[Dict[str, Any]] = None
_MANUAL_RISK_PROJECTION_KEY: tuple[int, int] = (-1, -1)


def update_manual_risk_projection(account: Dict[str, Any]) -> bool:
    """Update the dedicated in-memory risk projection from authoritative PG state.

    Rejects outdated `(reset_generation, version)` revisions. Never accepts
    unverified local display snapshots.
    """
    global _MANUAL_RISK_PROJECTION, _MANUAL_RISK_PROJECTION_KEY, _MANUAL_RISK_LAST_DB_SYNC
    if not isinstance(account, dict) or "positions" not in account:
        return False
    import time as _time
    incoming_key = (int(account.get("reset_generation", 0)), int(account.get("version", 0)))
    if incoming_key < _MANUAL_RISK_PROJECTION_KEY:
        return False
    _MANUAL_RISK_PROJECTION = account
    _MANUAL_RISK_PROJECTION_KEY = incoming_key
    _MANUAL_RISK_LAST_DB_SYNC = _time.monotonic()
    return True


def invalidate_manual_risk_projection() -> None:
    """Force the next risk check to re-sync from authoritative PostgreSQL."""
    global _MANUAL_RISK_LAST_DB_SYNC
    _MANUAL_RISK_LAST_DB_SYNC = 0.0


async def monitor_manual_paper_risk():
    """Background risk monitor for manual paper stop-loss / target execution.

    Runs only from the background worker loop, never from GET endpoints.
    Uses a dedicated projection populated strictly from authoritative
    PostgreSQL reads (never from local display snapshots), and revalidates
    committed PostgreSQL position state + fresh quote before any close fill.
    """
    global _MANUAL_RISK_LAST_DB_SYNC
    if paper_repo._execution_control("manual_desk").locally_blocked:
        return 0
    quotes = upstox_engine.get_latest_quotes()
    if not quotes:
        return 0

    import time as _time
    now_mono = _time.monotonic()
    if (
        _MANUAL_RISK_PROJECTION is not None
        and (now_mono - _MANUAL_RISK_LAST_DB_SYNC) < _MANUAL_RISK_RECONCILE_SECONDS
    ):
        account = _MANUAL_RISK_PROJECTION
    else:
        account = await paper_repo.load_manual_account(for_execution=True)
        update_manual_risk_projection(account)

    draft = paper_desk.draft(account)
    closed = 0
    for pos in draft.positions:
        if pos["status"] != "OPEN":
            continue
        try:
            quote = quotes.get(pos["symbol"]) or quotes.get(f"{pos['symbol']}.NS")
            validated = draft._validated_quote(pos["symbol"], quote) if quote else None
            if not quote or not validated:
                continue
            price = quote.get("last_price") or quote.get("ltp")
            if not isinstance(price, (int, float)) or price <= 0:
                continue
            if price <= pos["stop_loss"] or price >= pos["target"]:
                # Revalidate against authoritative committed PostgreSQL state before closing.
                fresh_account = await paper_repo.load_manual_account(for_execution=True)
                update_manual_risk_projection(fresh_account)
                fresh_pos = next(
                    (p for p in fresh_account.get("positions", []) if p.get("id") == pos["id"]),
                    None,
                )
                if not fresh_pos or fresh_pos.get("status") != "OPEN":
                    continue
                if not (price <= fresh_pos["stop_loss"] or price >= fresh_pos["target"]):
                    continue
                reason = "STOP_LOSS_HIT" if price <= fresh_pos["stop_loss"] else "TARGET_HIT"
                await close_paper_position(pos["id"], PaperCloseRequest(
                    reason=reason, exit_price=price,
                    idempotency_key=f"auto-close:{pos['id']}:{reason}",
                ))
                invalidate_manual_risk_projection()
                closed += 1
        except PersistenceError:
            raise
        except Exception:
            logging.getLogger(__name__).exception(
                "Manual paper risk check failed for position %s", pos.get("id")
            )
    return closed


async def manual_paper_risk_loop(interval_seconds: float = 15.0):
    """Market-aware background worker for manual paper SL/target monitoring."""
    import asyncio
    from core.trader_core import IST, get_session_phase

    logger = logging.getLogger(__name__)
    while True:
        try:
            phase = get_session_phase(datetime.now(IST))
            if phase in {"orb", "active", "pre-close"}:
                await monitor_manual_paper_risk()
        except asyncio.CancelledError:
            raise
        except PersistenceError:
            logger.exception("Manual paper risk monitoring suspended due to persistence failure")
        except Exception:
            logger.exception("Manual paper risk loop iteration failed")
        await asyncio.sleep(max(5.0, float(interval_seconds)))

@router.post(
    "/paper/reset",
    summary="Reset paper portfolio",
    description="Archives current virtual trades and resets cash to initial capital."
)
async def reset_paper_portfolio(
    initial_capital: float = 10000000.0,
    idempotency_key: Optional[str] = None,
    auth: bool = Depends(verify_api_key),
):
    archive_file = None

    def archive_previous(account):
        nonlocal archive_file
        archive_file = paper_desk.archive_snapshot(account)

    try:
        account = await paper_repo.reset_account(
            initial_capital=initial_capital,
            idempotency_key=idempotency_key,
            archive_previous=archive_previous,
        )
        duplicate = bool(account.pop("_reset_replayed", False))
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    _project_manual_account(account)
    summary = paper_desk.get_summary()
    summary["virtual_cash"] = summary.get("cash", 0.0)
    summary["archive_file"] = archive_file
    summary["reset_generation"] = account["reset_generation"]
    summary["duplicate"] = duplicate
    return {"status": "success", "summary": summary}


@router.post("/paper/reconcile-resume")
async def reconcile_paper_portfolio(_operator=Depends(require_operator)):
    account = await paper_repo.reconcile_manual_account()
    if account:
        _project_manual_account(account)
    return {"status": "success", "account": "manual_desk"}

@router.post(
    "/backtest",
    summary="Run intraday backtest",
    description="Runs an ORB strategy backtest on historical candles."
)
async def run_intraday_backtest(req: BacktestApiRequest):
    clean_sym = req.symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    candles = await upstox_client.get_candles(clean_sym, interval=req.interval)
    if not candles or len(candles) < 5:
        candles = upstox_engine.get_5m_candles(clean_sym)

    result = backtester.run_orb_backtest(clean_sym, candles)
    return result

# WebSocket Route for real-time Upstox feed.
ws_router = APIRouter()

@ws_router.websocket("/ws/upstox/live")
async def websocket_upstox_live(websocket: WebSocket):
    await websocket.accept()

    try:
        await websocket.send_json(upstox_engine.hello_payload())
    except Exception:
        pass

    async def on_market_update(data):
        try:
            await websocket.send_json(data)
        except Exception:
            pass

    upstox_engine.subscribe(on_market_update)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        upstox_engine.unsubscribe(on_market_update)
