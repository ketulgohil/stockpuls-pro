from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
import json
import asyncio
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
load_dotenv()  # Load .env BEFORE other modules that read env vars (e.g. upstox_engine)

import logging
import os
import sys

class JSONFormatter(logging.Formatter):
    def format(self, record):
        log_record = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_record)

def setup_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers = [handler]

setup_logging()
logger = logging.getLogger("stockpulse")
from api import (
    stocks, screener, signals, portfolio, sector, tools,
    news, backtest, market, compare, patterns,
    correlation, breadth, fundamentals, analysis, alerts, export, ai, gemini, advanced, more, features,
    mutual_funds, block_deals, quarterly_results, screener_strategies, downstox, sentinel, upstox_trading,
    exit, budget, risk, scanner, entry, timemachine, analyst, alerts, broker, institutional, news, dashboard, auth,
    portfolio_recommendations, paper_trading, gold, experiment, strategy_lab, strategy_lab_analysis, creator_monitoring, strategy_lab_indicators, strategy_lab_strategies, strategy_lab_paper, strategy_lab_reports, chart_workspace, nse_mcp, users, resources
)
from core.auth import verify_api_key
import inngest.fast_api
from core.workflows.inngest_client import inngest_client
from core.workflows.functions import inngest_functions
from core.sentinel.dispatcher import dispatcher
from core.sentinel.engine import sentinel_engine
from core.upstox.stream import upstox_engine
from core import upstox_data
from core.data_fetcher import ALL_SYMBOLS, get_stock_data, get_live_price
from core.upstox_data import ensure_instruments
from core.trader_core import IST, get_session_phase
from core.portfolio_recommendations import daily_portfolio_recommendation_loop
from starlette.requests import Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import event, text
from core.cache import MemoryCache, metrics_snapshot, record_db_query, record_db_result_bytes
from core.db_usage import (
    conservation_policy, end_request, flush_usage, provider_snapshot,
    request_metrics_snapshot, start_request, usage_snapshot,
)
from core.resources.health import EventLoopLagMonitor, record_startup_duration_ms
from core.resources.redis_manager import close_shared_sync_redis_client
from db.database import async_engine, sync_engine
from db.models import AppStateRecord

app = FastAPI(
    title="Indian Stock Market Analysis Platform",
    description="Technical analysis, screening, and signals for NSE/BSE stocks",
    version="5.0.0",
    redirect_slashes=False
)


@event.listens_for(async_engine.sync_engine, "after_cursor_execute")
@event.listens_for(sync_engine, "after_cursor_execute")
def count_db_query(conn, cursor, statement, parameters, context, executemany):
    record_db_query("sqlalchemy")


@event.listens_for(AppStateRecord, "load")
def estimate_app_state_result_bytes(record, context):
    # Read only the loaded column; deferred columns must not issue a query for telemetry.
    if context is None:
        return
    payload = vars(record).get("payload_json")
    if payload is not None:
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        record_db_result_bytes(len(encoded.encode("utf-8", errors="backslashreplace")))


_metrics_data = {
    "http_requests_total": 0,
    "http_request_errors_total": 0,
    "request_duration_sum_seconds": 0.0,
    "websocket_connections_active": 0,
}

_TELEMETRY_BYPASS_PREFIXES = ("/health", "/ready", "/metrics", "/assets/", "/favicon.ico")


async def metrics_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith(_TELEMETRY_BYPASS_PREFIXES):
        return await call_next(request)
    start_time = time.time()
    usage_token = start_request()
    _metrics_data["http_requests_total"] += 1
    try:
        response = await call_next(request)
        if response.status_code >= 400:
            _metrics_data["http_request_errors_total"] += 1
        return response
    except Exception:
        _metrics_data["http_request_errors_total"] += 1
        raise
    finally:
        try:
            end_request(usage_token)
        except Exception:
            pass
        duration = time.time() - start_time
        _metrics_data["request_duration_sum_seconds"] += duration

# Add metrics middleware FIRST (innermost)
app.add_middleware(BaseHTTPMiddleware, dispatch=metrics_middleware)

# CORS middleware - MUST be LAST (outermost) to handle preflight requests
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
    allow_origin_regex=r"^https?://(192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}):(5173|3000)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from core.exceptions import (
    StockPulseError,
    ValidationError,
    NotFoundError,
    AuthenticationError,
    AuthorizationError,
    RateLimitError,
    ExternalServiceError,
    ConfigurationError,
    DatabaseError,
    MarketClosedError,
    InsufficientDataError,
    EXCEPTION_STATUS_MAP,
)
from fastapi.responses import JSONResponse
from fastapi import Request

