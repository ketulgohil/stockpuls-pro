"""Paper trading database repository layer."""
import asyncio
import math
from typing import Callable, List, Optional, Dict, Tuple
from datetime import datetime, date, timedelta
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import PaperPortfolio, PaperOrder
from db.database import async_session_factory

# Process-local async lock serializing balance checks + ledger commits per account.
_LEDGER_LOCK = asyncio.Lock()


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused with different request parameters."""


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


class PaperTradingRepo:
    """Repository for paper trading database operations."""

    def __init__(self, session: AsyncSession = None):
        self._session = session

    async def get_session(self) -> AsyncSession:
        if self._session:
            return self._session
        return async_session_factory()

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

    async def get_order(self, order_id: str) -> Optional[PaperOrder]:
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

    async def apply_capital_movement(
        self,
        *,
        order_id: str,
        side: str,
        amount: float,
        available_cash: float,
        on_after_commit: Optional[Callable[[float], None]] = None,
    ) -> Tuple[PaperOrder, bool, float]:
        """Authoritatively commit a DEPOSIT or WITHDRAWAL in PostgreSQL.

        Uses PostgreSQL as the single commit point (serialized via ``_LEDGER_LOCK``).
        Downstream JSON snapshots are strictly derived caches updated via
        ``on_after_commit`` so a crash between DB commit and JSON write can
        always be reconciled from the committed ``paper_orders`` ledger.

        Returns ``(order, created, new_cash_balance)``.
        """
        norm_side = str(side).upper()
        if norm_side not in ("DEPOSIT", "WITHDRAWAL"):
            raise ValueError(f"Unsupported capital movement side: {side}")
        amt = float(amount)
        if not math.isfinite(amt) or amt <= 0.0:
            raise ValueError("Capital movement amount must be a finite positive number")

        async with _LEDGER_LOCK:
            async with await self.get_session() as s:
                existing = await s.get(PaperOrder, order_id)
                if existing is not None:
                    if not _order_matches(
                        existing,
                        symbol="CASH",
                        side=norm_side,
                        qty=amt,
                        price=1.0,
                        order_type=norm_side,
                    ):
                        raise IdempotencyConflictError(
                            f"Idempotency key '{order_id}' already used with different order parameters"
                        )
                    return existing, False, float(available_cash)

                if norm_side == "WITHDRAWAL" and float(available_cash) < amt:
                    raise ValueError("Insufficient cash for withdrawal")

                order = PaperOrder(
                    id=order_id,
                    symbol="CASH",
                    side=norm_side,
                    quantity=amt,
                    price=1.0,
                    order_type=norm_side,
                    fees=0.0,
                    filled_at=datetime.utcnow(),
                )
                s.add(order)
                try:
                    await s.flush()
                    await s.commit()
                except IntegrityError:
                    await s.rollback()
                    raced = await s.get(PaperOrder, order_id)
                    if raced is not None:
                        if not _order_matches(
                            raced,
                            symbol="CASH",
                            side=norm_side,
                            qty=amt,
                            price=1.0,
                            order_type=norm_side,
                        ):
                            raise IdempotencyConflictError(
                                f"Idempotency key '{order_id}' already used with different order parameters"
                            )
                        return raced, False, float(available_cash)
                    raise
                except Exception:
                    await s.rollback()
                    raise

            delta = amt if norm_side == "DEPOSIT" else -amt
            new_balance = float(available_cash) + delta
            if on_after_commit is not None:
                on_after_commit(new_balance)
            return order, True, new_balance

    @staticmethod
    def reconcile_cash_from_orders(base_cash: float, orders: List) -> float:
        """Compute reconciled cash balance from authoritative DEPOSIT/WITHDRAWAL ledger rows."""
        net_delta = 0.0
        for o in orders:
            side = str(getattr(o, "side", "")).upper()
            qty = float(getattr(o, "quantity", 0.0))
            if side == "DEPOSIT":
                net_delta += qty
            elif side == "WITHDRAWAL":
                net_delta -= qty
        return float(base_cash) + net_delta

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
    def compute_equity_curve(
        orders: List,
        initial_capital: float,
        total_portfolio_value: float,
        *,
        days: int = 30,
        today: Optional[date] = None,
    ) -> List[Dict]:
        """Build equity curve over actual event dates separating cash flows from trading PnL."""
        end_day = today or datetime.utcnow().date()
        cutoff = end_day - timedelta(days=max(1, int(days)) - 1)
        trades = PaperTradingRepo.reconstruct_closed_trades(orders)

        pnl_by_day: Dict[str, float] = {}
        flows_by_day: Dict[str, float] = {}
        for t in trades:
            d = t.get("exit_date")
            if d:
                pnl_by_day[d] = pnl_by_day.get(d, 0.0) + float(t.get("realized_pnl", 0.0))
        for o in orders:
            side = str(o.side).upper()
            d = o.filled_at.date().isoformat()
            if side == "DEPOSIT":
                flows_by_day[d] = flows_by_day.get(d, 0.0) + float(o.quantity) * float(o.price)
            elif side == "WITHDRAWAL":
                flows_by_day[d] = flows_by_day.get(d, 0.0) - float(o.quantity) * float(o.price)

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

    async def get_closed_trades(self) -> List[Dict]:
        """Return all closed trades with entry/exit and pro-rated fees for analytics."""
        orders = await self.get_orders(limit=None)
        return self.reconstruct_closed_trades(orders)

    # --- Equity Snapshots (daily at 15:30 IST) ---
    async def save_equity_snapshot(self, total_value: float, cash: float, date: date = None):
        # Placeholder - implement when EquitySnapshot model added
        pass

    async def get_equity_curve(self, days: int = 30) -> List[Dict]:
        # Placeholder - implement when EquitySnapshot model added
        return []