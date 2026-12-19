"""Durable Stage 3 ledger for the paper-trading experiment (SQLite).

The ledger is deliberately separate from the manual paper desk and from the
app database.  It stores account state, decisions (including every rejection
and near miss), orders, fills, positions, equity snapshots and operator
control changes.  Fills, cash and positions are committed in one transaction.
Unique decision and fill keys make replay/duplicate event delivery idempotent.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from core.trader_core.calendar import IST

from .state import ExperimentStore, LeaseLostError

SCHEMA_VERSION = 3
ACCOUNT_ID = "paper-experiment"
DEFAULT_INITIAL_CAPITAL = 1_000_000.0


class LedgerError(RuntimeError):
    pass


class InsufficientFundsError(LedgerError):
    pass


class OrderStateError(LedgerError):
    pass


def _epoch(now: Optional[datetime] = None) -> float:
    if now is None:
        return time.time()
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    return now.timestamp()


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, IST).isoformat()


def _dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    return dict(row) if row is not None else None


def _decision_id(account_id: str, strategy_version: str, session_date: str, symbol: str, bar_start: str, action: str) -> str:
    raw = "|".join([account_id, strategy_version, session_date, symbol, bar_start, action])
    return "dec_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _fill_id(fill_key: str) -> str:
    return "fill_" + hashlib.sha1(fill_key.encode("utf-8")).hexdigest()[:20]


class ExperimentLedger:
    def __init__(self, db_path: str = "data/experiment/experiment.db", *, read_only: bool = False) -> None:
        self.db_path = db_path
        self.writer_allowed: Optional[Callable[[], bool]] = None
        self.read_only = bool(read_only)
        self._lock = threading.RLock()
        if self.read_only:
            if db_path != ":memory:" and not os.path.exists(db_path):
                raise FileNotFoundError(db_path)
            uri = "file:%s?mode=ro" % os.path.abspath(db_path) if db_path != ":memory:" else "file::memory:?mode=memory&cache=shared"
            self._conn = sqlite3.connect(uri, uri=True, timeout=15.0, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            return
        if db_path != ":memory:":
            directory = os.path.dirname(os.path.abspath(db_path))
            if directory:
                os.makedirs(directory, exist_ok=True)
        # Ensure Stage 1 tables and schema versions 1..2 exist first.
        base = ExperimentStore(db_path)
        base.close()
        self._conn = sqlite3.connect(db_path, timeout=15.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._initialize()

    def _initialize(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS experiment_account (
                    account_id TEXT PRIMARY KEY,
                    strategy_version TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'forward',
                    initial_capital REAL NOT NULL,
                    cash REAL NOT NULL,
                    reserved_cash REAL NOT NULL DEFAULT 0,
                    start_of_day_equity REAL NOT NULL,
                    peak_equity REAL NOT NULL,
                    realized_pnl REAL NOT NULL DEFAULT 0,
                    fees_paid REAL NOT NULL DEFAULT 0,
                    paused_entries INTEGER NOT NULL DEFAULT 0,
                    flatten_locked INTEGER NOT NULL DEFAULT 0,
                    daily_lock_date TEXT,
                    entries_today INTEGER NOT NULL DEFAULT 0,
                    unresolved_flag INTEGER NOT NULL DEFAULT 0,
                    unresolved_detail TEXT,
                    last_session_date TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS experiment_positions (
                    position_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    strategy_version TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    sector TEXT,
                    quantity INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    entry_at REAL NOT NULL,
                    session_date TEXT NOT NULL,
                    stop REAL NOT NULL,
                    target REAL NOT NULL,
                    initial_stop REAL NOT NULL,
                    initial_target REAL NOT NULL,
                    risk_per_share REAL NOT NULL,
                    status TEXT NOT NULL,
                    exit_price REAL,
                    exit_at REAL,
                    exit_reason TEXT,
                    realized_pnl REAL NOT NULL DEFAULT 0,
                    fees_paid REAL NOT NULL DEFAULT 0,
                    entry_decision_id TEXT,
                    exit_decision_id TEXT,
                    last_price REAL,
                    last_price_at REAL,
                    detail_json TEXT
                );

                CREATE TABLE IF NOT EXISTS experiment_decisions (
                    decision_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    strategy_version TEXT NOT NULL,
                    session_date TEXT NOT NULL,
                    bar_start TEXT NOT NULL,
                    bar_end TEXT,
                    symbol TEXT NOT NULL,
                    sector TEXT,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT,
                    qualified INTEGER,
                    close REAL,
                    atr REAL,
                    spread_bps REAL,
                    indicators_json TEXT,
                    checks_json TEXT,
                    sizing_json TEXT,
                    detail_json TEXT,
                    created_at REAL NOT NULL,
                    UNIQUE(account_id, strategy_version, session_date, symbol, bar_start, action)
                );

                CREATE TABLE IF NOT EXISTS experiment_orders (
                    order_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    decision_id TEXT,
                    position_id TEXT,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    filled_quantity INTEGER NOT NULL DEFAULT 0,
                    cancelled_quantity INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    reason TEXT,
                    reference_price REAL,
                    reserved_cash REAL NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    expires_at REAL,
                    avg_fill_price REAL,
                    detail_json TEXT
                );
                CREATE INDEX IF NOT EXISTS experiment_scan_times
                    ON experiment_decisions(account_id, action, created_at DESC, decision_id);
                CREATE INDEX IF NOT EXISTS experiment_daily_scans
                    ON experiment_decisions(account_id, action, session_date);

                CREATE TABLE IF NOT EXISTS experiment_fills (
                    fill_id TEXT PRIMARY KEY,
                    fill_key TEXT NOT NULL UNIQUE,
                    order_id TEXT NOT NULL,
                    decision_id TEXT,
                    position_id TEXT,
                    account_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    price REAL NOT NULL,
                    fees REAL NOT NULL DEFAULT 0,
                    slippage_cost REAL NOT NULL DEFAULT 0,
                    quote_timestamp TEXT,
                    filled_at REAL NOT NULL,
                    detail_json TEXT
                );

                CREATE TABLE IF NOT EXISTS experiment_equity_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_id TEXT NOT NULL,
                    at REAL NOT NULL,
                    session_date TEXT,
                    cash REAL NOT NULL,
                    positions_value REAL NOT NULL,
                    equity REAL NOT NULL,
                    peak_equity REAL NOT NULL,
                    drawdown_pct REAL NOT NULL,
                    realized_pnl REAL NOT NULL,
                    unrealized_pnl REAL NOT NULL,
                    fees_paid REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS experiment_control_changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_id TEXT NOT NULL,
                    at REAL NOT NULL,
                    control TEXT NOT NULL,
                    value INTEGER NOT NULL,
                    operator TEXT NOT NULL,
                    reason TEXT
                );

                CREATE TABLE IF NOT EXISTS experiment_parameters (
                    account_id TEXT NOT NULL,
                    strategy_version TEXT NOT NULL,
                    parameters_json TEXT NOT NULL,
                    costs_json TEXT NOT NULL,
                    recorded_at REAL NOT NULL,
                    PRIMARY KEY(account_id, strategy_version)
                );

                CREATE TABLE IF NOT EXISTS experiment_universe (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_id TEXT NOT NULL,
                    as_of TEXT,
                    symbols_json TEXT NOT NULL,
                    source TEXT,
                    recorded_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS experiment_feed (
                    account_id TEXT NOT NULL, symbol TEXT NOT NULL, at REAL NOT NULL,
                    PRIMARY KEY(account_id, symbol)
                );
                CREATE TABLE IF NOT EXISTS experiment_benchmark (
                    account_id TEXT NOT NULL, session_date TEXT NOT NULL,
                    opening REAL NOT NULL, closing REAL NOT NULL,
                    PRIMARY KEY(account_id, session_date)
                );
                CREATE TABLE IF NOT EXISTS experiment_coverage (
                    account_id TEXT NOT NULL, session_date TEXT NOT NULL, bucket TEXT NOT NULL,
                    symbol TEXT NOT NULL, samples INTEGER NOT NULL, instrument_key TEXT NOT NULL,
                    PRIMARY KEY(account_id, session_date, bucket, symbol)
                );
                """
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO experiment_schema_version(version, applied_at) VALUES (?, ?)",
                (SCHEMA_VERSION, time.time()),
            )
            self._conn.commit()

    def initialized(self) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='experiment_account'"
        ).fetchone() is not None

    def review(self, account_id=ACCOUNT_ID):
        from .review import session_review
        with self._lock:
            account = self.get_account(account_id)
            return session_review(self._conn, account_id, account["mode"]) if account else None

    def record_benchmark(self, day, opening, closing, account_id=ACCOUNT_ID):
        with self._transaction() as conn:
            conn.execute("INSERT OR IGNORE INTO experiment_benchmark VALUES (?, ?, ?, ?)",
                         (account_id, day, opening, closing))

    def record_coverage(self, day, bucket, counts, keys, account_id=ACCOUNT_ID):
        with self._transaction() as conn:
            conn.executemany(
                """INSERT INTO experiment_coverage VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(account_id, session_date, bucket, symbol)
                   DO UPDATE SET samples=samples+excluded.samples""",
                [(account_id, day, bucket, symbol, counts.get(symbol, 0), key)
                 for symbol, key in keys.items()],
            )

    def coverage(self, day, account_id=ACCOUNT_ID):
        if not self._conn.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_coverage'").fetchone():
            return {}
        return dict(self._conn.execute(
            """SELECT bucket, SUM(CASE WHEN samples > 0 THEN 1 ELSE 0 END)
               FROM experiment_coverage WHERE session_date=? AND account_id=? GROUP BY bucket""",
            (day, account_id),
        ))

    def benchmark_returns(self, account_id=ACCOUNT_ID):
        if not self._conn.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_benchmark'").fetchone():
            return {}
        return dict(self._conn.execute(
            "SELECT session_date, closing/opening FROM experiment_benchmark WHERE account_id=?",
            (account_id,),
        ))

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                if self.writer_allowed and not self.writer_allowed():
                    raise LeaseLostError("worker no longer owns the ledger")
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # ------------------------------------------------------------------
    # Account / session lifecycle
    # ------------------------------------------------------------------
    def ensure_account(
        self,
        strategy_version: str,
        initial_capital: float = DEFAULT_INITIAL_CAPITAL,
        *,
        now: Optional[datetime] = None,
        mode: str = "forward",
        account_id: str = ACCOUNT_ID,
    ) -> Dict[str, Any]:
        ts = _epoch(now)
        with self._transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO experiment_account(
                    account_id, strategy_version, mode, initial_capital, cash,
                    reserved_cash, start_of_day_equity, peak_equity,
                    created_at, updated_at, last_session_date
                ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                """,
                (
                    account_id,
                    strategy_version,
                    mode,
                    float(initial_capital),
                    float(initial_capital),
                    float(initial_capital),
                    float(initial_capital),
                    ts,
                    ts,
                    datetime.fromtimestamp(ts, IST).date().isoformat(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
        assert row is not None
        if row["mode"] != mode or row["strategy_version"] != strategy_version:
            raise LedgerError("Use a separate ledger for another mode or strategy version")
        return self._row_account(row)

    @staticmethod
    def _row_account(row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        data["paused_entries"] = bool(data["paused_entries"])
        data["flatten_locked"] = bool(data["flatten_locked"])
        data["unresolved_flag"] = bool(data["unresolved_flag"])
        return data

    def get_account(self, account_id: str = ACCOUNT_ID) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
        return self._row_account(row) if row else None

    def start_session(
        self,
        session_date: str,
        *,
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> Dict[str, Any]:
        """Reset daily counters/start equity once per session date.

        Returns account state plus an ``unresolved_positions`` list for open
        positions left over from an earlier session date.  Those block entries
        until reconciled/closed.
        """
        ts = _epoch(now)
        with self._transaction() as conn:
            acct = conn.execute(
                "SELECT * FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
            if acct is None:
                raise LedgerError("experiment account is not initialised")
            positions = conn.execute(
                "SELECT * FROM experiment_positions WHERE account_id = ? AND status = 'OPEN'",
                (account_id,),
            ).fetchall()
            stale = [dict(p) for p in positions if str(p["session_date"]) != session_date]
            positions_value = sum(
                float(p["quantity"]) * float(p["last_price"] or p["entry_price"]) for p in positions
            )
            equity = float(acct["cash"]) + positions_value
            if str(acct["last_session_date"] or "") != session_date:
                conn.execute(
                    """
                    UPDATE experiment_account
                    SET start_of_day_equity = ?, entries_today = 0,
                        last_session_date = ?, updated_at = ?
                    WHERE account_id = ?
                    """,
                    (equity, session_date, ts, account_id),
                )
            if stale:
                detail = ", ".join("%s x%s (%s)" % (p["symbol"], p["quantity"], p["session_date"]) for p in stale)
                conn.execute(
                    "UPDATE experiment_account SET unresolved_flag = 1, unresolved_detail = ?, updated_at = ? WHERE account_id = ?",
                    ("open positions from prior session: " + detail, ts, account_id),
                )
            row = conn.execute(
                "SELECT * FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
        result = self._row_account(row)
        result["unresolved_positions"] = stale
        return result

    def set_unresolved(self, flag: bool, detail: Optional[str], now: Optional[datetime] = None, account_id: str = ACCOUNT_ID) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE experiment_account SET unresolved_flag = ?, unresolved_detail = ?, updated_at = ? WHERE account_id = ?",
                (1 if flag else 0, detail, _epoch(now), account_id),
            )

    def set_control(
        self,
        control: str,
        value: bool,
        operator: str,
        reason: str = "",
        *,
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> Dict[str, Any]:
        column = {"pause_entries": "paused_entries", "flatten_locked": "flatten_locked"}.get(control)
        if not column:
            raise ValueError("unknown control")
        ts = _epoch(now)
        with self._transaction() as conn:
            conn.execute(
                "UPDATE experiment_account SET %s = ?, updated_at = ? WHERE account_id = ?" % column,
                (1 if value else 0, ts, account_id),
            )
            conn.execute(
                "INSERT INTO experiment_control_changes(account_id, at, control, value, operator, reason) VALUES (?, ?, ?, ?, ?, ?)",
                (account_id, ts, control, 1 if value else 0, str(operator or "unknown"), str(reason or "")),
            )
        account = self.get_account(account_id)
        assert account is not None
        return account

    def set_daily_lock(self, session_date: Optional[str], now: Optional[datetime] = None, account_id: str = ACCOUNT_ID) -> None:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE experiment_account SET daily_lock_date = ?, updated_at = ? WHERE account_id = ?",
                (session_date, _epoch(now), account_id),
            )

    def increment_entries_today(self, now: Optional[datetime] = None, account_id: str = ACCOUNT_ID) -> int:
        with self._transaction() as conn:
            conn.execute(
                "UPDATE experiment_account SET entries_today = entries_today + 1, updated_at = ? WHERE account_id = ?",
                (_epoch(now), account_id),
            )
            row = conn.execute(
                "SELECT entries_today FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
        return int(row["entries_today"]) if row else 0

    # ------------------------------------------------------------------
    # Decisions (append-only, idempotent per account/version/symbol/bar/action)
    # ------------------------------------------------------------------
    def record_decision(
        self,
        *,
        strategy_version: str,
        session_date: str,
        bar_start: str,
        symbol: str,
        action: str,
        status: str,
        bar_end: Optional[str] = None,
        sector: Optional[str] = None,
        reason: str = "",
        qualified: Optional[bool] = None,
        close: Optional[float] = None,
        atr: Optional[float] = None,
        spread_bps: Optional[float] = None,
        indicators: Optional[Dict[str, Any]] = None,
        checks: Optional[Dict[str, Any]] = None,
        sizing: Optional[Dict[str, Any]] = None,
        detail: Optional[Dict[str, Any]] = None,
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> Tuple[str, bool]:
        ts = _epoch(now)
        decision_id = _decision_id(account_id, strategy_version, session_date, symbol, bar_start, action)
        with self._transaction() as conn:
            existing = conn.execute(
                """
                SELECT decision_id FROM experiment_decisions
                WHERE account_id = ? AND strategy_version = ? AND session_date = ?
                  AND symbol = ? AND bar_start = ? AND action = ?
                """,
                (account_id, strategy_version, session_date, symbol, bar_start, action),
            ).fetchone()
            if existing:
                return str(existing["decision_id"]), False
            conn.execute(
                """
                INSERT INTO experiment_decisions(
                    decision_id, account_id, strategy_version, session_date,
                    bar_start, bar_end, symbol, sector, action, status, reason,
                    qualified, close, atr, spread_bps, indicators_json,
                    checks_json, sizing_json, detail_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    decision_id, account_id, strategy_version, str(session_date),
                    str(bar_start), bar_end, str(symbol).upper(), sector, str(action).upper(),
                    str(status), reason, None if qualified is None else (1 if qualified else 0),
                    close, atr, spread_bps,
                    json.dumps(indicators or {}, sort_keys=True),
                    json.dumps(checks or {}, sort_keys=True),
                    json.dumps(sizing or {}, sort_keys=True),
                    json.dumps(detail or {}, sort_keys=True),
                    ts,
                ),
            )
        return decision_id, True

    def decision_exists(
        self,
        *,
        strategy_version: str,
        session_date: str,
        bar_start: str,
        symbol: str,
        action: str,
        account_id: str = ACCOUNT_ID,
    ) -> bool:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT 1 FROM experiment_decisions
                WHERE account_id = ? AND strategy_version = ? AND session_date = ?
                  AND symbol = ? AND bar_start = ? AND action = ?
                """,
                (account_id, strategy_version, session_date, symbol, bar_start, action),
            ).fetchone()
        return row is not None

    # ------------------------------------------------------------------
    # Orders / fills / positions
    # ------------------------------------------------------------------
    def create_order(
        self,
        *,
        symbol: str,
        side: str,
        quantity: int,
        reference_price: float,
        decision_id: Optional[str] = None,
        position_id: Optional[str] = None,
        order_id: Optional[str] = None,
        expires_at: Optional[datetime] = None,
        reason: str = "",
        reserved_cash: float = 0.0,
        detail: Optional[Dict[str, Any]] = None,
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> Dict[str, Any]:
        ts = _epoch(now)
        qty = int(quantity)
        if qty <= 0:
            raise OrderStateError("order quantity must be positive")
        oid = order_id or "ord_" + hashlib.sha1(
            "|".join([str(decision_id), str(symbol), str(side), str(qty), str(ts)]).encode()
        ).hexdigest()[:20]
        with self._transaction() as conn:
            conn.execute(
                """
                INSERT INTO experiment_orders(
                    order_id, account_id, decision_id, position_id, symbol, side,
                    quantity, status, reason, reference_price, reserved_cash,
                    created_at, expires_at, detail_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?, ?)
                """,
                (
                    oid, account_id, decision_id, position_id, str(symbol).upper(), str(side).upper(),
                    qty, reason, float(reference_price), float(max(0.0, reserved_cash)),
                    ts, _epoch(expires_at) if expires_at else None, json.dumps(detail or {}, sort_keys=True),
                ),
            )
            if reserved_cash > 0:
                conn.execute(
                    "UPDATE experiment_account SET reserved_cash = reserved_cash + ?, updated_at = ? WHERE account_id = ?",
                    (float(reserved_cash), ts, account_id),
                )
            row = conn.execute("SELECT * FROM experiment_orders WHERE order_id = ?", (oid,)).fetchone()
        return self._row_order(row)

    @staticmethod
    def _row_order(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        data = dict(row)
        try:
            data["detail"] = json.loads(data.get("detail_json") or "{}")
        except ValueError:
            data["detail"] = {}
        return data

    def get_order(self, order_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM experiment_orders WHERE order_id = ?", (order_id,)).fetchone()
        return self._row_order(row)

    def cancel_order(
        self,
        order_id: str,
        *,
        reason: str = "cancelled",
        status: str = "CANCELLED",
        now: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        ts = _epoch(now)
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM experiment_orders WHERE order_id = ?", (order_id,)).fetchone()
            if row is None:
                return None
            if row["status"] not in ("PENDING", "PARTIAL"):
                return self._row_order(row)
            remaining = int(row["quantity"]) - int(row["filled_quantity"])
            conn.execute(
                """
                UPDATE experiment_orders
                SET status = ?, cancelled_quantity = ?, reason = ?, reserved_cash = 0
                WHERE order_id = ?
                """,
                (status, remaining, reason, order_id),
            )
            reserve = float(row["reserved_cash"] or 0)
            if reserve:
                conn.execute(
                    "UPDATE experiment_account SET reserved_cash = MAX(0, reserved_cash - ?), updated_at = ? WHERE account_id = ?",
                    (reserve, ts, row["account_id"]),
                )
            updated = conn.execute("SELECT * FROM experiment_orders WHERE order_id = ?", (order_id,)).fetchone()
        return self._row_order(updated)

    def record_fill(
        self,
        order_id: str,
        *,
        quantity: int,
        price: float,
        fees: float = 0.0,
        slippage_cost: float = 0.0,
        quote_timestamp: Optional[str] = None,
        filled_at: Optional[datetime] = None,
        position_id: Optional[str] = None,
        position_spec: Optional[Dict[str, Any]] = None,
        detail: Optional[Dict[str, Any]] = None,
        fill_key: Optional[str] = None,
        account_id: str = ACCOUNT_ID,
    ) -> Tuple[Dict[str, Any], bool]:
        """Atomically apply a fill to orders, fills, cash and positions.

        Returns ``(fill, created)``.  A duplicate ``fill_key`` returns the
        existing fill without touching cash or positions.
        """
        qty = int(quantity)
        if qty <= 0:
            raise OrderStateError("fill quantity must be positive")
        px = float(price)
        if px <= 0:
            raise OrderStateError("fill price must be positive")
        ts = _epoch(filled_at)
        key = fill_key or "|".join(
            [order_id, str(quote_timestamp or ""), str(qty), ("%.6f" % px)]
        )
        fid = _fill_id(key)
        with self._transaction() as conn:
            existing = conn.execute("SELECT * FROM experiment_fills WHERE fill_key = ?", (key,)).fetchone()
            if existing is not None:
                return dict(existing), False
            order = conn.execute("SELECT * FROM experiment_orders WHERE order_id = ?", (order_id,)).fetchone()
            if order is None or order["account_id"] != account_id:
                raise OrderStateError("order not found")
            if order["status"] not in ("PENDING", "PARTIAL"):
                raise OrderStateError("order is not open for fills")
            remaining_before = int(order["quantity"]) - int(order["filled_quantity"])
            if qty > remaining_before:
                raise OrderStateError("fill quantity exceeds order remainder")
            account = conn.execute(
                "SELECT * FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
            if account is None:
                raise LedgerError("account not found")
            side = str(order["side"]).upper()
            symbol = str(order["symbol"]).upper()
            decision_id = order["decision_id"]
            release = float(order["reserved_cash"] or 0) * (qty / float(remaining_before))
            new_filled = int(order["filled_quantity"]) + qty
            old_avg = float(order["avg_fill_price"] or 0.0)
            new_avg = ((old_avg * int(order["filled_quantity"])) + px * qty) / new_filled
            new_status = "FILLED" if new_filled >= int(order["quantity"]) else "PARTIAL"
            conn.execute(
                """
                UPDATE experiment_orders
                SET filled_quantity = ?, status = ?, avg_fill_price = ?,
                    reserved_cash = MAX(0, reserved_cash - ?)
                WHERE order_id = ?
                """,
                (new_filled, new_status, new_avg, release, order_id),
            )
            if release:
                conn.execute(
                    "UPDATE experiment_account SET reserved_cash = MAX(0, reserved_cash - ?), updated_at = ? WHERE account_id = ?",
                    (release, ts, account_id),
                )

            pos_id = position_id or order["position_id"]
            realized_delta = 0.0
            pos_id_out = pos_id
            if side == "BUY":
                cost = px * qty + float(fees)
                other_reserved = max(0.0, float(account["reserved_cash"] or 0.0) - release)
                if float(account["cash"]) - other_reserved + 1e-9 < cost:
                    raise InsufficientFundsError("insufficient cash for fill")
                conn.execute(
                    """
                    UPDATE experiment_account
                    SET cash = cash - ?, fees_paid = fees_paid + ?, updated_at = ?
                    WHERE account_id = ?
                    """,
                    (cost, float(fees), ts, account_id),
                )
                pos = (
                    conn.execute("SELECT * FROM experiment_positions WHERE position_id = ?", (pos_id,)).fetchone()
                    if pos_id
                    else None
                )
                if pos is None:
                    spec = position_spec or {}
                    pos_id_out = pos_id or ("pos_" + hashlib.sha1(
                        (str(decision_id) + "|" + symbol).encode()
                    ).hexdigest()[:20])
                    entry = px
                    stop = float(spec.get("stop", entry - float(spec.get("risk_per_share", 0.0))))
                    target = float(spec.get("target", entry + 2 * float(spec.get("risk_per_share", 0.0))))
                    conn.execute(
                        """
                        INSERT INTO experiment_positions(
                            position_id, account_id, strategy_version, symbol, sector,
                            quantity, entry_price, entry_at, session_date, stop, target,
                            initial_stop, initial_target, risk_per_share, status,
                            fees_paid, entry_decision_id, last_price, last_price_at, detail_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?)
                        """,
                        (
                            pos_id_out, account_id, str(spec.get("strategy_version") or account["strategy_version"]),
                            symbol, spec.get("sector"), qty, entry, ts,
                            str(spec.get("session_date") or datetime.fromtimestamp(ts, IST).date().isoformat()),
                            stop, target, stop, target, float(spec.get("risk_per_share", 0.0)),
                            float(fees), decision_id, px, ts, json.dumps(spec.get("detail") or {}, sort_keys=True),
                        ),
                    )
                    if not order["position_id"]:
                        conn.execute(
                            "UPDATE experiment_orders SET position_id = ? WHERE order_id = ?",
                            (pos_id_out, order_id),
                        )
                else:
                    old_qty = int(pos["quantity"])
                    new_qty = old_qty + qty
                    new_entry = ((float(pos["entry_price"]) * old_qty) + px * qty) / new_qty
                    risk = float(pos["risk_per_share"])
                    conn.execute(
                        """
                        UPDATE experiment_positions
                        SET quantity = ?, entry_price = ?, stop = ?, target = ?,
                            fees_paid = fees_paid + ?, last_price = ?, last_price_at = ?
                        WHERE position_id = ?
                        """,
                        (
                            new_qty, new_entry, new_entry - risk, new_entry + 2 * risk,
                            float(fees), px, ts, pos_id_out,
                        ),
                    )
                    pos_id_out = str(pos["position_id"])
            elif side == "SELL":
                if not pos_id:
                    raise OrderStateError("sell fill requires a position id")
                pos = conn.execute(
                    "SELECT * FROM experiment_positions WHERE position_id = ?", (pos_id,)
                ).fetchone()
                if pos is None or pos["status"] != "OPEN":
                    raise OrderStateError("position is not open")
                pos_qty = int(pos["quantity"])
                if qty > pos_qty:
                    raise OrderStateError("sell quantity exceeds position quantity")
                proceeds = px * qty - float(fees)
                conn.execute(
                    """
                    UPDATE experiment_account
                    SET cash = cash + ?, fees_paid = fees_paid + ?, updated_at = ?
                    WHERE account_id = ?
                    """,
                    (proceeds, float(fees), ts, account_id),
                )
                old_fees = float(pos["fees_paid"] or 0.0)
                entry_fee_share = old_fees * (qty / float(pos_qty))
                gross = (px - float(pos["entry_price"])) * qty
                net = gross - entry_fee_share - float(fees)
                realized_delta = net
                new_qty = pos_qty - qty
                if new_qty == 0:
                    conn.execute(
                        """
                        UPDATE experiment_positions
                        SET quantity = 0, status = 'CLOSED', exit_price = ?, exit_at = ?,
                            exit_reason = ?, realized_pnl = realized_pnl + ?, fees_paid = 0,
                            exit_decision_id = ?, last_price = ?, last_price_at = ?
                        WHERE position_id = ?
                        """,
                        (
                            new_avg, ts, str((detail or {}).get("exit_reason") or (position_spec or {}).get("exit_reason") or "EXIT"),
                            net, (detail or {}).get("decision_id") or decision_id, px, ts, pos_id,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE experiment_positions
                        SET quantity = ?, realized_pnl = realized_pnl + ?,
                            fees_paid = ?, last_price = ?, last_price_at = ?
                        WHERE position_id = ?
                        """,
                        (new_qty, net, old_fees - entry_fee_share, px, ts, pos_id),
                    )
                if realized_delta:
                    conn.execute(
                        "UPDATE experiment_account SET realized_pnl = realized_pnl + ?, updated_at = ? WHERE account_id = ?",
                        (realized_delta, ts, account_id),
                    )
            else:
                raise OrderStateError("unknown order side")

            conn.execute(
                """
                INSERT INTO experiment_fills(
                    fill_id, fill_key, order_id, decision_id, position_id, account_id,
                    symbol, side, quantity, price, fees, slippage_cost,
                    quote_timestamp, filled_at, detail_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fid, key, order_id, decision_id, pos_id_out, account_id,
                    symbol, side, qty, px, float(fees), float(slippage_cost),
                    quote_timestamp, ts, json.dumps({**(detail or {}), "realized_pnl": realized_delta}, sort_keys=True),
                ),
            )
            fill = conn.execute("SELECT * FROM experiment_fills WHERE fill_id = ?", (fid,)).fetchone()
        return dict(fill), True

    # ------------------------------------------------------------------
    # Marks / equity
    # ------------------------------------------------------------------
    def mark_bids(self, bids: Dict[str, Tuple[float, float]], account_id: str = ACCOUNT_ID) -> None:
        with self._transaction() as conn:
            conn.executemany(
                """INSERT INTO experiment_feed(account_id, symbol, at) VALUES (?, ?, ?)
                   ON CONFLICT(account_id, symbol) DO UPDATE SET at=excluded.at""",
                [(account_id, symbol, at) for symbol, (_, at) in bids.items()],
            )
            conn.executemany(
                """UPDATE experiment_positions SET last_price=?, last_price_at=?
                   WHERE account_id=? AND symbol=? AND status='OPEN'""",
                [(bid, at, account_id, symbol) for symbol, (bid, at) in bids.items()],
            )

    def update_marks(self, marks: Dict[str, float], now: Optional[datetime] = None, account_id: str = ACCOUNT_ID) -> None:
        if not marks:
            return
        ts = _epoch(now)
        with self._transaction() as conn:
            for symbol, price in marks.items():
                if price is None or price <= 0:
                    continue
                conn.execute(
                    """
                    UPDATE experiment_positions
                    SET last_price = ?, last_price_at = ?
                    WHERE account_id = ? AND symbol = ? AND status = 'OPEN'
                    """,
                    (float(price), ts, account_id, str(symbol).upper()),
                )

    def portfolio_metrics(self, account_id: str = ACCOUNT_ID) -> Dict[str, Any]:
        with self._lock:
            account = self._conn.execute(
                "SELECT * FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
            positions = self._conn.execute(
                "SELECT * FROM experiment_positions WHERE account_id = ? AND status = 'OPEN'",
                (account_id,),
            ).fetchall()
        if account is None:
            return {}
        cash = float(account["cash"])
        reserved = float(account["reserved_cash"])
        positions_value = 0.0
        unrealized = 0.0
        for p in positions:
            mark = float(p["last_price"] or p["entry_price"])
            positions_value += mark * int(p["quantity"])
            unrealized += (mark - float(p["entry_price"])) * int(p["quantity"])
        equity = cash + positions_value
        start_equity = float(account["start_of_day_equity"])
        daily_pnl_net = equity - start_equity
        return {
            "account_id": account_id,
            "cash": cash,
            "reserved_cash": reserved,
            "positions_value": positions_value,
            "equity": equity,
            "start_of_day_equity": start_equity,
            "realized_pnl": float(account["realized_pnl"]),
            "unrealized_pnl": unrealized - sum(
                float(p["fees_paid"] or 0.0) for p in positions
            ),
            "gross_unrealized_pnl": unrealized,
            "fees_paid": float(account["fees_paid"]),
            "daily_pnl": daily_pnl_net,
            "daily_pnl_pct": (daily_pnl_net / start_equity * 100.0) if start_equity else 0.0,
            "drawdown_pct": (((equity - float(account["peak_equity"])) / float(account["peak_equity"])) * 100.0)
            if float(account["peak_equity"]) > 0
            else 0.0,
            "open_positions": len(positions),
        }

    def snapshot_equity(
        self,
        *,
        session_date: Optional[str] = None,
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> Dict[str, Any]:
        ts = _epoch(now)
        metrics = self.portfolio_metrics(account_id)
        equity = float(metrics.get("equity", 0.0))
        with self._transaction() as conn:
            acct = conn.execute(
                "SELECT peak_equity FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
            peak = max(float(acct["peak_equity"]), equity) if acct else equity
            drawdown = ((equity - peak) / peak * 100.0) if peak > 0 else 0.0
            conn.execute(
                "UPDATE experiment_account SET peak_equity = ?, updated_at = ? WHERE account_id = ?",
                (peak, ts, account_id),
            )
            cursor = conn.execute(
                """
                INSERT INTO experiment_equity_snapshots(
                    account_id, at, session_date, cash, positions_value, equity,
                    peak_equity, drawdown_pct, realized_pnl, unrealized_pnl, fees_paid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account_id, ts, session_date or datetime.fromtimestamp(ts, IST).date().isoformat(),
                    float(metrics.get("cash", 0.0)), float(metrics.get("positions_value", 0.0)),
                    equity, peak, drawdown, float(metrics.get("realized_pnl", 0.0)),
                    float(metrics.get("unrealized_pnl", 0.0)), float(metrics.get("fees_paid", 0.0)),
                ),
            )
            row_id = int(cursor.lastrowid)
            row = conn.execute("SELECT * FROM experiment_equity_snapshots WHERE id = ?", (row_id,)).fetchone()
        return dict(row)

    def list_positions(self, status: Optional[str] = None, account_id: str = ACCOUNT_ID) -> List[Dict[str, Any]]:
        query = "SELECT * FROM experiment_positions WHERE account_id = ?"
        params: List[Any] = [account_id]
        if status:
            query += " AND status = ?"
            params.append(status.upper())
        query += " ORDER BY entry_at DESC"
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item.pop("detail_json") or "{}")
            except ValueError:
                item["detail"] = {}
            result.append(item)
        return result

    def order_slippage(self, order_id):
        with self._lock:
            return self._conn.execute(
                "SELECT COALESCE(SUM(slippage_cost), 0) FROM experiment_fills WHERE order_id=?",
                (order_id,),
            ).fetchone()[0]

    def export_rows(self, dataset, day=None, account_id=ACCOUNT_ID):
        """Iterate one journal on a dedicated read-only export connection."""
        if not self.read_only:
            raise LedgerError("Exports require a read-only ledger")
        table, stamp, by_session = {
            "trades": ("fills", "filled_at", False),
            "orders": ("orders", "created_at", False),
            "controls": ("control_changes", "at", False),
            "decisions": ("decisions", "created_at", True),
            "positions": ("positions", "entry_at", True),
            "equity": ("equity_snapshots", "at", True),
        }[dataset]
        if not self._conn.in_transaction:
            self._conn.execute("BEGIN")
        sql = f"SELECT * FROM experiment_{table} WHERE account_id=?"
        args = [account_id]
        if day and by_session:
            sql += " AND session_date=?"
            args.append(day.date().isoformat())
        elif day:
            sql += f" AND {stamp}>=? AND {stamp}<?"
            args.extend([day.timestamp(), day.timestamp() + 86400])  # IST
        direction = "ASC" if dataset == "equity" else "DESC"
        for row in self._conn.execute(sql + f" ORDER BY {stamp} {direction}, rowid", args):
            item = dict(row)
            for key in ("detail", "checks", "indicators", "sizing"):
                if key + "_json" in item:
                    item[key] = json.loads(item.pop(key + "_json") or "{}")
            if item.get("qualified") is not None:
                item["qualified"] = bool(item["qualified"])
            yield item

    def list_orders(self, limit: int = 200, account_id: str = ACCOUNT_ID) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM experiment_orders WHERE account_id = ? ORDER BY created_at DESC LIMIT ?",
                (account_id, max(1, int(limit))),
            ).fetchall()
        return [self._row_order(r) for r in rows]  # type: ignore[misc]

    def list_fills(self, limit: int = 200, account_id: str = ACCOUNT_ID) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM experiment_fills WHERE account_id = ? ORDER BY filled_at DESC LIMIT ?",
                (account_id, max(1, int(limit))),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item.pop("detail_json") or "{}")
            except ValueError:
                item["detail"] = {}
            result.append(item)
        return result

    def list_decisions(
        self,
        limit: int = 200,
        *,
        session_date: Optional[str] = None,
        symbol: Optional[str] = None,
        status: Optional[str] = None,
        action: Optional[str] = None,
        account_id: str = ACCOUNT_ID,
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM experiment_decisions WHERE account_id = ?"
        params: List[Any] = [account_id]
        if session_date:
            query += " AND session_date = ?"
            params.append(session_date)
        if action:
            query += " AND action = ?"
            params.append(action)
        if symbol:
            query += " AND symbol = ?"
            params.append(symbol.upper())
        if status:
            query += " AND status = ?"
            params.append(status.upper())
        query += " ORDER BY created_at DESC, decision_id LIMIT ?"
        params.append(max(1, int(limit)))
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["qualified"] = None if item["qualified"] is None else bool(item["qualified"])
            for field in ("indicators", "checks", "sizing", "detail"):
                try:
                    item[field] = json.loads(item.pop(field + "_json") or "{}")
                except ValueError:
                    item[field] = {}
            result.append(item)
        return result

    def list_controls(self, limit: int = 100, account_id: str = ACCOUNT_ID) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM experiment_control_changes WHERE account_id = ? ORDER BY at DESC LIMIT ?",
                (account_id, max(1, int(limit))),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_equity_snapshots(self, limit: int = 500, account_id: str = ACCOUNT_ID) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM experiment_equity_snapshots WHERE account_id = ? ORDER BY at DESC LIMIT ?",
                (account_id, max(1, int(limit))),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def entry_symbols_for_day(self, session_date: str, account_id: str = ACCOUNT_ID) -> List[str]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT DISTINCT symbol FROM experiment_decisions
                WHERE account_id = ? AND session_date = ? AND action = 'ENTRY'
                  AND status IN ('ORDER_PLACED', 'FILLED')
                """,
                (account_id, str(session_date)),
            ).fetchall()
        return [str(r["symbol"]) for r in rows]

    def update_peak(self, equity: float, now: Optional[datetime] = None, account_id: str = ACCOUNT_ID) -> float:
        ts = _epoch(now)
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT peak_equity FROM experiment_account WHERE account_id = ?", (account_id,)
            ).fetchone()
            if row is None:
                return float(equity)
            peak = max(float(row["peak_equity"]), float(equity))
            if peak != float(row["peak_equity"]):
                conn.execute(
                    "UPDATE experiment_account SET peak_equity = ?, updated_at = ? WHERE account_id = ?",
                    (peak, ts, account_id),
                )
        return peak

    # ------------------------------------------------------------------
    # Versioned parameters and dated universe
    # ------------------------------------------------------------------
    def record_parameters(
        self,
        strategy_version: str,
        parameters: Dict[str, Any],
        costs: Dict[str, Any],
        *,
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> None:
        if self.read_only:
            return
        ts = _epoch(now)
        with self._transaction() as conn:
            conn.execute(
                """
                INSERT INTO experiment_parameters(account_id, strategy_version, parameters_json, costs_json, recorded_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(account_id, strategy_version) DO NOTHING
                """,
                (
                    account_id, str(strategy_version),
                    json.dumps(parameters or {}, sort_keys=True),
                    json.dumps(costs or {}, sort_keys=True),
                    ts,
                ),
            )

            frozen = self.get_parameters(strategy_version, account_id)
            if frozen["parameters"] != parameters or frozen["costs"] != costs:
                raise LedgerError("Parameters or costs changed; start a new version and ledger")

    def get_parameters(self, strategy_version: Optional[str] = None, account_id: str = ACCOUNT_ID) -> Optional[Dict[str, Any]]:
        with self._lock:
            if strategy_version:
                row = self._conn.execute(
                    "SELECT * FROM experiment_parameters WHERE account_id = ? AND strategy_version = ?",
                    (account_id, strategy_version),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT * FROM experiment_parameters WHERE account_id = ? ORDER BY recorded_at DESC LIMIT 1",
                    (account_id,),
                ).fetchone()
        if row is None:
            return None
        item = dict(row)
        try:
            item["parameters"] = json.loads(item.pop("parameters_json") or "{}")
            item["costs"] = json.loads(item.pop("costs_json") or "{}")
        except ValueError:
            item["parameters"], item["costs"] = {}, {}
        return item

    def record_universe(
        self,
        symbols: Iterable[str],
        *,
        as_of: Optional[str] = None,
        source: str = "",
        now: Optional[datetime] = None,
        account_id: str = ACCOUNT_ID,
    ) -> int:
        if self.read_only:
            return 0
        ts = _epoch(now)
        clean = sorted({str(s).upper().replace(".NS", "").replace(".BO", "").strip() for s in symbols if str(s).strip()})
        with self._transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO experiment_universe(account_id, as_of, symbols_json, source, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (account_id, as_of, json.dumps(clean), source, ts),
            )
            return int(cursor.lastrowid)

    def latest_universe(self, account_id: str = ACCOUNT_ID) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM experiment_universe WHERE account_id = ? ORDER BY id DESC LIMIT 1",
                (account_id,),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        try:
            item["symbols"] = json.loads(item.pop("symbols_json") or "[]")
        except ValueError:
            item["symbols"] = []
        return item

    def latest_session_date(self, account_id: str = ACCOUNT_ID) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT MAX(session_date) AS d FROM (
                    SELECT session_date FROM experiment_equity_snapshots WHERE account_id = ?
                    UNION ALL
                    SELECT session_date FROM experiment_decisions WHERE account_id = ?
                    UNION ALL
                    SELECT session_date FROM experiment_positions WHERE account_id = ?
                )
                """,
                (account_id, account_id, account_id),
            ).fetchone()
        return str(row["d"]) if row and row["d"] else None

    def open_orders(self, side: Optional[str] = None, account_id: str = ACCOUNT_ID) -> List[Dict[str, Any]]:
        query = "SELECT * FROM experiment_orders WHERE account_id = ? AND status IN ('PENDING','PARTIAL')"
        params: List[Any] = [account_id]
        if side:
            query += " AND side = ?"
            params.append(side.upper())
        query += " ORDER BY created_at ASC"
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [self._row_order(r) for r in rows]  # type: ignore[misc]