@app.get("/metrics", dependencies=[Depends(verify_api_key)])
async def metrics():
    """Prometheus metrics endpoint."""
    cache_metrics, db_metrics = metrics_snapshot()
    hits = cache_metrics["hits"]
    misses = cache_metrics["misses"]
    lines = [
        "# HELP http_requests_total Total HTTP requests processed",
        "# TYPE http_requests_total counter",
        f"http_requests_total {_metrics_data['http_requests_total']}",
        "# HELP http_request_errors_total Total HTTP request errors (>= 400)",
        "# TYPE http_request_errors_total counter",
        f"http_request_errors_total {_metrics_data['http_request_errors_total']}",
        "# HELP request_duration_sum_seconds Sum of HTTP request durations in seconds",
        "# TYPE request_duration_sum_seconds counter",
        f"request_duration_sum_seconds {_metrics_data['request_duration_sum_seconds']:.4f}",
        "# HELP websocket_connections_active Active WebSocket connections",
        "# TYPE websocket_connections_active gauge",
        f"websocket_connections_active {_metrics_data['websocket_connections_active']}",
        "# TYPE cache_hits_total counter",
        f"cache_hits_total {hits}",
        "# TYPE cache_misses_total counter",
        f"cache_misses_total {misses}",
        "# TYPE cache_redis_hits_total counter",
        f"cache_redis_hits_total {cache_metrics['redis_hits']}",
        "# TYPE cache_fallbacks_total counter",
        f"cache_fallbacks_total {cache_metrics['fallbacks']}",
        "# TYPE cache_redis_errors_total counter",
        f"cache_redis_errors_total {cache_metrics['redis_errors']}",
        "# TYPE cache_hit_ratio gauge",
        f"cache_hit_ratio {hits / (hits + misses) if hits + misses else 0:.4f}",
        "# HELP db_queries_total Completed database cursor executions and explicitly recorded queries",
        "# TYPE db_queries_total counter",
        f"db_queries_total {db_metrics['queries']}",
        "# HELP db_result_bytes_total Estimated result bytes reported by instrumented callers",
        "# TYPE db_result_bytes_total counter",
        f"db_result_bytes_total {db_metrics['result_bytes']}",
    ]
    request_db = request_metrics_snapshot()
    usage = usage_snapshot()
    provider = provider_snapshot()
    policy = conservation_policy()
    lines.extend([
        "# TYPE http_request_db_queries_sum counter",
        f"http_request_db_queries_sum {request_db['queries_sum']}",
        "# TYPE http_request_db_queries_count counter",
        f"http_request_db_queries_count {request_db['queries_count']}",
        "# TYPE http_request_db_queries_max gauge",
        f"http_request_db_queries_max {request_db['queries_max']}",
        "# TYPE http_request_db_result_bytes_sum counter",
        f"http_request_db_result_bytes_sum {request_db['result_bytes_sum']}",
        "# TYPE http_request_db_result_bytes_count counter",
        f"http_request_db_result_bytes_count {request_db['result_bytes_count']}",
        "# TYPE http_request_db_result_bytes_max gauge",
        f"http_request_db_result_bytes_max {request_db['result_bytes_max']}",
        "# TYPE db_usage_day_queries gauge",
        f"db_usage_day_queries {usage['day'].get('queries', 0)}",
        "# TYPE db_usage_day_result_bytes gauge",
        f"db_usage_day_result_bytes {usage['day'].get('result_bytes', 0)}",
        "# TYPE db_usage_day_requests gauge",
        f"db_usage_day_requests {usage['day'].get('requests', 0)}",
        "# TYPE db_usage_month_queries gauge",
        f"db_usage_month_queries {usage['month'].get('queries', 0)}",
        "# TYPE db_usage_month_result_bytes gauge",
        f"db_usage_month_result_bytes {usage['month'].get('result_bytes', 0)}",
        "# TYPE db_usage_month_requests gauge",
        f"db_usage_month_requests {usage['month'].get('requests', 0)}",
        '# TYPE db_conservation_level gauge',
        *(f'db_conservation_level{{level="{name}"}} {1 if policy["level"] == name else 0}'
          for name in ("normal", "warning", "conservation", "aggressive", "suspend_optional")),
        "# TYPE db_usage_ratio gauge",
        f"db_usage_ratio {policy['ratio']:.6f}",
    ])
    if provider is not None:
        if provider.get("provider_bytes") is not None:
            lines.extend(["# TYPE db_usage_provider_bytes gauge",
                          f"db_usage_provider_bytes {provider['provider_bytes']}"])
        if provider.get("local_month_result_bytes") is not None:
            lines.extend([
                "# TYPE db_usage_local_month_result_bytes gauge",
                f"db_usage_local_month_result_bytes {provider['local_month_result_bytes']}",
                "# TYPE db_usage_quota_bytes gauge",
                f"db_usage_quota_bytes {provider['quota_bytes']}",
                "# TYPE db_usage_quota_ratio gauge",
                f"db_usage_quota_ratio {provider['local_month_result_bytes'] / provider['quota_bytes'] if provider['quota_bytes'] else 0:.6f}",
            ])
    return PlainTextResponse("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Global Exception Handlers
# ---------------------------------------------------------------------------
async def stockpulse_exception_handler(request: Request, exc: StockPulseError):
    """Handle all StockPulse custom exceptions."""
    logger.warning(f"{exc.error_code}: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict(),
    )


async def generic_exception_handler(request: Request, exc: Exception):
    """Catch-all for unhandled exceptions."""
    logger.exception("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": "INTERNAL_ERROR", "message": "An unexpected error occurred"},
    )


# Register handlers for all typed exceptions
for exc_class, status_code in EXCEPTION_STATUS_MAP.items():
    app.add_exception_handler(exc_class, stockpulse_exception_handler)

