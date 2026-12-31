"""Paper trading database repository layer."""
import asyncio
import hashlib
import json
import logging
import math
from contextlib import asynccontextmanager
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, List, Optional, Dict, Tuple
from datetime import datetime, date, timedelta, timezone
from sqlalchemy import select, func, delete, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import AppStateRecord, PaperPortfolio, PaperOrder
from db.database import async_session_factory
from core.intraday.paper_trading import paper_money as _to_money, paper_notional, validate_paper_account
from core.state_store import (
    ExecutionSuspendedError, IdempotencyConflictError, PaperExecutionControl, PersistenceError,
    execution_control_statement, execution_lock_statement, _db_enabled,
)

logger = logging.getLogger("paper_trading_repo")

# Authoritative account boundaries. Virtual balances and histories MUST NOT be merged.
PAPER_ACCOUNT_IDS: Dict[str, str] = {
    "manual_desk": "Manual paper desk (PostgreSQL paper_orders + app_state_records; JSON derived cache)",
    "auto_trial": "Automated paper trial desk (PostgreSQL app_state_records)",
    "strategy_lab": "Strategy Lab paper sessions (strategy_lab paper store)",
    "experiment": "Experiment engine (core.experiment.ledger independent ledger)",
}

MANUAL_ACCOUNT_NAMESPACE = "paper_account"
MANUAL_ACCOUNT_KEY = "manual_desk"
MANUAL_STARTING_CAPITAL = 10_000_000.0
TRADE_RECEIPT_NAMESPACE = "paper_trade_receipt"

# Process-local async lock serializing balance checks + ledger commits per account
# within a single worker process; PostgreSQL row locking (FOR UPDATE) provides
# cross-process durability when backed by PostgreSQL.
_ACCOUNT_LOCKS: Dict[str, asyncio.Lock] = {}
_LEDGER_LOCK = asyncio.Lock()


def _get_account_lock(account_id: str) -> asyncio.Lock:
    lock = _ACCOUNT_LOCKS.get(account_id)
    if lock is None:
        lock = asyncio.Lock()
        _ACCOUNT_LOCKS[account_id] = lock
    return lock


def _utc_now_naive() -> datetime:
    """UTC timestamp compatible with naive DateTime SQLAlchemy columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def trade_fingerprint(parameters: dict) -> str:
    return json.dumps(parameters, sort_keys=True, separators=(",", ":"), allow_nan=False)


def trade_order_id(key: str) -> str:
    return hashlib.sha256(f"manual_desk:trade:{key}".encode()).hexdigest()


def _order_matches(
    existing: PaperOrder,
    *,
    symbol: str,
    side: str,
    qty: float,
    price: float,
    order_type: str,
) -> bool:
    return (
        str(existing.symbol).upper() == str(symbol).upper()
        and str(existing.side).upper() == str(side).upper()
        and str(existing.order_type).upper() == str(order_type).upper()
        and math.isclose(float(existing.quantity), float(qty), rel_tol=0.0, abs_tol=1e-9)
        and math.isclose(float(existing.price), float(price), rel_tol=0.0, abs_tol=1e-9)
    )


_CLOSED_TRADES_SQL = """
WITH RECURSIVE ranked AS (
    SELECT id, symbol, UPPER(side) AS side, quantity, price,
           COALESCE(fees, 0.0) AS fees, CAST(filled_at AS TEXT) AS filled_at,
           CAST(ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY filled_at, id) AS INTEGER) AS rn
    FROM paper_orders
    WHERE UPPER(side) IN ('BUY', 'SELL')
),
sim AS (
    SELECT
        id, symbol, rn, side, quantity, price, fees, filled_at,
        CAST(0.0 AS DOUBLE PRECISION) AS prev_qty,
        CAST(0.0 AS DOUBLE PRECISION) AS prev_avg_price,
        CAST(0.0 AS DOUBLE PRECISION) AS prev_fee_pool,
        CAST(NULL AS TEXT) AS prev_buy_at,
        CAST(CASE WHEN side = 'BUY' THEN quantity ELSE 0.0 END AS DOUBLE PRECISION) AS hold_qty,
        CAST(CASE WHEN side = 'BUY' THEN price ELSE 0.0 END AS DOUBLE PRECISION) AS avg_price,
        CAST(CASE WHEN side = 'BUY' THEN fees ELSE 0.0 END AS DOUBLE PRECISION) AS fee_pool,
        CAST(CASE WHEN side = 'BUY' THEN filled_at ELSE NULL END AS TEXT) AS buy_at
    FROM ranked
    WHERE rn = 1
    UNION ALL
    SELECT
        r.id, r.symbol, r.rn, r.side, r.quantity, r.price, r.fees, r.filled_at,
        s.hold_qty, s.avg_price, s.fee_pool, s.buy_at,
        CAST(
            CASE
                WHEN r.side = 'BUY' THEN s.hold_qty + r.quantity
                WHEN r.side = 'SELL' AND r.quantity + 1e-9 < s.hold_qty THEN s.hold_qty - r.quantity
                ELSE 0.0
            END AS DOUBLE PRECISION
        ) AS hold_qty,
        CAST(
            CASE
                WHEN r.side = 'BUY' AND s.hold_qty <= 1e-9 THEN r.price
                WHEN r.side = 'BUY' THEN
                    (s.avg_price * s.hold_qty + r.price * r.quantity) / (s.hold_qty + r.quantity)
                WHEN r.side = 'SELL' AND r.quantity + 1e-9 < s.hold_qty THEN s.avg_price
                WHEN r.side = 'SELL' AND s.hold_qty > 1e-9 THEN 0.0
                ELSE s.avg_price
            END AS DOUBLE PRECISION
        ) AS avg_price,
        CAST(
            CASE
                WHEN r.side = 'BUY' THEN s.fee_pool + r.fees
                WHEN r.side = 'SELL' AND s.hold_qty > 1e-9 AND r.quantity + 1e-9 < s.hold_qty
                    THEN s.fee_pool - s.fee_pool * r.quantity / s.hold_qty
                WHEN r.side = 'SELL' AND s.hold_qty > 1e-9 THEN 0.0
                ELSE s.fee_pool
            END AS DOUBLE PRECISION
        ) AS fee_pool,
        CAST(
            CASE
                WHEN r.side = 'BUY' AND s.hold_qty <= 1e-9 THEN r.filled_at
                WHEN r.side = 'BUY' THEN s.buy_at
                WHEN r.side = 'SELL' AND r.quantity + 1e-9 < s.hold_qty THEN s.buy_at
                ELSE NULL
            END AS TEXT
        ) AS buy_at
    FROM sim s
    JOIN ranked r ON r.symbol = s.symbol AND r.rn = s.rn + 1
)
SELECT
    symbol,
    CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END AS trade_qty,
    prev_avg_price AS entry_price,
    price AS exit_price,
    (price - prev_avg_price) * (CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END) AS gross_pnl,
    prev_fee_pool * (CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END) / NULLIF(prev_qty, 0)
        + CASE WHEN quantity > 0
            THEN fees * (CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END) / quantity
            ELSE 0.0 END AS total_fees,
    (price - prev_avg_price) * (CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END)
        - (prev_fee_pool * (CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END) / NULLIF(prev_qty, 0)
           + CASE WHEN quantity > 0
               THEN fees * (CASE WHEN quantity < prev_qty THEN quantity ELSE prev_qty END) / quantity
               ELSE 0.0 END) AS realized_pnl,
    prev_buy_at AS entry_at,
    filled_at AS exit_at,
    receipt.payload_json -> 'position' AS settled_position
