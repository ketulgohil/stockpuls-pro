"""Read-only API and protected operator controls for the paper experiment.

GET endpoints in this router are strictly read-only: they open the ledger in
SQLite ``mode=ro`` URI mode (or return empty defaults when the database does
not exist yet) and never initialize tables, update marks or start sessions.
State-changing operator controls are POST endpoints protected by the API key
and persist operator/reason with every change so the unattended worker can
observe them through restarts.

This router is completely separate from the manual paper desk in
``api/paper_trading.py``.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Iterable, Iterator, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from core.auth import AuthPrincipal, require_operator, require_principal, verify_api_key
from core.experiment.alerts import read_alerts
from core.experiment.ledger import ACCOUNT_ID, ExperimentLedger
from core.experiment.session import build_session_plan
from core.experiment.strategy import DEFAULT_STRATEGY, STRATEGY_VERSION
from core.trader_core.calendar import IST, get_default_calendar

router = APIRouter(
    prefix="/api/experiment",
    tags=["experiment"],
    dependencies=[Depends(require_operator)],
)


# ---------------------------------------------------------------------------
# Helpers (read-only)
# ---------------------------------------------------------------------------
def _db_path() -> str:
    path = "data/experiment/experiment.db"
    if not os.path.exists(path) and os.path.exists("data/experiment/validation.db"):
        path = "data/experiment/validation.db"
    return os.getenv("EXPERIMENT_DB_PATH", path)


def _alert_path() -> str:
    name = "validation.jsonl" if _db_path().endswith("/validation.db") else "alerts.jsonl"
    return os.getenv("EXPERIMENT_ALERT_LOG", "data/experiment/" + name)


def _now_ist() -> datetime:
    return datetime.now(IST)


def _iso_from_epoch(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), IST).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _epoch_to_date(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), IST).date().isoformat()
    except (TypeError, ValueError, OSError):
        return None


@contextmanager
def _read_ledger() -> Iterator[Optional[ExperimentLedger]]:
    path = _db_path()
    if not os.path.exists(path):
        yield None
        return
    try:
        ledger = ExperimentLedger(path, read_only=True)
    except (sqlite3.Error, FileNotFoundError):
        yield None
        return
    try:
        # The watchdog can create the worker tables before the first session.
        yield ledger if ledger.initialized() else None
    finally:
        ledger.close()


def _open_read_store() -> Optional[sqlite3.Connection]:
    """Read-only connection for worker lease/heartbeat/incident tables."""
    path = _db_path()
    if not os.path.exists(path):
        return None
    try:
        uri = "file:%s?mode=ro" % quote(os.path.abspath(path))
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error:
        return None


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _worker_state() -> Dict[str, Any]:
    now = _now_ist()
    result: Dict[str, Any] = {
        "lease_active": False,
        "lease_owner": None,
        "lease_expires_at": None,
        "fencing_token": None,
        "last_heartbeat_at": None,
        "heartbeat_age_seconds": None,
        "heartbeat_status": None,
        "heartbeat_detail": None,
        "incidents": [],
        "reconciliations": [],
    }
    conn = _open_read_store()
    if conn is None:
        return result
    try:
        if _table_exists(conn, "experiment_feed"):
            result["feed"] = dict(conn.execute(
                "SELECT symbol, at FROM experiment_feed WHERE account_id=?", (ACCOUNT_ID,)
            ))
        if _table_exists(conn, "worker_lease") and _table_exists(conn, "worker_heartbeat"):
            lease = conn.execute("SELECT * FROM worker_lease WHERE id = 1").fetchone()
            heartbeat = conn.execute(
                "SELECT * FROM worker_heartbeat ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if lease is not None:
                expires = float(lease["expires_at"])
                result.update(
                    {
                        "lease_active": expires > now.timestamp(),
                        "lease_owner": lease["owner_id"],
                        "lease_expires_at": _iso_from_epoch(expires),
                        "fencing_token": int(lease["fencing_token"]),
                    }
                )
            if heartbeat is not None:
                at = float(heartbeat["at"])
                result.update(
                    {
                        "last_heartbeat_at": _iso_from_epoch(at),
                        "heartbeat_age_seconds": round(max(0.0, now.timestamp() - at), 3),
                        "heartbeat_status": heartbeat["status"],
                        "heartbeat_detail": heartbeat["detail"],
                    }
                )
        if _table_exists(conn, "health_incidents"):
            rows = conn.execute(
                "SELECT * FROM health_incidents ORDER BY id DESC LIMIT 30"
            ).fetchall()
            result["incidents"] = [
                {
                    "id": int(r["id"]),
                    "at": _iso_from_epoch(r["at"]),
                    "kind": r["kind"],
                    "detail": r["detail"],
                    "symbol": r["symbol"],
                }
                for r in rows
            ]
        if _table_exists(conn, "bar_reconciliations"):
            rows = conn.execute(
                """SELECT id, at, session_date, ok,
                          json_extract(report_json, '$.checked_bars') AS checked,
                          json_array_length(report_json, '$.mismatches') AS mismatches,
                          json_array_length(report_json, '$.missing_from_ours') AS missing,
                          json_array_length(report_json, '$.extra_in_ours') AS extra
                   FROM bar_reconciliations ORDER BY id DESC LIMIT 5"""
            ).fetchall()
            for r in rows:
                report = {"checked_bars": r["checked"], "mismatches": r["mismatches"],
                          "missing": r["missing"], "extra": r["extra"]}
                result["reconciliations"].append(
                    {
                        "id": int(r["id"]),
                        "at": _iso_from_epoch(r["at"]),
                        "session_date": r["session_date"],
                        "ok": bool(r["ok"]),
                        "report": report,
                    }
                )
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return result


def _recent_alerts(limit: int = 30) -> List[Dict[str, Any]]:
    try:
        alerts = read_alerts(_alert_path())
    except OSError:
        return []
    return list(reversed(alerts[-max(1, int(limit)):]))


def _account_payload(account: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not account:
        return None
    return {
        "account_id": account.get("account_id", ACCOUNT_ID),
        "strategy_version": account.get("strategy_version"),
        "mode": account.get("mode", "forward"),
        "initial_capital": float(account.get("initial_capital") or 0.0),
        "cash": float(account.get("cash") or 0.0),
        "reserved_cash": float(account.get("reserved_cash") or 0.0),
        "start_of_day_equity": float(account.get("start_of_day_equity") or 0.0),
        "peak_equity": float(account.get("peak_equity") or 0.0),
        "realized_pnl": float(account.get("realized_pnl") or 0.0),
        "fees_paid": float(account.get("fees_paid") or 0.0),
        "paused_entries": bool(account.get("paused_entries")),
        "flatten_locked": bool(account.get("flatten_locked")),
        "daily_lock_date": account.get("daily_lock_date"),
        "entries_today": int(account.get("entries_today") or 0),
        "unresolved_flag": bool(account.get("unresolved_flag")),
        "unresolved_detail": account.get("unresolved_detail"),
        "last_session_date": account.get("last_session_date"),
        "created_at": _iso_from_epoch(account.get("created_at")),
        "updated_at": _iso_from_epoch(account.get("updated_at")),
    }


def _derive_live_state(
    account: Optional[Dict[str, Any]],
    worker: Dict[str, Any],
    plan: Any,
    *,
    now: datetime,
) -> Dict[str, Any]:
    if account is None:
        return {
            "state": "not_started",
            "label": "Not initialized",
            "reason": "no experiment account in ledger",
            "is_live": False,
        }
    mode = account.get("mode") or "forward"
    latest_date = _latest_activity_date(account)
    heartbeat_fresh = (
        worker.get("heartbeat_age_seconds") is not None
        and float(worker["heartbeat_age_seconds"]) <= 20.0
    )
    running = bool(worker.get("lease_active")) and heartbeat_fresh and worker.get(
        "heartbeat_status"
    ) in ("running", "starting")
    if account.get("flatten_locked"):
        return {
            "state": "locked",
            "label": "Flatten & lock active",
            "reason": "operator or risk control locked the account",
            "is_live": running,
        }
    if account.get("paused_entries"):
        return {
            "state": "paused",
            "label": "Entries paused (exits continue)",
            "reason": "entry pause persisted on the account",
            "is_live": running,
        }
    if account.get("unresolved_flag"):
        return {
            "state": "unresolved",
            "label": "Unresolved positions",
            "reason": account.get("unresolved_detail")
            or "prior-session positions block new entries",
            "is_live": running,
        }
    if account.get("daily_lock_date") and (
        account.get("daily_lock_date") == now.date().isoformat()
        or account.get("daily_lock_date") == latest_date
    ):
        return {
            "state": "paused",
            "label": "Daily loss lock",
            "reason": "daily loss limit reached; entries locked for the day",
            "is_live": running,
        }
    if running:
        return {
            "state": "running",
            "label": "Running",
            "reason": worker.get("heartbeat_detail") or "worker lease active",
            "is_live": True,
        }
    if mode == "replay":
        return {
            "state": "closed",
            "label": "Replay / closed",
            "reason": "replay fixture data; no live worker attached",
            "is_live": False,
        }
    if not plan.is_trading_day:
        return {
            "state": "closed",
            "label": "Closed",
            "reason": plan.reason,
            "is_live": False,
        }
    if plan.session_start and plan.session_end and not (
        plan.session_start <= now <= plan.session_end
    ):
        return {
            "state": "closed",
            "label": "Closed",
            "reason": "outside regular session hours",
            "is_live": False,
        }
    if worker.get("last_heartbeat_at") and not heartbeat_fresh:
        return {
            "state": "degraded",
            "label": "Degraded",
            "reason": "worker heartbeat is stale or lease is missing",
            "is_live": False,
        }
    return {
        "state": "degraded" if worker.get("lease_active") else "closed",
        "label": "Degraded" if worker.get("lease_active") else "Closed",
        "reason": worker.get("heartbeat_detail")
        or "worker is not currently heartbeating",
        "is_live": False,
    }


def _latest_activity_date(account: Dict[str, Any]) -> Optional[str]:
    return account.get("last_session_date")


def _format_decision(row: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(row)
    item["at"] = _iso_from_epoch(item.get("created_at"))
    status = str(item.get("status") or "").upper()
    qualified = item.get("qualified")
    if status in ("ORDER_PLACED", "FILLED"):
        kind = "entered"
    elif status == "SKIPPED" and qualified:
        kind = "near_miss"
    elif status == "REJECTED_SIGNAL":
        kind = "rejected_signal"
    elif status == "SKIPPED":
        kind = "skipped"
    elif status in ("TRIGGERED",):
        kind = "exit"
    else:
        kind = status.lower()
    item["kind"] = kind
    return item


def _format_fill(row: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(row)
    item["filled_at"] = _iso_from_epoch(item.get("filled_at"))
    item["value"] = float(item.get("price") or 0.0) * int(item.get("quantity") or 0)
    item["detail"] = item.get("detail") or {}
    return item


def _format_order(row: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(row)
    item["created_at"] = _iso_from_epoch(item.get("created_at"))
    item["expires_at"] = _iso_from_epoch(item.get("expires_at"))
    item["detail"] = item.get("detail") or {}
    return item


def _format_position(row: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    item = dict(row)
    qty = int(item.get("quantity") or 0)
    entry = float(item.get("entry_price") or 0.0)
    mark = float(item.get("last_price") or entry)
    fees = float(item.get("fees_paid") or 0.0)
    stop = float(item.get("stop") or 0.0)
    target = float(item.get("target") or 0.0)
    entry_at = item.get("entry_at")
    last_at = item.get("last_price_at")
    held = max(0.0, now.timestamp() - float(entry_at)) if entry_at else 0.0
    price_age = (
        max(0.0, now.timestamp() - float(last_at)) if last_at is not None else None
    )
    item.update(
        {
            "entry_at": _iso_from_epoch(entry_at),
            "exit_at": _iso_from_epoch(item.get("exit_at")),
            "last_price_at": _iso_from_epoch(last_at),
            "market_value": round(mark * qty, 2),
            "unrealized_pnl": round((mark - entry) * qty, 2),
            "unrealized_pnl_net": round((mark - entry) * qty - fees, 2),
            "current_risk": round(max(0.0, mark - stop) * qty, 2),
            "risk_per_share": max(0.0, entry - stop),
            "was_stopped_out": bool(item.get("exit_price") and item.get("exit_price") <= stop)
            if item.get("status") == "CLOSED"
            else False,
            "time_held_seconds": round(held, 3),
            "last_price_age_seconds": round(price_age, 3) if price_age is not None else None,
            "mark_source": "last_quote" if last_at is not None else "entry_fill",
            "realized_pnl_net": round(float(item.get("realized_pnl") or 0.0), 2),
        }
    )
    return item


# ---------------------------------------------------------------------------
# Read-only endpoints
# ---------------------------------------------------------------------------
@router.get("/review")
def review_sessions() -> Dict[str, Any]:
    with _read_ledger() as ledger:
        return {"status": "success", "data": ledger.review() if ledger else None}


@router.get("/status")
def get_status() -> Dict[str, Any]:
    now = _now_ist()
    worker = _worker_state()
    plan = build_session_plan(now, get_default_calendar())
    with _read_ledger() as ledger:
        if ledger is None:
            account = None
            metrics: Dict[str, Any] = {}
            params = None
            universe = None
            latest_date = None
            coverage = {}
            latest_decision = None
            positions: List[Dict[str, Any]] = []
            reconciliations: List[Dict[str, Any]] = worker.get("reconciliations", [])
        else:
            account = ledger.get_account(ACCOUNT_ID)
            metrics = ledger.portfolio_metrics(ACCOUNT_ID) if account else {}
            params = ledger.get_parameters(account.get("strategy_version") if account else None)
            universe = ledger.latest_universe(ACCOUNT_ID)
            latest_date = ledger.latest_session_date(ACCOUNT_ID)
            coverage = ledger.coverage(latest_date)
            decisions = ledger.list_decisions(limit=1, account_id=ACCOUNT_ID, action="ENTRY")
            latest_decision = decisions[0] if decisions else None
            positions = ledger.list_positions("OPEN", account_id=ACCOUNT_ID)
            reconciliations = worker.get("reconciliations", [])

    live = _derive_live_state(account, worker, plan, now=now)
    account_data = _account_payload(account)
    feed = worker.get("feed", {})
    last_quotes = list(feed.values())
    next_scan = now.replace(second=0, microsecond=0) + timedelta(minutes=5 - now.minute % 5)
    if plan.entry_start:
        next_scan = max(next_scan, plan.entry_start)
    last_quote_at = _iso_from_epoch(max(last_quotes)) if last_quotes else None
    quote_age = (
        round(max(0.0, now.timestamp() - max(last_quotes)), 3) if last_quotes else None
    )
    universe_symbols = (universe or {}).get("symbols") if universe else None
    if not universe_symbols:
        universe_symbols = [p.get("symbol") for p in positions if p.get("symbol")]
    strategy = (params or {}).get("parameters", {}).get("strategy") if params else None
    return {
        "status": "success",
        "data": {
            "label": "PAPER",
            "mode": (account or {}).get("mode", "replay" if latest_date else "forward"),
            "strategy_version": (account or {}).get("strategy_version") or STRATEGY_VERSION,
            "strategy_parameters": strategy or DEFAULT_STRATEGY.to_dict(),
            "risk_parameters": (params or {}).get("parameters", {}) if params else None,
            "cost_model": (params or {}).get("costs", {}) if params else None,
            "generated_at": now.isoformat(),
            "session": {
                "date": latest_date or now.date().isoformat(),
                "is_trading_day": plan.is_trading_day,
                "entries_allowed": bool(live["is_live"] and live["state"] == "running"
                                        and (account or {}).get("mode") == "forward"
                                        and plan.allows_entries_at(now)[0]),
                "reason": plan.reason,
                "is_special_session": plan.is_special_session,
                "session_start": plan.session_start.isoformat() if plan.session_start else None,
                "session_end": plan.session_end.isoformat() if plan.session_end else None,
                "entry_start": plan.entry_start.isoformat() if plan.entry_start else None,
                "entry_end": plan.entry_end.isoformat() if plan.entry_end else None,
                "square_off_at": plan.square_off_at.isoformat() if plan.square_off_at else None,
            },
            "live": live,
            "worker": {
                "lease_active": bool(worker.get("lease_active")),
                "lease_owner": worker.get("lease_owner"),
                "lease_expires_at": worker.get("lease_expires_at"),
                "fencing_token": worker.get("fencing_token"),
                "last_heartbeat_at": worker.get("last_heartbeat_at"),
                "heartbeat_age_seconds": worker.get("heartbeat_age_seconds"),
                "heartbeat_status": worker.get("heartbeat_status"),
                "heartbeat_detail": worker.get("heartbeat_detail"),
            },
            "last_scan_at": _iso_from_epoch((latest_decision or {}).get("created_at")),
            "last_quote_at": last_quote_at,
            "quote_age_seconds": quote_age,
            "next_scan_at": next_scan.isoformat() if live["is_live"] and plan.entry_end and next_scan <= plan.entry_end else None,
            "symbols_covered": sum(0 <= now.timestamp() - feed.get(s, 0) <= 5 for s in universe_symbols),
            "symbols_expected": len(universe_symbols or []),
            "depth_coverage": coverage,
            "universe": universe or {"symbols": universe_symbols or [], "as_of": None},
            "account": account_data,
            "metrics": metrics,
            "controls": {
                "paused_entries": bool((account or {}).get("paused_entries")),
                "flatten_locked": bool((account or {}).get("flatten_locked")),
                "daily_lock_date": (account or {}).get("daily_lock_date"),
            },
            "risk_limits": {
                "risk_budget_pct": 0.25,
                "max_position_pct": 15.0,
                "max_positions": 4,
                "max_per_sector": 2,
                "max_entries_per_day": 8,
                "daily_loss_limit_pct": 1.0,
                "max_drawdown_pct": 5.0,
                "max_spread_bps": 10.0,
            },
            "alerts": _recent_alerts(20),
            "incidents": worker.get("incidents", []),
            "reconciliations": reconciliations[:5],
        },
    }


@router.get("/portfolio")
def get_portfolio(principal: AuthPrincipal = Depends(require_principal)) -> Dict[str, Any]:
    now = _now_ist()
    with _read_ledger() as ledger:
        if ledger is None:
            return {
                "status": "success",
                "data": {
                    "initialized": False,
                    "account": None,
                    "metrics": {},
                    "positions": [],
                    "closed_positions": [],
                },
            }
        account = ledger.get_account(ACCOUNT_ID)
        metrics = ledger.portfolio_metrics(ACCOUNT_ID) if account else {}
        open_rows = ledger.list_positions("OPEN", account_id=ACCOUNT_ID)
        all_rows = ledger.list_positions(None, account_id=ACCOUNT_ID)
    positions = [_format_position(row, now) for row in open_rows]
    closed = [
        _format_position(row, now)
        for row in all_rows
        if str(row.get("status")) != "OPEN"
    ]
    return {
        "status": "success",
        "data": {
            "initialized": account is not None,
            "account": _account_payload(account),
            "metrics": metrics,
            "positions": positions,
            "closed_positions": closed[:100],
        },
    }


@router.get("/today")
def get_today(
    date_str: Optional[str] = Query(None, alias="date"),
    principal: AuthPrincipal = Depends(require_principal),
) -> Dict[str, Any]:
    with _read_ledger() as ledger:
        if ledger is None:
            return {
                "status": "success",
                "data": {
                    "session_date": date_str,
                    "buys": [],
                    "sells": [],
                    "fills": [],
                    "pending_orders": [],
                    "orders": [],
                    "closed_positions": [],
                    "decisions": [],
                    "summary": {
                        "buy_count": 0,
                        "sell_count": 0,
                        "buy_value": 0.0,
                        "sell_value": 0.0,
                        "fees": 0.0,
                        "realized_pnl": 0.0,
                    },
                },
            }
        session_date = date_str or ledger.latest_session_date(ACCOUNT_ID) or _now_ist().date().isoformat()
        fills_raw = ledger.list_fills(limit=1000, account_id=ACCOUNT_ID)
        orders_raw = ledger.list_orders(limit=1000, account_id=ACCOUNT_ID)
        positions_raw = ledger.list_positions(None, account_id=ACCOUNT_ID)
        decisions_raw = ledger.list_decisions(limit=5000, session_date=session_date, account_id=ACCOUNT_ID)
        pending_raw = ledger.open_orders(account_id=ACCOUNT_ID)

    fills = []
    for row in fills_raw:
        if _epoch_to_date(row.get("filled_at")) != session_date:
            continue
        fills.append(_format_fill(row))
    buys = [f for f in fills if str(f.get("side")).upper() == "BUY"]
    sells = [f for f in fills if str(f.get("side")).upper() == "SELL"]
    orders = [
        _format_order(r)
        for r in orders_raw
        if _epoch_to_date(r.get("created_at")) == session_date
    ]
    pending = [_format_order(r) for r in pending_raw]
    closed_positions = []
    for row in positions_raw:
        if str(row.get("status")) == "OPEN":
            continue
        if _epoch_to_date(row.get("exit_at")) == session_date:
            closed_positions.append(_format_position(row, _now_ist()))
    fees = sum(float(f.get("fees") or 0.0) for f in fills)
    realized = sum(f["detail"].get("realized_pnl", 0) for f in sells)
    decisions = [_format_decision(d) for d in decisions_raw]
    return {
        "status": "success",
        "data": {
            "session_date": session_date,
            "buys": buys,
            "sells": sells,
            "fills": fills,
            "pending_orders": pending,
            "orders": orders,
            "closed_positions": closed_positions,
            "decisions": decisions,
            "summary": {
                "buy_count": len(buys),
                "sell_count": len(sells),
                "buy_value": round(sum(float(f["value"]) for f in buys), 2),
                "sell_value": round(sum(float(f["value"]) for f in sells), 2),
                "fees": round(fees, 2),
                "realized_pnl": round(realized, 2),
            },
        },
    }


@router.get("/decisions")
def get_decisions(
    date_str: Optional[str] = Query(None, alias="date"),
    symbol: Optional[str] = None,
    status: Optional[str] = None,
    action: Optional[str] = None,
    kind: Optional[str] = None,
    limit: int = Query(200, ge=1, le=1000),
) -> Dict[str, Any]:
    with _read_ledger() as ledger:
        if ledger is None:
            return {"status": "success", "data": {"decisions": [], "count": 0}}
        rows = ledger.list_decisions(
            limit=1000,
            session_date=date_str,
            symbol=symbol,
            status=status,
            account_id=ACCOUNT_ID,
        )
    decisions = [_format_decision(r) for r in rows]
    if action:
        decisions = [d for d in decisions if str(d.get("action")).upper() == action.upper()]
    if kind:
        decisions = [d for d in decisions if d.get("kind") == kind]
    decisions = decisions[:limit]
    return {"status": "success", "data": {"decisions": decisions, "count": len(decisions)}}


def _parse_iso_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


@router.get("/performance")
def get_performance(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    symbol: Optional[str] = None,
    sector: Optional[str] = None,
    time_of_day: Optional[str] = Query(None, pattern="^(morning|afternoon)$"),
    strategy_version: Optional[str] = None,
) -> Dict[str, Any]:
    now = _now_ist()
    with _read_ledger() as ledger:
        if ledger is None:
            return {
                "status": "success",
                "data": {"initialized": False, "metrics": {}, "equity_curve": [], "trades": []},
            }
        account = ledger.get_account(ACCOUNT_ID)
        current_metrics = ledger.portfolio_metrics(ACCOUNT_ID) if account else {}
        all_positions = ledger.list_positions(None, account_id=ACCOUNT_ID)
        fills = ledger.list_fills(limit=1_000_000, account_id=ACCOUNT_ID)
        snapshots = ledger.list_equity_snapshots(limit=1_000_000, account_id=ACCOUNT_ID)
        ratios = ledger.benchmark_returns()
        params = ledger.get_parameters(account.get("strategy_version") if account else None)

    start = _parse_iso_date(from_date)
    end = _parse_iso_date(to_date)
    symbol_f = symbol.upper().strip() if symbol else None
    sector_f = sector.strip() if sector else None

    def position_matches(row: Dict[str, Any]) -> bool:
        if symbol_f and str(row.get("symbol")).upper() != symbol_f:
            return False
        if sector_f and str(row.get("sector") or "") != sector_f:
            return False
        if strategy_version and str(row.get("strategy_version") or "") != strategy_version:
            return False
        pdate = _parse_iso_date(str(row.get("session_date") or ""))
        if start and pdate and pdate < start:
            return False
        if end and pdate and pdate > end:
            return False
        if time_of_day and row.get("entry_at") is not None:
            hour = datetime.fromtimestamp(float(row["entry_at"]), IST).hour
            if time_of_day == "morning" and hour >= 12:
                return False
            if time_of_day == "afternoon" and hour < 12:
                return False
        return True

    filtered_positions = [p for p in all_positions if position_matches(p)]
    filtered_ids = {p["position_id"] for p in filtered_positions}
    position_fills = [f for f in fills if f.get("position_id") in filtered_ids]
    closed = [p for p in filtered_positions if str(p.get("status")) == "CLOSED"]
    trades = []
    fees_by_position: Dict[str, float] = {}
    bought: Dict[str, int] = {}
    slippage_by_position: Dict[str, float] = {}
    for fill in position_fills:
        pid = str(fill.get("position_id") or "")
        if fill["side"] == "BUY":
            bought[pid] = bought.get(pid, 0) + int(fill["quantity"])
        fees_by_position[pid] = fees_by_position.get(pid, 0.0) + float(fill.get("fees") or 0.0)
        slippage_by_position[pid] = slippage_by_position.get(pid, 0.0) + float(fill.get("slippage_cost") or 0.0)
    for row in closed:
        pid = str(row.get("position_id"))
        entry = float(row.get("entry_price") or 0.0)
        exit_p = float(row.get("exit_price") or 0.0)
        qty = bought.get(pid, 0)
        net = float(row.get("realized_pnl") or 0.0)
        trades.append(
            {
                "position_id": pid,
                "symbol": row.get("symbol"),
                "sector": row.get("sector"),
                "session_date": row.get("session_date"),
                "quantity": qty,
                "entry_price": entry,
                "exit_price": exit_p,
                "entry_at": _iso_from_epoch(row.get("entry_at")),
                "exit_at": _iso_from_epoch(row.get("exit_at")),
                "exit_reason": row.get("exit_reason"),
                "gross_pnl": round((exit_p - entry) * qty, 2),
                "net_pnl": round(net, 2),
                "fees": round(fees_by_position.get(pid, 0.0), 2),
                "slippage_cost": round(slippage_by_position.get(pid, 0.0), 2),
            }
        )

    wins = [t for t in trades if t["net_pnl"] > 0]
    losses = [t for t in trades if t["net_pnl"] < 0]
    gross_profit = sum(t["net_pnl"] for t in wins)
    gross_loss = abs(sum(t["net_pnl"] for t in losses))
    net_pnl = sum(t["net_pnl"] for t in trades)
    gross_pnl = sum(t["gross_pnl"] for t in trades)
    fees_total = sum(t["fees"] for t in trades)
    turnover = sum(
        float(f.get("price") or 0.0) * int(f.get("quantity") or 0) for f in position_fills
    )
    account_strategy_version = (account or {}).get("strategy_version") or STRATEGY_VERSION
    filtered_snapshots = []
    if not strategy_version or strategy_version == account_strategy_version:
        for snap in snapshots:
            sdate = _parse_iso_date(str(snap.get("session_date") or ""))
            if start and sdate and sdate < start:
                continue
            if end and sdate and sdate > end:
                continue
            filtered_snapshots.append(
                {
                    "id": snap.get("id"),
                    "at": _iso_from_epoch(snap.get("at")),
                    "session_date": snap.get("session_date"),
                    "cash": float(snap.get("cash") or 0.0),
                    "positions_value": float(snap.get("positions_value") or 0.0),
                    "equity": float(snap.get("equity") or 0.0),
                    "peak_equity": float(snap.get("peak_equity") or 0.0),
                    "drawdown_pct": float(snap.get("drawdown_pct") or 0.0),
                    "realized_pnl": float(snap.get("realized_pnl") or 0.0),
                    "unrealized_pnl": float(snap.get("unrealized_pnl") or 0.0),
                    "fees_paid": float(snap.get("fees_paid") or 0.0),
                }
            )
    avg_exposure = (
        sum(s["positions_value"] for s in filtered_snapshots) / len(filtered_snapshots)
        if filtered_snapshots
        else 0.0
    )
    avg_equity = (
        sum(s["equity"] for s in filtered_snapshots) / len(filtered_snapshots)
        if filtered_snapshots
        else 0.0
    )
    initial_capital = float((account or {}).get("initial_capital") or 0.0)
    total_return_pct = (
        ((current_metrics.get("equity", initial_capital) - initial_capital) / initial_capital * 100.0)
        if initial_capital
        else 0.0
    )
    max_drawdown = min((s["drawdown_pct"] for s in filtered_snapshots), default=0.0)
    sessions = sorted({s["session_date"] for s in filtered_snapshots})
    index_return = None
    if sessions and all(day in ratios for day in sessions):
        compounded = 1.0
        for day in sessions:
            compounded *= ratios[day]
        index_return = round(100 * (compounded - 1), 4)
    metrics = {
        "closed_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / len(trades) * 100.0, 2) if trades else 0.0,
        "net_pnl": round(net_pnl, 2),
        "gross_pnl": round(gross_pnl, 2),
        "fees": round(fees_total, 2),
        "slippage_cost": round(sum(t["slippage_cost"] for t in trades), 2),
        "avg_win": round(gross_profit / len(wins), 2) if wins else 0.0,
        "avg_loss": round(-gross_loss / len(losses), 2) if losses else 0.0,
        "expectancy": round(net_pnl / len(trades), 2) if trades else 0.0,
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss > 0 else None,
        "turnover": round(turnover, 2),
        "avg_exposure": round(avg_exposure, 2),
        "exposure_pct": round(avg_exposure / avg_equity * 100.0, 2) if avg_equity > 0 else 0.0,
        "max_drawdown_pct": round(max_drawdown, 3),
        "total_return_pct": round(total_return_pct, 3),
        "current_equity": round(float(current_metrics.get("equity") or 0.0), 2),
        "initial_capital": initial_capital,
        "strategy_version": account_strategy_version,
        "mode": (account or {}).get("mode") or "forward",
        "filters": {
            "from_date": from_date,
            "to_date": to_date,
            "symbol": symbol_f,
            "sector": sector_f,
            "time_of_day": time_of_day,
            "strategy_version": strategy_version,
        },
        "benchmark": {
            "nifty50_return_pct": index_return,
            "sessions": len(sessions),
            "covered": sum(day in ratios for day in sessions),
            "note": "NIFTY 50 compounded regular-session open to close; excludes overnight moves.",
        },
        "parameters_recorded": bool(params),
    }
    return {
        "status": "success",
        "data": {
            "initialized": account is not None,
            "metrics": metrics,
            "equity_curve": filtered_snapshots,
            "trades": sorted(trades, key=lambda t: str(t.get("exit_at") or "")),
            "benchmark": metrics["benchmark"],
        },
    }


# ---------------------------------------------------------------------------
# CSV / JSON export
# ---------------------------------------------------------------------------
def _csv_response(rows: Iterable[Dict[str, Any]], fieldnames: List[str], filename: str) -> StreamingResponse:
    def chunks():
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            if output.tell() >= 65536:
                yield output.getvalue()
                output.seek(0)
                output.truncate()
        yield output.getvalue()
    return StreamingResponse(
        chunks(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s"' % filename},
    )


@router.get("/export")
def export_experiment(
    format: str = Query("csv", pattern="^(csv|json)$"),
    dataset: str = Query("trades", pattern="^(trades|decisions|orders|positions|equity|all)$"),
    date_str: Optional[str] = Query(None, alias="date"),
    auth: bool = Depends(verify_api_key),
):
    parsed = _parse_iso_date(date_str)
    if date_str is not None and (not parsed or parsed.isoformat() != date_str):
        raise HTTPException(422, "Expected date YYYY-MM-DD")
    day = datetime.combine(parsed, time.min, tzinfo=IST) if parsed else None
    now = _now_ist()
    formatters = {
        "trades": _format_fill, "orders": _format_order, "decisions": _format_decision,
        "positions": lambda r: _format_position(r, now),
        "equity": lambda r: {**r, "at": _iso_from_epoch(r["at"])},
        "controls": lambda r: {**r, "at": _iso_from_epoch(r["at"])},
    }

    def records(ledger, name):
        if ledger:
            for row in ledger.export_rows(name, day):
                yield formatters[name](row)

    def single(name):
        with _read_ledger() as ledger:
            yield from records(ledger, name)

    if format == "json":
        # Preserve the full JSON journal contract, including operator history.
        def journal():
            meta = {"account_id": ACCOUNT_ID, "session_date": date_str}
            yield '{"status":"success","data":' + json.dumps(meta)[:-1]
            with _read_ledger() as ledger:
                for name in formatters:
                    yield ',' + json.dumps(name) + ':['
                    buf = io.StringIO()
                    for index, row in enumerate(records(ledger, name)):
                        buf.write(("," if index else "") + json.dumps(row))
                        if buf.tell() >= 65536:
                            yield buf.getvalue()
                            buf = io.StringIO()
                    yield buf.getvalue() + "]"
            yield "}}"
        return StreamingResponse(journal(), media_type="application/json")
    stamp = date_str or _now_ist().date().isoformat()
    if dataset == "decisions":
        rows = (
            {
                "decision_id": d.get("decision_id"),
                "created_at": d.get("at"),
                "session_date": d.get("session_date"),
                "bar_start": d.get("bar_start"),
                "bar_end": d.get("bar_end"),
                "symbol": d.get("symbol"),
                "sector": d.get("sector"),
                "action": d.get("action"),
                "status": d.get("status"),
                "kind": d.get("kind"),
                "qualified": d.get("qualified"),
                "reason": d.get("reason"),
                "close": d.get("close"),
                "atr": d.get("atr"),
                "spread_bps": d.get("spread_bps"),
                "indicators": json.dumps(d.get("indicators") or {}, sort_keys=True),
                "checks": json.dumps(d.get("checks") or {}, sort_keys=True),
                "sizing": json.dumps(d.get("sizing") or {}, sort_keys=True),
                "detail": json.dumps(d.get("detail") or {}, sort_keys=True),
            }
            for d in single("decisions")
        )
        return _csv_response(
            rows,
            [
                "decision_id", "created_at", "session_date", "bar_start", "bar_end",
                "symbol", "sector", "action", "status", "kind", "qualified", "reason",
                "close", "atr", "spread_bps", "indicators", "checks", "sizing", "detail",
            ],
            "experiment_decisions_%s.csv" % stamp,
        )
    if dataset == "orders":
        rows = (
            {
                "order_id": o.get("order_id"),
                "created_at": o.get("created_at"),
                "expires_at": o.get("expires_at"),
                "decision_id": o.get("decision_id"),
                "position_id": o.get("position_id"),
                "symbol": o.get("symbol"),
                "side": o.get("side"),
                "quantity": o.get("quantity"),
                "filled_quantity": o.get("filled_quantity"),
                "cancelled_quantity": o.get("cancelled_quantity"),
                "status": o.get("status"),
                "reason": o.get("reason"),
                "reference_price": o.get("reference_price"),
                "avg_fill_price": o.get("avg_fill_price"),
            }
            for o in single("orders")
        )
        return _csv_response(
            rows,
            [
                "order_id", "created_at", "expires_at", "decision_id", "position_id",
                "symbol", "side", "quantity", "filled_quantity", "cancelled_quantity",
                "status", "reason", "reference_price", "avg_fill_price",
            ],
            "experiment_orders_%s.csv" % stamp,
        )
    if dataset == "positions":
        rows = (
            {
                "position_id": p.get("position_id"),
                "symbol": p.get("symbol"),
                "sector": p.get("sector"),
                "status": p.get("status"),
                "session_date": p.get("session_date"),
                "entry_at": p.get("entry_at"),
                "entry_price": p.get("entry_price"),
                "quantity": p.get("quantity"),
                "stop": p.get("stop"),
                "target": p.get("target"),
                "last_price": p.get("last_price"),
                "exit_at": p.get("exit_at"),
                "exit_price": p.get("exit_price"),
                "exit_reason": p.get("exit_reason"),
                "realized_pnl_net": p.get("realized_pnl_net"),
                "unrealized_pnl_net": p.get("unrealized_pnl_net"),
                "entry_decision_id": p.get("entry_decision_id"),
                "exit_decision_id": p.get("exit_decision_id"),
            }
            for p in single("positions")
        )
        return _csv_response(
            rows,
            [
                "position_id", "symbol", "sector", "status", "session_date", "entry_at",
                "entry_price", "quantity", "stop", "target", "last_price", "exit_at",
                "exit_price", "exit_reason", "realized_pnl_net", "unrealized_pnl_net",
                "entry_decision_id", "exit_decision_id",
            ],
            "experiment_positions_%s.csv" % stamp,
        )
    if dataset == "equity":
        return _csv_response(
            single("equity"),
            [
                "id", "at", "session_date", "cash", "positions_value", "equity",
                "peak_equity", "drawdown_pct", "realized_pnl", "unrealized_pnl", "fees_paid",
            ],
            "experiment_equity_%s.csv" % stamp,
        )
    if dataset == "all":
        def combined():
            with _read_ledger() as ledger:
                for name, kind, key, stamp_key in [
                    ("trades", "fill", "fill_id", "filled_at"),
                    ("decisions", "decision", "decision_id", "at"),
                    ("orders", "order", "order_id", "created_at"),
                    ("positions", "position", "position_id", "entry_at"),
                    ("equity", "equity", "id", "at"),
                    ("controls", "control", "id", "at"),
                ]:
                    for row in records(ledger, name):
                        yield {**row, "record": kind, "id": row[key], "at": row[stamp_key],
                               "side": row.get("side", row.get("action")),
                               "price": row.get("price", row.get("close")),
                               "net_pnl": row.get("realized_pnl_net"),
                               "detail": json.dumps(row, sort_keys=True)}
        return _csv_response(
            combined(),
            ["record", "id", "at", "symbol", "side", "quantity", "price", "fees", "net_pnl", "decision_id", "position_id", "order_id", "detail"],
            "experiment_journal_%s.csv" % stamp,
        )
    rows = (
        {
            "fill_id": t.get("fill_id"),
            "filled_at": t.get("filled_at"),
            "order_id": t.get("order_id"),
            "decision_id": t.get("decision_id"),
            "position_id": t.get("position_id"),
            "symbol": t.get("symbol"),
            "side": t.get("side"),
            "quantity": t.get("quantity"),
            "price": t.get("price"),
            "value": t.get("value"),
            "fees": t.get("fees"),
            "slippage_cost": t.get("slippage_cost"),
            "quote_timestamp": t.get("quote_timestamp"),
            "exit_reason": (t.get("detail") or {}).get("exit_reason"),
            "trigger_price": (t.get("detail") or {}).get("trigger_price"),
            "bid": (t.get("detail") or {}).get("bid"),
            "ask": (t.get("detail") or {}).get("ask"),
            "base_price": (t.get("detail") or {}).get("base_price"),
        }
        for t in single("trades")
    )
    return _csv_response(
        rows,
        [
            "fill_id", "filled_at", "order_id", "decision_id", "position_id", "symbol",
            "side", "quantity", "price", "value", "fees", "slippage_cost",
            "quote_timestamp", "exit_reason", "trigger_price", "bid", "ask", "base_price",
        ],
        "experiment_trades_%s.csv" % stamp,
    )


# ---------------------------------------------------------------------------
# Protected operator controls (persisted with operator + reason)
# ---------------------------------------------------------------------------
class ControlRequest(BaseModel):
    operator: str = Field(..., min_length=1, max_length=120)
    reason: str = Field(..., min_length=1, max_length=500)


class PauseEntriesRequest(ControlRequest):
    paused: bool


class FlattenLockRequest(ControlRequest):
    locked: bool


@router.get("/controls")
def get_controls() -> Dict[str, Any]:
    with _read_ledger() as ledger:
        if ledger is None:
            return {
                "status": "success",
                "data": {"controls": {"paused_entries": False, "flatten_locked": False}, "history": []},
            }
        account = ledger.get_account(ACCOUNT_ID)
        history = ledger.list_controls(limit=100, account_id=ACCOUNT_ID)
    return {
        "status": "success",
        "data": {
            "controls": {
                "paused_entries": bool((account or {}).get("paused_entries")),
                "flatten_locked": bool((account or {}).get("flatten_locked")),
                "daily_lock_date": (account or {}).get("daily_lock_date"),
            },
            "history": [
                {**h, "at": _iso_from_epoch(h.get("at"))} for h in history
            ],
        },
    }


def _write_control(control: str, value: bool, req: ControlRequest) -> Dict[str, Any]:
    operator = req.operator.strip()
    reason = req.reason.strip()
    if not operator or not reason:
        raise HTTPException(status_code=422, detail="operator and reason are required")
    path = _db_path()
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="experiment ledger is not initialized")
    ledger = ExperimentLedger(path)
    try:
        account = ledger.get_account(ACCOUNT_ID)
        if account is None:
            raise HTTPException(status_code=404, detail="experiment account is not initialized")
        if account["mode"] == "validation":
            raise HTTPException(status_code=409, detail="Data validation cannot enable entries")
        ledger.set_control(
            control,
            bool(value),
            operator,
            reason,
            now=_now_ist(),
            account_id=ACCOUNT_ID,
        )
        updated = ledger.get_account(ACCOUNT_ID)
        history = ledger.list_controls(limit=100, account_id=ACCOUNT_ID)
    finally:
        ledger.close()
    return {
        "status": "success",
        "data": {
            "controls": {
                "paused_entries": bool((updated or {}).get("paused_entries")),
                "flatten_locked": bool((updated or {}).get("flatten_locked")),
                "daily_lock_date": (updated or {}).get("daily_lock_date"),
            },
            "account": _account_payload(updated),
            "history": [
                {**h, "at": _iso_from_epoch(h.get("at"))} for h in history
            ],
        },
    }


@router.post("/controls/pause-entries")
def set_pause_entries(
    req: PauseEntriesRequest,
    auth: bool = Depends(verify_api_key),
) -> Dict[str, Any]:
    """Pause or resume new entries. Exits and protective monitoring continue."""
    return _write_control("pause_entries", req.paused, req)


@router.post("/controls/flatten-lock")
def set_flatten_lock(
    req: FlattenLockRequest,
    auth: bool = Depends(verify_api_key),
) -> Dict[str, Any]:
    """Flatten open positions and lock new entries (or clear the lock)."""
    return _write_control("flatten_locked", req.locked, req)