# Catch-all for any other exceptions
app.add_exception_handler(Exception, generic_exception_handler)

from core.worker_runtime import WorkerRuntimeManager, evaluate_readiness

worker_runtime = WorkerRuntimeManager()
app.state.worker_runtime = worker_runtime

_WORKER_TASK_NAMES = (
    "portfolio_recommendation_task",
    "manual_paper_risk_task",
    "paper_trial_task",
    "paper_discovery_task",
    "paper_trial_backfill_task",
    "paper_telegram_task",
    "strategy_lab_inbox_task",
    "telegram_bot_task",
    "telegram_digest_task",
    "alerts_monitor_task",
    "neon_quota_refresh_task",
)


async def _start_background_workers():
    sentinel_engine.start()
    from core.workflows.guards import is_legacy_owner
    from core.db_usage import neon_quota_refresh_loop
    from core.resources.providers import load_provider_config
    provider_cfg = load_provider_config()
    if provider_cfg.uses_neon and is_legacy_owner("resource_monitoring"):
        app.state.neon_quota_refresh_task = asyncio.create_task(neon_quota_refresh_loop())
    if is_legacy_owner("daily_scan"):
        app.state.paper_discovery_task = asyncio.create_task(paper_trading.paper_discovery_loop())
    # Real-time risk monitoring MUST NEVER be disabled by Inngest flags.
    app.state.paper_trial_task = asyncio.create_task(paper_trading.paper_trial_loop())
    app.state.manual_paper_risk_task = asyncio.create_task(upstox_trading.manual_paper_risk_loop())
    from core.intraday.paper_telegram import paper_telegram_loop
    from core.cache import RedisWakeup
    app.state.redis_wakeup = RedisWakeup()
    app.state.paper_telegram_task = asyncio.create_task(
        paper_telegram_loop(paper_trading.trial_desk.storage_file, wakeup=app.state.redis_wakeup)
    )
    app.state.paper_trial_backfill_task = asyncio.create_task(paper_trading.paper_trial_backfill_loop())
    # Always run daily_portfolio_recommendation_loop so pending outcome evaluations
    # continue even when scheduled scans are owned by Inngest (loop gates scans internally).
    app.state.portfolio_recommendation_task = asyncio.create_task(daily_portfolio_recommendation_loop())
    from core.strategy_lab.inbox_watcher import inbox_watcher_loop
    app.state.strategy_lab_inbox_task = asyncio.create_task(inbox_watcher_loop())
    from core.telegram_bot import telegram_bot_loop
    app.state.telegram_bot_task = asyncio.create_task(telegram_bot_loop())
    from core.telegram_digest import telegram_digest_loop
    if is_legacy_owner("market_report"):
        app.state.telegram_digest_task = asyncio.create_task(telegram_digest_loop())
    app.state.alerts_monitor_task = asyncio.create_task(alerts.alert_monitor_loop())
    if upstox_engine.client.is_authenticated:
        upstox_engine.start()
        print(f"📡 Upstox live engine started ({len(upstox_engine.symbols)} symbols)")
    else:
        print("⚠️  Upstox live engine not started: UPSTOX_ACCESS_TOKEN is not configured.")

    # Auto-migration on startup is opt-in (STOCKPULSE_AUTO_MIGRATE=1) and owner-only.
    if os.getenv("STOCKPULSE_AUTO_MIGRATE", "0").strip() == "1":
        try:
            from core.paper_trading_migration import migrate_json_to_postgres
            from api.upstox_trading import paper_desk
            await migrate_json_to_postgres(paper_desk)
        except Exception as e:
            print(f"⚠️  Paper trading migration skipped: {e}")