FROM sim
LEFT JOIN app_state_records AS receipt ON receipt.namespace = 'paper_trade_receipt' AND receipt.key = sim.id
WHERE side = 'SELL' AND (prev_qty > 1e-9 OR receipt.id IS NOT NULL)
ORDER BY exit_at, symbol
"""


def _coerce_db_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value
    text_value = str(value).strip().replace("T", " ")
    if "+" in text_value:
        text_value = text_value.split("+", 1)[0].strip()
    if text_value.endswith("Z"):
        text_value = text_value[:-1]
    if "." in text_value:
        head, tail = text_value.split(".", 1)
        text_value = f"{head}.{tail[:6]}"
    return datetime.fromisoformat(text_value)


class PaperTradingRepo:
    """Repository for paper trading database operations."""

    def __init__(self, session: AsyncSession = None, *, cache_path="data/paper_trading_portfolio.json"):
        self._session = session
        self._cache_path = cache_path
        self._controls = {}

    async def get_session(self) -> AsyncSession:
        if self._session:
            return self._session
        return async_session_factory()

    def _execution_control(self, account_id):
        if account_id not in self._controls:
            path = self._cache_path if account_id == MANUAL_ACCOUNT_KEY else f"{self._cache_path}.{account_id}"
            self._controls[account_id] = PaperExecutionControl(account_id, path)
        return self._controls[account_id]

    @asynccontextmanager
    async def _account_transaction(self, account_id, *, write=False, resume=False):
        control = self._execution_control(account_id)
        async with _get_account_lock(account_id):
            try:
                if not resume and control.locally_blocked:
                    await asyncio.to_thread(control.publish_local_block)
                if not _db_enabled(account_id):
                    raise PersistenceError("Paper execution requires PostgreSQL")
                async with await self.get_session() as session:
                    if not isinstance(session, AsyncSession):
                        yield session
                        if write:
                            await session.commit()
                        return
                    statement = execution_control_statement(account_id)
                    lock = execution_lock_statement(account_id)
                    await session.execute(lock)
                    record = await session.scalar(statement)
                    if not resume:
                        control.check(record)
                    session.info["paper_account_established"] = bool(
                        record is not None and record.payload_json.get("established")
                    )
                    if not write:
                        yield session
                        return
                    token = control.reserve(session, record)
                    await session.commit()
                    await session.execute(lock)
                    record = await session.scalar(statement)
                    control.check_reservation(record, token)
                    savepoint = await session.begin_nested()
                    try:
                        yield session
                    except ValueError:
                        # Expected validation errors do not trip the account.
                        await savepoint.rollback()
                        control.update_record(session, record, pending=None)
                        await session.commit()
                        raise
                    control.update_record(session, record, pending=None, established=True)
                    await session.commit()
            except (ValueError, ExecutionSuspendedError):
                raise
            except (Exception, asyncio.CancelledError) as exc:
                await asyncio.to_thread(control.suspend)
                if isinstance(exc, asyncio.CancelledError):
                    raise
                if isinstance(exc, PersistenceError):
                    raise
                raise PersistenceError(f"Paper execution suspended for {account_id} after a persistence failure") from exc

    @staticmethod
    def _store_account(session, record, account_id, payload, now):
        if record is None:
            session.add(AppStateRecord(
                namespace=MANUAL_ACCOUNT_NAMESPACE, key=account_id,
                payload_json=payload, updated_at=now,
            ))
        else:
            record.payload_json = payload
            record.updated_at = now

    async def _manual_payload(self, session, record):
        if record is None and isinstance(session, AsyncSession) and session.info.get("paper_account_established"):
            raise PersistenceError("Previously established manual paper account state is missing")
        payload = dict(record.payload_json) if record is not None else {}
        if "positions" not in payload and isinstance(session, AsyncSession):
            # Use an already migrated PostgreSQL snapshot, never the local JSON.
            result = await session.execute(select(AppStateRecord).filter_by(
                namespace="data_json", key="paper_trading_portfolio",
            ))
            migrated = result.scalar_one_or_none()
            if migrated is not None and migrated.payload_json.get("reset_generation", 0) == payload.get("reset_generation", 0):
                payload = {**migrated.payload_json, **payload}
        return payload

    async def _trade_receipt(self, session, order_id, fingerprint):
        result = await session.execute(select(AppStateRecord).filter_by(
            namespace=TRADE_RECEIPT_NAMESPACE, key=order_id,
        ))
        receipt = result.scalar_one_or_none()
        if receipt is None:
            return None
        if receipt.payload_json["fingerprint"] != fingerprint:
            raise IdempotencyConflictError("Idempotency key already used with different order parameters")
        return deepcopy(receipt.payload_json["position"])

    async def lookup_trade(self, order_id, fingerprint, *, account_id=MANUAL_ACCOUNT_KEY):
        async with self._account_transaction(account_id) as session:
            return await self._trade_receipt(session, order_id, fingerprint)

    async def load_manual_account(self, *, for_execution=False):
        if for_execution:
            async with self._account_transaction(MANUAL_ACCOUNT_KEY) as session:
                record = await self._load_account_state(session, MANUAL_ACCOUNT_KEY)
                payload = await self._manual_payload(session, record)
                await self._require_manual_positions(session, payload)
                return payload
        return await self.get_authoritative_account_state() or {}

    async def reconcile_manual_account(self):
        account_id = MANUAL_ACCOUNT_KEY
        control = self._execution_control(account_id)
        async with self._account_transaction(account_id, resume=True) as session:
            record = await self._load_account_state(session, account_id, for_update=True)
            payload = await self._manual_payload(session, record)
            await self._require_manual_positions(session, payload)
            await self._validate_manual_ledger(session, payload)
            state = await session.scalar(execution_control_statement(account_id))
            control.update_record(
                session, state, suspended=False, pending=None,
                established=record is not None,
            )
            await session.commit()
        control.clear_local_block()
        return payload

    async def _require_manual_positions(self, session, payload):
        if "positions" not in payload and isinstance(session, AsyncSession):
            order = await session.scalar(select(PaperOrder.id).where(
                func.upper(PaperOrder.side).in_(("BUY", "SELL")),
            ).limit(1))
            legacy_position = await session.scalar(select(PaperPortfolio.symbol).limit(1))
            if order is not None or legacy_position is not None:
                raise PersistenceError("Reconcile legacy manual positions into PostgreSQL before executing")

    @staticmethod
    def _open_quantities(positions):
        result = {}
        for pos in positions:
            if pos["status"] == "OPEN":
                symbol = pos["symbol"]
                result[symbol] = result.get(symbol, 0) + pos["quantity"]
        return result

    def _ledger_checkpoint(self, payload, cash, initial, now):
        return payload.get("ledger_checkpoint") or {
            "from": now.isoformat(), "cash": float(cash), "initial_capital": float(initial),
            "open_quantities": self._open_quantities(payload.get("positions", [])),
        }

    async def _validate_manual_ledger(self, session, payload):
        order_stmt = select(PaperOrder).order_by(PaperOrder.filled_at, PaperOrder.id)
        if not payload:
            if await session.scalar(select(PaperOrder.id).limit(1)) is not None:
                raise PersistenceError("Manual account state is missing for an existing ledger")
            return
        positions = payload.get("positions", [])
        movement = validate_paper_account({**payload, "positions": positions})
        open_quantities = self._open_quantities(positions)
        aggregate = {
            pos.symbol: pos.quantity for pos in (await session.scalars(select(PaperPortfolio).with_for_update()))
        }
        if open_quantities != aggregate:
            raise PersistenceError("Manual position book does not match the PostgreSQL portfolio")
        checkpoint = payload.get("ledger_checkpoint")
        try:
            if checkpoint is None:
                if _to_money(payload["cash"]) != _to_money(Decimal(str(payload["initial_capital"])) + movement):
                    raise ValueError("cash does not match the legacy position ledger")
                return
            orders = (await session.scalars(order_stmt.where(
                PaperOrder.filled_at >= datetime.fromisoformat(checkpoint["from"]),
            ))).all()
            cash = _to_money(checkpoint["cash"])
            initial = _to_money(checkpoint["initial_capital"])
            ledger_quantities = {symbol: Decimal(str(qty)) for symbol, qty in checkpoint["open_quantities"].items()}
            for order in orders:
                gross = paper_notional(order.price, order.quantity)
                fees = _to_money(order.fees)
                if gross < 0 or not math.isfinite(order.quantity) or order.quantity <= 0 or order.price <= 0 or fees < 0:
                    raise ValueError("invalid ledger fill")
                if order.side in ("DEPOSIT", "WITHDRAWAL"):
                    delta = gross if order.side == "DEPOSIT" else -gross
                    cash += delta
                    initial += delta
                elif order.side in ("BUY", "SELL"):
                    buy = order.side == "BUY"
                    cash += (-gross if buy else gross) - fees
                    quantity = Decimal(str(order.quantity))
                    ledger_quantities[order.symbol] = ledger_quantities.get(order.symbol, 0) + (quantity if buy else -quantity)
                    if ledger_quantities[order.symbol] < 0:
                        raise ValueError("sell quantity exceeds the ledger position")
                else:
                    raise ValueError("unknown ledger order side")
            if cash != _to_money(payload["cash"]) or initial != _to_money(payload["initial_capital"]):
                raise ValueError("cash or initial capital does not match the order ledger")
            if {symbol: qty for symbol, qty in ledger_quantities.items() if qty} != open_quantities:
                raise ValueError("position quantities do not match the order ledger")
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise PersistenceError(f"Manual paper ledger reconciliation failed: {exc}") from exc

    @staticmethod
    async def _sync_position_aggregate(session, symbol, positions):
        aggregate = await session.get(PaperPortfolio, symbol, with_for_update=True)
        remaining = [pos for pos in positions if pos["symbol"] == symbol and pos["status"] == "OPEN"]
        if not remaining:
            if aggregate is not None:
                await session.delete(aggregate)
            return
        quantity = sum(pos["quantity"] for pos in remaining)
        if aggregate is None:
            aggregate = PaperPortfolio(symbol=symbol)
            session.add(aggregate)
        aggregate.quantity = quantity
        aggregate.avg_price = sum(pos["quantity"] * pos["entry_price"] for pos in remaining) / quantity
        aggregate.current_price = remaining[-1]["current_price"]
        aggregate.unrealized_pnl = sum(pos.get("unrealized_pnl", 0.0) for pos in remaining)

    async def set_manual_auto_trade_config(self, config):
        account_id = MANUAL_ACCOUNT_KEY
        async with self._account_transaction(account_id, write=True) as session:
            record = await self._load_account_state(session, account_id, for_update=True)
            payload = await self._manual_payload(session, record)
            payload.update(
                auto_trade_enabled=config["enabled"], auto_trade_config=config,
                cash=payload.get("cash", MANUAL_STARTING_CAPITAL),
                initial_capital=payload.get("initial_capital", MANUAL_STARTING_CAPITAL),
                version=int(payload.get("version", 0)) + 1,
            )
            self._store_account(session, record, account_id, payload, _utc_now_naive())
        return payload

    # --- Portfolio (current positions) ---
    async def get_positions(self, owner_user_id: Optional[str] = None) -> List[PaperPortfolio]:
        async with await self.get_session() as s:
            q = select(PaperPortfolio)
            if owner_user_id is not None and hasattr(PaperPortfolio, "owner_user_id"):
                q = q.where(PaperPortfolio.owner_user_id == owner_user_id)
            result = await s.execute(q)
            return result.scalars().all()

    async def upsert_position(self, symbol: str, qty: float, avg_price: float,
                               current_price: float = None, unrealized_pnl: float = 0,
                               realized_pnl: float = 0) -> PaperPortfolio:
        async with await self.get_session() as s:
            pos = await s.get(PaperPortfolio, symbol)
            if pos:
                pos.quantity = qty
                pos.avg_price = avg_price
                pos.current_price = current_price
                pos.unrealized_pnl = unrealized_pnl
                pos.realized_pnl = realized_pnl
                pos.updated_at = datetime.utcnow()
            else:
                pos = PaperPortfolio(
                    symbol=symbol, quantity=qty, avg_price=avg_price,
                    current_price=current_price, unrealized_pnl=unrealized_pnl,
                    realized_pnl=realized_pnl
                )
                s.add(pos)
            await s.commit()
            await s.refresh(pos)
            return pos

    async def remove_position(self, symbol: str):
        async with await self.get_session() as s:
            pos = await s.get(PaperPortfolio, symbol)
            if pos:
                await s.delete(pos)
                await s.commit()

    # --- Order History ---
    async def add_order(self, order_id: str, symbol: str, side: str, qty: float,
                        price: float, order_type: str = "MARKET", fees: float = 0) -> PaperOrder:
        async with await self.get_session() as s:
            order = PaperOrder(
                id=order_id, symbol=symbol, side=side, quantity=qty,
                price=price, order_type=order_type, fees=fees,
                filled_at=datetime.utcnow()
            )
            s.add(order)
            await s.commit()
            return order

    async def get_order(self, order_id: str, *, for_execution=False) -> Optional[PaperOrder]:
        if for_execution:
            async with self._account_transaction(MANUAL_ACCOUNT_KEY) as s:
                return await s.get(PaperOrder, order_id)
        async with await self.get_session() as s:
            return await s.get(PaperOrder, order_id)

    async def add_order_idempotent(
        self,
        order_id: str,
        symbol: str,
        side: str,
        qty: float,
        price: float,
        order_type: str = "MARKET",
        fees: float = 0.0,
        *,
        on_before_commit: Optional[Callable[[], None]] = None,
    ) -> Tuple[PaperOrder, bool]:
        """Insert an order atomically, deduplicating by ``order_id``.

        - Rejects identical ``order_id`` reused with different parameters via
          ``IdempotencyConflictError``.
        - Executes optional ``on_before_commit`` hook after ``flush()`` and
          before ``commit()`` so downstream state persistence failure rolls back
          the DB transaction cleanly.
        - Handles concurrent duplicate inserts via ``IntegrityError`` rollback
          and re-fetch (still enforcing parameter match).
        """
        async with await self.get_session() as s:
            existing = await s.get(PaperOrder, order_id)
            if existing is not None:
                if not _order_matches(existing, symbol=symbol, side=side, qty=qty, price=price, order_type=order_type):
                    raise IdempotencyConflictError(
                        f"Idempotency key '{order_id}' already used with different order parameters"
                    )
                return existing, False
            order = PaperOrder(
                id=order_id, symbol=symbol, side=side, quantity=qty,
                price=price, order_type=order_type, fees=fees,
                filled_at=datetime.utcnow()
            )
            s.add(order)
            try:
                await s.flush()
                if on_before_commit is not None:
                    on_before_commit()
                await s.commit()
                return order, True
            except IntegrityError:
                await s.rollback()
                raced = await s.get(PaperOrder, order_id)
                if raced is not None:
                    if not _order_matches(raced, symbol=symbol, side=side, qty=qty, price=price, order_type=order_type):
                        raise IdempotencyConflictError(
                            f"Idempotency key '{order_id}' already used with different order parameters"
                        )
                    return raced, False
                raise
            except Exception:
                await s.rollback()
                raise

    async def _load_account_state(
        self,
        session: AsyncSession,
        account_id: str,
        *,
        for_update: bool = False,
    ) -> Optional[AppStateRecord]:
        """Load authoritative account state record from PostgreSQL (optionally FOR UPDATE)."""
        if not hasattr(session, "execute"):
            return None
        stmt = select(AppStateRecord).where(
            AppStateRecord.namespace == MANUAL_ACCOUNT_NAMESPACE,
            AppStateRecord.key == account_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        raw = session.execute(stmt)
        if not asyncio.iscoroutine(raw) and not hasattr(raw, "__await__"):
            return None
        result = await raw
        if result is None or not hasattr(result, "scalar_one_or_none"):
            return None
        record = result.scalar_one_or_none()
        return record if isinstance(record, AppStateRecord) else None

    async def apply_capital_movement(
        self,
        *,
        order_id: str,
        side: str,
        amount: float,
        available_cash: float,
        initial_capital: Optional[float] = None,
        account_id: str = MANUAL_ACCOUNT_KEY,
        on_after_commit: Optional[Callable[[float], None]] = None,
        project_account: Optional[Callable[[dict], None]] = None,
    ) -> Tuple[PaperOrder, bool, float]:
        """Authoritatively commit a DEPOSIT or WITHDRAWAL in PostgreSQL.

        Commits both the immutable ``paper_orders`` row and the versioned
        ``app_state_records`` account balance in a single transaction, locked
        with ``SELECT ... FOR UPDATE`` on PostgreSQL (plus an in-process
        per-account async lock). Downstream JSON snapshots are strictly derived
        caches updated via ``on_after_commit`` so a crash between DB commit and
        JSON write can always be reconciled from PostgreSQL.

        Returns ``(order, created, new_cash_balance)``.
        """
        norm_side = str(side).upper()
        if norm_side not in ("DEPOSIT", "WITHDRAWAL"):
            raise ValueError(f"Unsupported capital movement side: {side}")
        amt = float(amount)
        if not math.isfinite(amt) or amt <= 0.0:
            raise ValueError("Capital movement amount must be a finite positive number")
        amt_dec = _to_money(amt)
        fallback_cash_dec = _to_money(available_cash)
        fallback_init_dec = _to_money(initial_capital if initial_capital is not None else available_cash)

        async with self._account_transaction(account_id, write=True) as s:
            acct_record = await self._load_account_state(s, account_id, for_update=True)
            acct_payload = await self._manual_payload(s, acct_record)
            auth_cash_dec = _to_money(acct_payload.get("cash", fallback_cash_dec))
            auth_init_dec = _to_money(acct_payload.get("initial_capital", fallback_init_dec))
            existing = await s.get(PaperOrder, order_id)
            if existing is not None:
                if not _order_matches(
                    existing, symbol="CASH", side=norm_side, qty=float(amt_dec),
                    price=1.0, order_type=norm_side,
                ):
                    raise IdempotencyConflictError(f"Idempotency key '{order_id}' already used")
                return existing, False, float(auth_cash_dec)
            if norm_side == "WITHDRAWAL" and auth_cash_dec < amt_dec:
                raise ValueError("Insufficient cash for withdrawal")
            delta = amt_dec if norm_side == "DEPOSIT" else -amt_dec
            new_balance = float(auth_cash_dec + delta)
            now = _utc_now_naive()
            order = PaperOrder(
                id=order_id, symbol="CASH", side=norm_side, quantity=float(amt_dec),
                price=1.0, order_type=norm_side, fees=0.0, filled_at=now,
            )
            s.add(order)
            new_payload = {
                **acct_payload,
                "account_id": account_id,
                "cash": new_balance,
                "initial_capital": float(auth_init_dec + delta),
                "version": int(acct_payload.get("version", 0)) + 1,
                "reset_generation": int(acct_payload.get("reset_generation", 0)),
                "last_order_id": order_id,
                "ledger_checkpoint": self._ledger_checkpoint(acct_payload, auth_cash_dec, auth_init_dec, now),
                "updated_at": now.isoformat(),
            }
            self._store_account(s, acct_record, account_id, new_payload, now)

        try:
            if project_account is not None:
                project_account(new_payload)
            if on_after_commit is not None:
                on_after_commit(new_balance)
        except Exception:
            logger.warning("Derived snapshot sync failed after capital movement %s", order_id, exc_info=True)
        return order, True, new_balance

    async def get_authoritative_account_state(
        self,
        account_id: str = MANUAL_ACCOUNT_KEY,
    ) -> Optional[Dict[str, Any]]:
        """Read authoritative account state from PostgreSQL without mutating state."""
        try:
            async with await self.get_session() as s:
                record = await self._load_account_state(s, account_id)
                control = await s.scalar(execution_control_statement(account_id))
                if record is None and control is not None and control.payload_json.get("established"):
                    raise PersistenceError("Previously established manual paper account state is missing")
                if account_id == MANUAL_ACCOUNT_KEY:
                    return await self._manual_payload(s, record) or None
                return dict(record.payload_json) if record is not None else None
        except PersistenceError:
            raise
        except Exception as exc:
            raise PersistenceError(f"Could not load the authoritative paper account {account_id}") from exc

    async def apply_trade_cash_movement(
        self,
        *,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        available_cash: float,
        initial_capital: Optional[float] = None,
        account_id: str = MANUAL_ACCOUNT_KEY,
        on_after_commit: Optional[Callable[[float], None]] = None,
        fees: float = 0.0,
        fingerprint: Optional[str] = None,
        position_change: Optional[Callable] = None,
        project_account: Optional[Callable[[dict], None]] = None,
        require_positions: bool = False,
    ) -> Tuple[PaperOrder, bool, float]:
        """Commit a BUY/SELL cash movement against the locked account balance.

        BUY decreases cash and SELL increases it.  The account's initial capital
        is deliberately unchanged; only DEPOSIT/WITHDRAWAL changes that value.
        The desk JSON snapshot is updated only after the database transaction
        commits.
        """
        norm_side = str(side).upper()
        if norm_side not in ("BUY", "SELL"):
            raise ValueError(f"Unsupported trade side: {side}")
        qty_dec = Decimal(str(quantity))
        price_dec = Decimal(str(price))
        fee_dec = _to_money(fees)
        if not qty_dec.is_finite() or not price_dec.is_finite() or qty_dec <= 0 or price_dec <= 0 or fee_dec < 0:
            raise ValueError("Trade quantity and price must be positive")
        trade_value = paper_notional(price_dec, qty_dec)
        fallback_cash_dec = _to_money(available_cash)
        fallback_init_dec = _to_money(
            initial_capital if initial_capital is not None else available_cash
        )

        async with self._account_transaction(account_id, write=True) as s:
            acct_record = await self._load_account_state(s, account_id, for_update=True)
            acct_payload = await self._manual_payload(s, acct_record)
            auth_cash_dec = _to_money(acct_payload.get("cash", fallback_cash_dec))
            auth_init_dec = _to_money(acct_payload.get("initial_capital", fallback_init_dec))

            existing = await s.get(PaperOrder, order_id)
            if existing is not None:
                if fingerprint is not None:
                    receipt = await self._trade_receipt(s, order_id, fingerprint)
                    if receipt is None:
                        raise IdempotencyConflictError("Order ID already belongs to another request")
                elif not _order_matches(
                    existing, symbol=symbol, side=norm_side, qty=quantity, price=price, order_type="MARKET",
                ) or _to_money(existing.fees or 0) != fee_dec:
                    raise IdempotencyConflictError("Order ID already used with different parameters")
                return existing, False, float(auth_cash_dec)

            if require_positions:
                await self._require_manual_positions(s, acct_payload)
            delta = -trade_value if norm_side == "BUY" else trade_value
            new_cash = auth_cash_dec + delta - fee_dec
            if new_cash < 0:
                raise ValueError("Insufficient cash for trade")
            now = _utc_now_naive()
            new_payload = {
                **acct_payload,
                "account_id": account_id,
                "cash": float(new_cash),
                "initial_capital": float(auth_init_dec),
                "version": int(acct_payload.get("version", 0)) + 1,
                "reset_generation": int(acct_payload.get("reset_generation", 0)),
                "last_order_id": order_id,
                "ledger_checkpoint": self._ledger_checkpoint(acct_payload, auth_cash_dec, auth_init_dec, now),
                "updated_at": now.isoformat(),
            }
            if position_change is not None:
                position, positions = position_change(
                    {**new_payload, "cash": float(auth_cash_dec)}, float(fee_dec),
                )
                new_payload["positions"] = positions
                if account_id == MANUAL_ACCOUNT_KEY and isinstance(s, AsyncSession):
                    await self._sync_position_aggregate(s, str(symbol).upper(), positions)
                if fingerprint is not None:
                    s.add(AppStateRecord(
                        namespace=TRADE_RECEIPT_NAMESPACE, key=order_id,
                        payload_json={"fingerprint": fingerprint, "position": position}, updated_at=now,
                    ))
            order = PaperOrder(
                id=order_id, symbol=str(symbol).upper(), side=norm_side,
                quantity=float(qty_dec), price=float(price_dec), order_type="MARKET",
                fees=float(fee_dec), filled_at=now,
            )
            s.add(order)
            self._store_account(s, acct_record, account_id, new_payload, now)

        try:
            if project_account is not None:
                project_account(new_payload)
            if on_after_commit is not None:
                on_after_commit(float(new_cash))
        except Exception:
            logger.warning("Derived snapshot sync failed after trade %s", order_id, exc_info=True)
        return order, True, float(new_cash)

    async def reset_account(
        self,
        *,
        initial_capital: float,
        idempotency_key: Optional[str] = None,
        account_id: str = MANUAL_ACCOUNT_KEY,
        archive_previous: Optional[Callable[[dict], None]] = None,
    ) -> Dict[str, Any]:
        """Reset the authoritative account under the same per-account lock."""
        new_cap_dec = _to_money(initial_capital)
        if new_cap_dec <= 0:
            raise ValueError("initial_capital must be a finite positive number")
        async with self._account_transaction(account_id, write=True) as s:
            record = await self._load_account_state(s, account_id, for_update=True)
            payload = await self._manual_payload(s, record)
            if idempotency_key and payload.get("last_reset_key") == idempotency_key:
                if "last_reset_capital" in payload and _to_money(payload["last_reset_capital"]) != new_cap_dec:
                    raise IdempotencyConflictError("Reset key already used with different capital")
                return {**payload, "_reset_replayed": True}
            now = _utc_now_naive()
            new_payload = {
                **payload,
                "account_id": account_id,
                "cash": float(new_cap_dec),
                "initial_capital": float(new_cap_dec),
                "version": int(payload.get("version", 0)) + 1,
                "reset_generation": int(payload.get("reset_generation", 0)) + 1,
                "last_reset_key": idempotency_key,
                "last_reset_capital": float(new_cap_dec),
                "last_order_id": None,
                "ledger_checkpoint": self._ledger_checkpoint({}, new_cap_dec, new_cap_dec, now),
                "positions": [],
                "equity_high_water_mark": float(new_cap_dec),
                "equity_high_water_mark_at": now.isoformat(),
                "equity_high_water_mark_legacy_initialized": False,
                "updated_at": now.isoformat(),
            }
            self._store_account(s, record, account_id, new_payload, now)
            await s.execute(delete(PaperPortfolio))
        if archive_previous is not None:
            try:
                archive_previous(payload)
            except Exception:
                logger.warning("Derived archive failed after resetting %s", account_id, exc_info=True)
        return new_payload

    @staticmethod
    def reconcile_cash_from_orders(base_cash: float, orders: List) -> float:
        """Compute reconciled cash balance from authoritative DEPOSIT/WITHDRAWAL ledger rows."""
        net_delta = Decimal("0.00")
        for o in orders:
            side = str(getattr(o, "side", "")).upper()
            qty = _to_money(float(getattr(o, "quantity", 0.0)))
            if side == "DEPOSIT":
                net_delta += qty
            elif side == "WITHDRAWAL":
                net_delta -= qty
        return float(_to_money(base_cash) + net_delta)

    async def get_orders(
        self,
        symbol: str = None,
        limit: Optional[int] = 500,
        owner_user_id: Optional[str] = None,
    ) -> List[PaperOrder]:
        async with await self.get_session() as s:
            q = select(PaperOrder).order_by(PaperOrder.filled_at.desc())
            if limit is not None:
                q = q.limit(limit)
            if symbol:
                q = q.where(PaperOrder.symbol == symbol)
            if owner_user_id is not None and hasattr(PaperOrder, "owner_user_id"):
                q = q.where(PaperOrder.owner_user_id == owner_user_id)
            result = await s.execute(q)
            return result.scalars().all()

    @staticmethod
    def reconstruct_closed_trades(orders: List) -> List[Dict]:
        """Reconstruct closed trades from full order history with pro-rated fees."""
        trades = []
        by_symbol: Dict[str, List] = {}
        for o in sorted(orders, key=lambda item: item.filled_at):
            if str(o.side).upper() in ("DEPOSIT", "WITHDRAWAL"):
                continue
            by_symbol.setdefault(o.symbol, []).append(o)

        for symbol, sym_orders in by_symbol.items():
            buy_qty = 0.0
            buy_price = 0.0
            buy_fee_pool = 0.0
            buy_date = None
            for o in sym_orders:
                side = str(o.side).upper()
                order_fee = float(getattr(o, "fees", 0.0) or 0.0)
                if side == "BUY":
                    if buy_qty == 0:
                        buy_price = float(o.price)
                        buy_date = o.filled_at.date()
                        buy_qty = float(o.quantity)
                        buy_fee_pool = order_fee
                    else:
                        total_qty = buy_qty + float(o.quantity)
                        buy_price = ((buy_price * buy_qty) + (float(o.price) * float(o.quantity))) / total_qty
                        buy_qty = total_qty
                        buy_fee_pool += order_fee
                elif side == "SELL" and buy_qty > 0:
                    qty = min(float(o.quantity), buy_qty)
                    buy_fee_alloc = buy_fee_pool * (qty / buy_qty)
                    sell_fee_alloc = order_fee * (qty / float(o.quantity)) if float(o.quantity) > 0 else 0.0
                    total_fees = buy_fee_alloc + sell_fee_alloc
                    gross_pnl = (float(o.price) - buy_price) * qty
                    net_pnl = gross_pnl - total_fees
                    holding_days = (o.filled_at.date() - buy_date).days if buy_date else 0
                    trades.append({
                        "symbol": symbol,
                        "quantity": qty,
                        "entry_price": buy_price,
                        "exit_price": float(o.price),
                        "gross_pnl": round(gross_pnl, 4),
                        "fees": round(total_fees, 4),
                        "realized_pnl": round(net_pnl, 4),
                        "entry_date": buy_date.isoformat() if buy_date else None,
                        "exit_date": o.filled_at.date().isoformat(),
                        "holding_days": holding_days,
                    })
                    buy_qty -= qty
                    buy_fee_pool -= buy_fee_alloc
                    if buy_qty <= 1e-9:
                        buy_qty = 0.0
                        buy_price = 0.0
                        buy_fee_pool = 0.0
                        buy_date = None
        return trades

    @staticmethod
    def compute_equity_curve_from_events(
        trades: List[Dict],
        cash_flows: List,
        initial_capital: float,
        total_portfolio_value: float,
        *,
        days: int = 30,
        today: Optional[date] = None,
    ) -> List[Dict]:
        """Build equity curve from pre-aggregated trade and cash-flow events."""
        end_day = today or datetime.utcnow().date()
        cutoff = end_day - timedelta(days=max(1, int(days)) - 1)

        pnl_by_day: Dict[str, float] = {}
        flows_by_day: Dict[str, float] = {}
        for t in trades:
            d = t.get("exit_date")
            if d:
                pnl_by_day[d] = pnl_by_day.get(d, 0.0) + float(t.get("realized_pnl", 0.0))
        for flow in cash_flows:
            if isinstance(flow, dict):
                side, quantity, price, filled_at = (
                    flow.get("side"), flow.get("quantity"), flow.get("price"), flow.get("filled_at")
                )
            elif hasattr(flow, "side"):
                side, quantity, price, filled_at = flow.side, flow.quantity, flow.price, flow.filled_at
            else:
                side, quantity, price, filled_at = flow[0], flow[1], flow[2], flow[3]
            side = str(side).upper()
            d = _coerce_db_datetime(filled_at).date().isoformat()
            if side == "DEPOSIT":
                flows_by_day[d] = flows_by_day.get(d, 0.0) + float(quantity) * float(price)
            elif side == "WITHDRAWAL":
                flows_by_day[d] = flows_by_day.get(d, 0.0) - float(quantity) * float(price)

        all_event_days = sorted(set(pnl_by_day) | set(flows_by_day))
        total_net_flows = sum(flows_by_day.values())
        running = float(initial_capital) - total_net_flows
        points: List[Dict] = []
        for d in all_event_days:
            day_pnl = pnl_by_day.get(d, 0.0)
            day_flow = flows_by_day.get(d, 0.0)
            running += day_pnl + day_flow
            if date.fromisoformat(d) >= cutoff:
                points.append({
                    "date": d,
                    "value": round(running, 2),
                    "realized_pnl": round(day_pnl, 2),
                    "cash_flow": round(day_flow, 2),
                })

        today_iso = end_day.isoformat()
        if not points or points[-1]["date"] != today_iso:
            points.append({
                "date": today_iso,
                "value": round(float(total_portfolio_value), 2),
                "realized_pnl": round(pnl_by_day.get(today_iso, 0.0), 2),
                "cash_flow": round(flows_by_day.get(today_iso, 0.0), 2),
            })
        else:
            points[-1]["value"] = round(float(total_portfolio_value), 2)
        return points

    @staticmethod
    def compute_equity_curve(
        orders: List,
        initial_capital: float,
        total_portfolio_value: float,
        *,
        days: int = 30,
        today: Optional[date] = None,
    ) -> List[Dict]:
        """Build equity curve over actual event dates separating cash flows from trading PnL."""
        trades = PaperTradingRepo.reconstruct_closed_trades(orders)
        cash_flows = [
            o for o in orders if str(getattr(o, "side", "")).upper() in ("DEPOSIT", "WITHDRAWAL")
        ]
        return PaperTradingRepo.compute_equity_curve_from_events(
            trades,
            cash_flows,
            initial_capital,
            total_portfolio_value,
            days=days,
            today=today,
        )

    async def get_closed_trades(self) -> List[Dict]:
        """Return closed trades without loading the full order history."""
        async with await self.get_session() as session:
            return await self._closed_trades(session)

    async def _closed_trades(self, session):
        rows = (await session.execute(text(_CLOSED_TRADES_SQL))).all()
        trades: List[Dict] = []
        for row in rows:
            symbol, qty, entry_price, exit_price, gross_pnl, fees, realized_pnl, entry_at, exit_at, position = tuple(row)
            if position:
                # A closed lot receipt records the exact lot and its settled amounts.
                qty = position["quantity"]
                entry_price = position["entry_price"]
                exit_price = position["exit_price"]
                fees = Decimal(str(position.get("entry_fee", 0))) + Decimal(str(position.get("exit_fee", 0)))
                realized_pnl = Decimal(str(position["realized_pnl"]))
                gross_pnl = realized_pnl + fees
                entry_at = position["created_at"]
            entry_dt = _coerce_db_datetime(entry_at)
            exit_dt = _coerce_db_datetime(exit_at)
            trades.append({
                "symbol": symbol,
                "quantity": float(qty),
                "entry_price": float(entry_price),
                "exit_price": float(exit_price),
                "gross_pnl": round(float(gross_pnl), 4),
                "fees": round(float(fees), 4),
                "realized_pnl": round(float(realized_pnl), 4),
                "entry_date": entry_dt.date().isoformat(),
                "exit_date": exit_dt.date().isoformat(),
                "holding_days": (exit_dt.date() - entry_dt.date()).days,
            })
        return trades

    async def get_cash_flows(self) -> List[tuple]:
        """Return only deposit/withdrawal orders needed for the equity curve."""
        async with await self.get_session() as session:
            return await self._cash_flows(session)

    async def _cash_flows(self, session):
        result = await session.execute(
            select(PaperOrder.side, PaperOrder.quantity, PaperOrder.price, PaperOrder.filled_at)
            .where(func.upper(PaperOrder.side).in_(("DEPOSIT", "WITHDRAWAL")))
            .order_by(PaperOrder.filled_at.asc())
        )
        return result.all()

    async def load_manual_reporting_snapshot(self, *, include_cash_flows=False):
        try:
            async with await self.get_session() as session:
                await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
                record = await self._load_account_state(session, MANUAL_ACCOUNT_KEY)
                control = await session.scalar(execution_control_statement(MANUAL_ACCOUNT_KEY))
                if record is None and control is not None and control.payload_json.get("established"):
                    raise PersistenceError("Previously established manual paper account state is missing")
                account = await self._manual_payload(session, record)
                trades = await self._closed_trades(session)
                flows = await self._cash_flows(session) if include_cash_flows else []
                return account, trades, flows
        except PersistenceError:
            raise
        except Exception as exc:
            raise PersistenceError("Could not load the manual paper reporting snapshot") from exc

    # --- Equity Snapshots (daily at 15:30 IST) ---
    async def save_equity_snapshot(self, total_value: float, cash: float, date: date = None):
        # Placeholder - implement when EquitySnapshot model added
        pass

    async def get_equity_curve(self, days: int = 30) -> List[Dict]:
        # Placeholder - implement when EquitySnapshot model added
        return []