async def _stop_background_workers():
    sentinel_engine.stop()
    upstox_engine.stop()
    for name in _WORKER_TASK_NAMES:
        task = getattr(app.state, name, None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            setattr(app.state, name, None)
    wakeup = getattr(app.state, "redis_wakeup", None)
    if wakeup is not None:
        try:
            wakeup.close()
        except Exception:
            logger.warning("Redis wake-up cleanup failed during shutdown")
        app.state.redis_wakeup = None


@app.on_event("startup")
async def startup_event():
    startup_t0 = time.monotonic()
    # Validate provider configuration strictly BEFORE starting any background service.
    from core.resources.providers import load_provider_config
    from core.resources.local_monitor import local_resource_monitor_loop
    provider_cfg = load_provider_config()
    print("🚀 StockPulse Pro started successfully!")
    lag_monitor = EventLoopLagMonitor(interval_seconds=1.0)
    app.state.event_loop_lag_monitor = lag_monitor
    lag_monitor.start()
    # Local infrastructure monitoring runs independently of the trading worker lifecycle
    # so host/container pressure remains visible even when STOCKPULSE_DISABLE_WORKERS=1.
    app.state.local_resource_monitor_task = None
    if provider_cfg.is_self_hosted or provider_cfg.uses_local_db or provider_cfg.uses_local_redis:
        app.state.local_resource_monitor_task = asyncio.create_task(
            local_resource_monitor_loop(),
            name="local-resource-monitor",
        )
    disable_workers = os.getenv("STOCKPULSE_DISABLE_WORKERS", "0").strip() == "1"
    is_owner = await worker_runtime.start(
        _start_background_workers,
        _stop_background_workers,
        disabled=disable_workers,
    )
    record_startup_duration_ms((time.monotonic() - startup_t0) * 1000.0)
    if disable_workers:
        print("ℹ️  Background workers disabled (STOCKPULSE_DISABLE_WORKERS=1).")
    elif not is_owner:
        print(f"ℹ️  Background workers in standby; another instance holds lease ({worker_runtime.lease.db_path}).")


@app.on_event("shutdown")
async def shutdown_event():
    lag_monitor = getattr(app.state, "event_loop_lag_monitor", None)
    if lag_monitor is not None:
        await lag_monitor.stop()
    local_monitor_task = getattr(app.state, "local_resource_monitor_task", None)
    if local_monitor_task is not None:
        local_monitor_task.cancel()
        await asyncio.gather(local_monitor_task, return_exceptions=True)
        app.state.local_resource_monitor_task = None
    await worker_runtime.stop()
    flush_usage()
    close_shared_sync_redis_client()

app.include_router(stocks.router)
app.include_router(screener.router)
app.include_router(signals.router)
app.include_router(portfolio.router)
app.include_router(sector.router)
app.include_router(tools.router)
app.include_router(news.router)
app.include_router(backtest.router)
app.include_router(market.router)
app.include_router(compare.router)
app.include_router(patterns.router)
app.include_router(correlation.router)
app.include_router(breadth.router)
app.include_router(fundamentals.router)
app.include_router(analysis.router)
app.include_router(alerts.router)
app.include_router(export.router)
app.include_router(ai.router)
app.include_router(gemini.router)
app.include_router(advanced.router)
app.include_router(exit.router)
app.include_router(budget.router)
app.include_router(risk.router)
app.include_router(scanner.router)
app.include_router(entry.router)
app.include_router(timemachine.router)
app.include_router(analyst.router)
app.include_router(dashboard.router)
app.include_router(broker.router)
app.include_router(institutional.router)
app.include_router(more.router)
app.include_router(features.router)
app.include_router(mutual_funds.router)
app.include_router(gold.router)
app.include_router(strategy_lab.router)
app.include_router(strategy_lab_analysis.router)
app.include_router(creator_monitoring.router)
app.include_router(strategy_lab_indicators.router)
app.include_router(strategy_lab_strategies.router)
app.include_router(strategy_lab_paper.router)
app.include_router(strategy_lab_reports.router)
app.include_router(block_deals.router)
app.include_router(quarterly_results.router)
app.include_router(screener_strategies.router)
app.include_router(downstox.router)
app.include_router(sentinel.router)
app.include_router(upstox_trading.router)
app.include_router(upstox_trading.ws_router)
app.include_router(auth.router)
app.include_router(portfolio_recommendations.router)
app.include_router(paper_trading.router)
app.include_router(experiment.router)
app.include_router(chart_workspace.router)
app.include_router(nse_mcp.router)
app.include_router(users.router)
app.include_router(resources.router)

FRONTEND_DIST = Path(__file__).resolve().parent / "frontend" / "dist"
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

from core.workflows.config import load_inngest_config
from core.workflows.registry import build_registered_functions

if load_inngest_config().enabled:
    _active_inngest_fns = build_registered_functions()
    if _active_inngest_fns:
        inngest.fast_api.serve(app, inngest_client, _active_inngest_fns)


# ===== WebSocket Live Price Streaming =====

MAX_CONNECTIONS = 50
MAX_SYMBOLS_PER_CLIENT = 200

class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> bool:
        if len(self.active_connections) >= MAX_CONNECTIONS:
            await websocket.close(code=1008, reason="Server busy: connection limit reached")
            return False
        await websocket.accept()
        self.active_connections.append(websocket)
        _metrics_data["websocket_connections_active"] = len(self.active_connections)
        return True

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        _metrics_data["websocket_connections_active"] = len(self.active_connections)

    async def broadcast(self, message: str):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except Exception:
                disconnected.append(connection)
        for conn in disconnected:
            self.disconnect(conn)


ws_manager = ConnectionManager()


LIVE_PRICE_POLL_SECONDS = 3
DEFAULT_LIVE_SYMBOLS = ["^NSEI", "^NSEBANK", "^BSESN"]

# Bounded in-memory quote cache to avoid Upstox rate limits (UDAPI10005)
_live_price_cache_ttl = 5  # seconds
_live_price_cache = MemoryCache(ttl_seconds=_live_price_cache_ttl, max_size=500)


async def _fetch_live_prices(symbols):
    """Fetch legacy-shaped quotes off the event loop, with bounded caching."""
    symbols = list(symbols)

    # Check bounded L1 cache first
    to_fetch = []
    cached_results = {}
    for sym in symbols:
        entry = _live_price_cache.get(sym)
        if entry is not None:
            cached_results[sym] = entry
        else:
            to_fetch.append(sym)

    if to_fetch:
        prices_raw = await asyncio.to_thread(upstox_data.get_quotes, to_fetch)
        for sym, q in prices_raw.items():
            _live_price_cache.set(sym, q, ttl=_live_price_cache_ttl)
            cached_results[sym] = q
    
    return {
        sym: {
            "price": q["price"],
            "change": q["change"],
            "changePercent": q["changePercent"],
            "timestamp": q.get("timestamp"),
            "tradeTimestamp": q.get("tradeTimestamp"),
            "volume": q.get("volume"),
        }
        for sym, q in cached_results.items()
    }


@app.websocket("/ws/live-prices")
async def websocket_live_prices(websocket: WebSocket):
    if not await ws_manager.connect(websocket):
        return
    symbols = list(DEFAULT_LIVE_SYMBOLS)

    async def push_prices():
        try:
            prices = await _fetch_live_prices(symbols)
        except Exception:
            prices = {}
        await websocket.send_text(json.dumps({
            "prices": prices,
            "timestamp": str(datetime.now())
        }))

    try:
        # Wait briefly for the client's initial subscription, but don't block
        # the first update if it doesn't send one.
        try:
            data = await asyncio.wait_for(websocket.receive_text(), timeout=2.0)
            params = json.loads(data)
            incoming = params.get("symbols") or []
            if incoming and isinstance(incoming, list):
                symbols = [str(s).strip().upper() for s in incoming[:MAX_SYMBOLS_PER_CLIENT] if s]
        except asyncio.TimeoutError:
            pass

        await push_prices()

        while True:
            # Listen for subscription changes while waiting for the next tick.
            try:
                data = await asyncio.wait_for(
                    websocket.receive_text(), timeout=LIVE_PRICE_POLL_SECONDS
                )
            except asyncio.TimeoutError:
                await push_prices()
                continue

            try:
                params = json.loads(data)
            except (json.JSONDecodeError, TypeError):
                continue

            incoming = params.get("symbols") or []
            if incoming and isinstance(incoming, list):
                symbols = [str(s).strip().upper() for s in incoming[:MAX_SYMBOLS_PER_CLIENT] if s]
                await push_prices()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


# ===== WebSocket Sentinel Real-time Alerts & Digests =====

@app.websocket("/ws/sentinel")
async def websocket_sentinel(websocket: WebSocket):
    from core.auth import SESSION_COOKIE_NAME, _constant_time_match, get_api_key
    from api.users import resolve_user_from_token

    # Never accept operator credentials in URL query strings (access log exposure).
    api_key = websocket.headers.get("x-api-key")
    auth_header = websocket.headers.get("authorization") or ""
    bearer = (
        auth_header.split(None, 1)[1].strip()
        if auth_header.lower().startswith("bearer ") and len(auth_header.split(None, 1)) == 2
        else None
    )
    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)

    authorized = _constant_time_match(api_key or bearer, get_api_key())
    if not authorized and (bearer or cookie_token):
        user = await resolve_user_from_token(bearer or cookie_token)
        authorized = user is not None and str(user.role) in ("operator", "admin")

    if not authorized:
        await websocket.close(code=4401, reason="Authentication required")
        return

    await websocket.accept()
    dispatcher.register_ws(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        dispatcher.unregister_ws(websocket)
    except Exception:
        dispatcher.unregister_ws(websocket)


# ===== WebSocket Market Data (alias for live-prices) =====

@app.websocket("/ws/market")
async def websocket_market(websocket: WebSocket):
    """Market data WebSocket - alias for live-prices endpoint."""
    await websocket_live_prices(websocket)


# ===== WebSocket Chart Data (provides candlestick data) =====

async def _fetch_candles(
    symbol: str,
    resolution: str = "15m",
    from_ts: Optional[int] = None,
    to_ts: Optional[int] = None,
    limit: int = 500,
):
    """Fetch historical candles for a symbol."""
    try:
        from core.data_fetcher import get_stock_data
        import pandas as pd
        import datetime

        interval_map = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1h", "1D": "1d", "1W": "1wk"}
        interval = interval_map.get(resolution, "15m")

        # Fallback to default period if no from/to
        period = "6mo"
        if from_ts and to_ts:
            # Map from/to timestamps to a period if necessary or pass directly to get_stock_data
            # Assuming get_stock_data can handle date ranges
            from_dt = datetime.datetime.fromtimestamp(from_ts)
            to_dt = datetime.datetime.fromtimestamp(to_ts)
            # Placeholder: update get_stock_data call if it supports range
            period = "custom"

        df = await asyncio.to_thread(get_stock_data, symbol, period, interval)
        if df is None or df.empty:
            return []

        # Filter by range if provided
        if from_ts and to_ts:
            df = df[(df.index >= pd.to_datetime(from_ts, unit='s')) & (df.index <= pd.to_datetime(to_ts, unit='s'))]

        # Take the last `limit` candles
        df = df.tail(limit)

        candles = []
        for ts, row in df.iterrows():
            ts_dt = pd.to_datetime(ts)
            unix_time = int(ts_dt.timestamp())

            candles.append({
                "time": unix_time,
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": int(row["Volume"]),
            })

        return candles
    except Exception as e:
        print(f"Error fetching candles for {symbol}: {e}")
        return []


@app.websocket("/ws/chart")
async def websocket_chart(websocket: WebSocket):
    """Chart data WebSocket - provides candlestick data for charts."""
    if not await ws_manager.connect(websocket):
        return

    symbol = "^NSEI"  # default
    resolution = "15m"

    try:
        # Wait for client's subscription message
        try:
            data = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            params = json.loads(data)
            symbol = params.get("symbol", "^NSEI")
            resolution = params.get("resolution", params.get("timeframe", "15m"))
        except asyncio.TimeoutError:
            pass

        # Send initial snapshot of historical candles
        candles = await _fetch_candles(symbol, resolution=resolution)
        await websocket.send_text(json.dumps({
            "type": "snapshot",
            "symbol": symbol,
            "data": candles,
        }))

        # Periodically send updates; throttle heavily outside NSE market hours.
        while True:
            try:
                from core.trader_core import IST, get_session_phase
                phase = get_session_phase(datetime.now(IST))
                in_session = phase in {"orb", "active", "pre-close"}
                try:
                    base_refresh = max(15.0, float(os.getenv("WS_CHART_REFRESH_SECONDS", "60")))
                except (TypeError, ValueError):
                    base_refresh = 60.0
                ws_timeout = base_refresh if in_session else max(base_refresh, 300.0)
                data = await asyncio.wait_for(
                    websocket.receive_text(), timeout=ws_timeout
                )
                params = json.loads(data)
                # Handle subscription changes
                if params.get("symbol"):
                    symbol = params["symbol"]
                    resolution = params.get("resolution", params.get("timeframe", resolution))
                    candles = await _fetch_candles(symbol, resolution=resolution)
                    await websocket.send_text(json.dumps({
                        "type": "snapshot",
                        "symbol": symbol,
                        "data": candles,
                    }))
            except asyncio.TimeoutError:
                # Send updated snapshot
                candles = await _fetch_candles(symbol, resolution=resolution)
                if candles:
                    await websocket.send_text(json.dumps({
                        "type": "snapshot",
                        "symbol": symbol,
                        "data": candles,
                    }))
                continue
            except (json.JSONDecodeError, TypeError):
                continue

    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as e:
        print(f"Chart WebSocket error: {e}")
        ws_manager.disconnect(websocket)


@app.get("/api/options/chain")
async def get_option_chain(expiry: str = None):
    """Get option chain data for NIFTY/BANKNIFTY"""
    try:
        return await asyncio.to_thread(upstox_data.get_option_chain, "^NSEI", expiry=expiry)
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/market/depth/{symbol}")
async def get_market_depth(symbol: str):
    """Get real market depth from the Upstox order book"""
    from core.upstox_data import get_client, run_async
    try:
        client = get_client()
        depth = run_async(client.get_market_depth(symbol)) or {}
        if depth.get("error"):
            return {"symbol": symbol, "error": depth["error"]}

        bids = depth.get("bids") or depth.get("buy") or []
        asks = depth.get("asks") or depth.get("sell") or []
        current_price = float(depth.get("currentPrice") or 0.0)
        total_bid_qty = depth.get("totalBidQty")
        if total_bid_qty is None:
            total_bid_qty = sum(b.get("quantity", 0) for b in bids)
        total_ask_qty = depth.get("totalAskQty")
        if total_ask_qty is None:
            total_ask_qty = sum(a.get("quantity", 0) for a in asks)

        best_bid = bids[0].get("price", 0) if bids else 0
        best_ask = asks[0].get("price", 0) if asks else 0
        spread = depth.get("spread")
        if spread is None:
            spread = round(best_ask - best_bid, 2) if best_bid and best_ask else 0

        return {
            "symbol": symbol,
            "currentPrice": round(current_price, 2),
            "bids": bids,
            "asks": asks,
            "totalBidQty": total_bid_qty,
            "totalAskQty": total_ask_qty,
            "bidAskRatio": depth.get("bidAskRatio", round(total_bid_qty / total_ask_qty, 2) if total_ask_qty > 0 else 0),
            "spread": round(spread, 2),
            "spreadPercent": depth.get("spreadPercent", round((spread / current_price) * 100, 3) if current_price > 0 else 0),
            "timestamp": depth.get("timestamp") or datetime.now().isoformat()
        }
    except Exception as e:
        return {"symbol": symbol, "error": str(e)}


@app.get("/")
def root():
    # index.html is not content-hashed, so never let the browser reuse a stale copy.
    index_file = FRONTEND_DIST / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=503, detail="Frontend build missing. Run: cd frontend && npm run build")
    return FileResponse(
        str(index_file),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.get("/api/market/status")
async def get_market_status():
    """Get current market status for NSE/BSE"""
    now = datetime.now(IST)
    phase = get_session_phase(now)
    status, message = {
        "closed": ("CLOSED", "Market closed"),
        "pre-open": ("PRE_OPEN", "Pre-open session"),
        "orb": ("OPENING", "Market is opening"),
        "active": ("OPEN", "Market is open"),
        "pre-close": ("CLOSING", "Closing session"),
    }.get(phase, ("OPEN", "Special trading session"))

    return {
        "status": status,
        "message": message,
        "timestamp": now.isoformat(),
        "isMarketHours": status in ["OPEN", "OPENING", "CLOSING"]
    }


@app.get("/api/market/pulse")
async def get_market_pulse():
    """Calculate overall market pulse/sentiment"""
    pulse_data = {
        "score": 0,  # -100 to +100
        "label": "Neutral",
        "indicators": []
    }

    try:
        quotes = await asyncio.to_thread(upstox_data.get_quotes, ["^NSEI", "^NSEBANK", "^BSESN", "^INDIAVIX"])

        # Check NIFTY trend
        nifty = quotes.get("^NSEI")
        if nifty:
            nifty_change = nifty.get("changePercent", 0)
            pulse_data["indicators"].append({
                "name": "NIFTY 50",
                "value": round(nifty.get("price", 0), 2),
                "change": round(nifty_change, 2),
                "signal": "bullish" if nifty_change > 0.2 else ("bearish" if nifty_change < -0.2 else "neutral")
            })
            pulse_data["score"] += nifty_change * 10

        # Check BANKNIFTY trend
        banknifty = quotes.get("^NSEBANK")
        if banknifty:
            bank_change = banknifty.get("changePercent", 0)
            pulse_data["indicators"].append({
                "name": "BANK NIFTY",
                "value": round(banknifty.get("price", 0), 2),
                "change": round(bank_change, 2),
                "signal": "bullish" if bank_change > 0.3 else ("bearish" if bank_change < -0.3 else "neutral")
            })
            pulse_data["score"] += bank_change * 8

        # Check SENSEX trend
        sensex = quotes.get("^BSESN")
        if sensex:
            sensex_change = sensex.get("changePercent", 0)
            pulse_data["indicators"].append({
                "name": "SENSEX",
                "value": round(sensex.get("price", 0), 2),
                "change": round(sensex_change, 2),
                "signal": "bullish" if sensex_change > 0.2 else ("bearish" if sensex_change < -0.2 else "neutral")
            })
            pulse_data["score"] += sensex_change * 7

        # Check VIX (fear index)
        vix = quotes.get("^INDIAVIX")
        if vix and vix.get("price"):
            vix_value = vix.get("price", 0)
            pulse_data["indicators"].append({
                "name": "INDIA VIX",
                "value": round(vix_value, 2),
                "change": round(vix.get("changePercent", 0), 2),
                "signal": "bearish" if vix_value > 20 else ("bullish" if vix_value < 12 else "neutral")
            })
            # High VIX = fear = bearish
            if vix_value > 20:
                pulse_data["score"] -= 20
            elif vix_value < 12:
                pulse_data["score"] += 10

        # Cap score between -100 and 100
        pulse_data["score"] = max(-100, min(100, pulse_data["score"]))

        # Determine label
        if pulse_data["score"] > 30:
            pulse_data["label"] = "Strong Bullish"
            pulse_data["color"] = "#00ff88"
        elif pulse_data["score"] > 10:
            pulse_data["label"] = "Bullish"
            pulse_data["color"] = "#00cc6a"
        elif pulse_data["score"] > -10:
            pulse_data["label"] = "Neutral"
            pulse_data["color"] = "#ffaa00"
        elif pulse_data["score"] > -30:
            pulse_data["label"] = "Bearish"
            pulse_data["color"] = "#ff6b35"
        else:
            pulse_data["label"] = "Strong Bearish"
            pulse_data["color"] = "#ff3838"

    except Exception as e:
        pulse_data["error"] = str(e)

    return pulse_data


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "version": "5.0.0",
        "timestamp": datetime.now(IST).isoformat(),
        "upstox_engine_running": bool(getattr(upstox_engine, "is_running", False)),
        "paper_trial_status": getattr(paper_trading.trial_desk, "status", "unknown"),
        "paper_trial_kill_switch": bool(getattr(paper_trading.trial_desk, "kill_switch", {}).get("active")),
        "worker_runtime_status": worker_runtime.status,
        "worker_is_owner": worker_runtime.is_owner,
    }


@app.get("/ready")
def ready():
    status_code, payload = evaluate_readiness(
        worker_runtime=worker_runtime,
        upstox_engine=upstox_engine,
        paper_trial_desk=paper_trading.trial_desk,
        db_probe=getattr(app.state, "readiness_db_probe", None),
    )
    return JSONResponse(status_code=status_code, content=payload)


@app.get("/api/market/volume-alerts")
async def get_volume_alerts():
    """Get stocks with unusual volume activity"""
    try:
        # Use ALL available NSE instruments from the Upstox instrument database
        instruments = ensure_instruments()
        if not instruments:
            return {"alerts": [], "timestamp": datetime.now().isoformat()}

        # Filter to NSE equity symbols (those ending with .NS or without exchange suffix)
        symbols = []
        for k, v in instruments.items():
            # Include symbols that look like NSE equities
            clean = k.upper().replace(".NS", "").replace(".BO", "").strip()
            if clean and clean not in symbols:
                symbols.append(clean)

        # Cap symbols scanned per request to protect CPU, memory, and Upstox/Neon quotas.
        try:
            max_symbols = max(10, min(200, int(os.getenv("VOLUME_ALERTS_MAX_SYMBOLS", "50"))))
        except (TypeError, ValueError):
            max_symbols = 50
        symbols = symbols[:max_symbols]

        # Process in batches of 500 (Upstox API limit)
        all_alerts = []
        batch_size = 500
        for i in range(0, len(symbols), batch_size):
            batch = symbols[i:i+batch_size]
            quotes = await asyncio.to_thread(upstox_data.get_quotes, batch)

            for symbol in batch:
                try:
                    quote = quotes.get(symbol) or quotes.get(symbol.upper())
                    if not quote:
                        continue

                    hist = await asyncio.to_thread(get_stock_data, [symbol], period="1mo", interval="1d")
                    if hist is None or hist.empty or len(hist) < 2:
                        continue

                    # Average volume of the previous 20 daily candles (exclude today)
                    col_name = symbol if symbol.endswith(".NS") else symbol
                    avg_vol = hist[col_name]["Volume"].iloc[:-1].tail(20).mean()
                    if not avg_vol or avg_vol <= 0:
                        continue

                    live = get_live_price(symbol) or {}
                    today_vol = live.get("volume") or int(hist[col_name]["Volume"].iloc[-1])
                    vol_ratio = today_vol / avg_vol
                    if vol_ratio > 1.5:  # 1.5x average volume
                        price = live.get("price") or float(hist[col_name]["Close"].iloc[-1])
                        change = live.get("changePercent")
                        if change is None:
                            change = ((hist[col_name]["Close"].iloc[-1] - hist[col_name]["Close"].iloc[-2]) / hist[col_name]["Close"].iloc[-2]) * 100
                        all_alerts.append({
                            "symbol": symbol,
                            "price": round(price, 2),
                            "change": round(change, 2),
                            "volume": int(today_vol),
                            "avgVolume": int(avg_vol),
                            "volumeRatio": round(vol_ratio, 2),
                            "signal": "BUY" if change > 0 and vol_ratio > 2 else ("SELL" if change < 0 and vol_ratio > 2 else "WATCH")
                        })
                except Exception:
                    continue

        all_alerts.sort(key=lambda x: x["volumeRatio"], reverse=True)
        return {"alerts": all_alerts[:10], "timestamp": datetime.now().isoformat()}

    except Exception as e:
        return {"alerts": [], "error": str(e)}


@app.get("/api/portfolio/live-pnl")
async def get_portfolio_live_pnl(auth: bool = Depends(verify_api_key)):
    """Get live P&L for portfolio holdings"""
    try:
        from core.portfolio import get_portfolio
        holdings = get_portfolio()

        total_invested = 0
        total_current = 0
        holdings_with_pnl = []

        for holding in holdings:
            symbol = holding.get("symbol", "")
            buy_price = holding.get("buyPrice", 0)
            quantity = holding.get("quantity", 0)

            try:
                quote_symbol = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
                quote = get_live_price(quote_symbol) or {}
                current_price = quote.get("price") or buy_price
                invested = buy_price * quantity
                current_value = current_price * quantity
                pnl = current_value - invested
                pnl_percent = ((current_value - invested) / invested * 100) if invested > 0 else 0

                total_invested += invested
                total_current += current_value

                holdings_with_pnl.append({
                    "symbol": symbol,
                    "buyPrice": buy_price,
                    "currentPrice": round(current_price, 2),
                    "quantity": quantity,
                    "invested": round(invested, 2),
                    "currentValue": round(current_value, 2),
                    "pnl": round(pnl, 2),
                    "pnlPercent": round(pnl_percent, 2)
                })
            except Exception:
                holdings_with_pnl.append({
                    "symbol": symbol,
                    "buyPrice": buy_price,
                    "currentPrice": buy_price,
                    "quantity": quantity,
                    "invested": round(buy_price * quantity, 2),
                    "currentValue": round(buy_price * quantity, 2),
                    "pnl": 0,
                    "pnlPercent": 0
                })

        total_pnl = total_current - total_invested
        total_pnl_percent = ((total_current - total_invested) / total_invested * 100) if total_invested > 0 else 0

        return {
            "holdings": holdings_with_pnl,
            "summary": {
                "totalInvested": round(total_invested, 2),
                "totalCurrent": round(total_current, 2),
                "totalPnL": round(total_pnl, 2),
                "totalPnLPercent": round(total_pnl_percent, 2)
            },
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        return {"holdings": [], "summary": {}, "error": str(e)}


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if full_path.startswith(("api/", "ws/", "docs", "redoc", "openapi.json", "inngest")):
        raise HTTPException(status_code=404, detail="Not found")
    dist_root = FRONTEND_DIST.resolve()
    candidate = (dist_root / full_path).resolve()
    if full_path and candidate.is_file() and candidate.is_relative_to(dist_root):
        if full_path == "sw.js":
            return FileResponse(
                str(candidate),
                media_type="application/javascript",
                headers={
                    "Cache-Control": "no-cache, no-store, must-revalidate",
                    "Service-Worker-Allowed": "/",
                },
            )
        if full_path == "manifest.json":
            return FileResponse(
                str(candidate),
                media_type="application/manifest+json",
                headers={"Cache-Control": "public, max-age=3600"},
            )
        return FileResponse(str(candidate))
    index_file = dist_root / "index.html"
    if index_file.is_file():
        return FileResponse(
            str(index_file),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
    raise HTTPException(status_code=404, detail="Frontend build not found")


if __name__ == "__main__":
    import uvicorn
    import os
    port = int(os.environ.get("PORT", 8000))
    print(f"Starting StockPulse Pro on port {port}...")
    uvicorn.run(app, host="0.0.0.0", port=port)
