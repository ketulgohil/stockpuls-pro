"""Paper trading database repository layer."""
from typing import List, Optional, Dict
from datetime import datetime, date
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import PaperPortfolio, PaperOrder
from db.database import async_session_factory


class PaperTradingRepo:
    """Repository for paper trading database operations."""

    def __init__(self, session: AsyncSession = None):
        self._session = session

    async def get_session(self) -> AsyncSession:
        if self._session:
            return self._session
        return async_session_factory()

    # --- Portfolio (current positions) ---
    async def get_positions(self) -> List[PaperPortfolio]:
        async with await self.get_session() as s:
            result = await s.execute(select(PaperPortfolio))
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

    async def get_orders(self, symbol: str = None, limit: int = 500) -> List[PaperOrder]:
        async with await self.get_session() as s:
            q = select(PaperOrder).order_by(PaperOrder.filled_at.desc()).limit(limit)
            if symbol:
                q = q.where(PaperOrder.symbol == symbol)
            result = await s.execute(q)
            return result.scalars().all()

    async def get_closed_trades(self) -> List[Dict]:
        """Return closed trades with entry/exit for analytics."""
        async with await self.get_session() as s:
            orders = await self.get_orders(limit=2000)
            trades = []
            # Group by symbol
            by_symbol = {}
            for o in reversed(orders):  # oldest first
                by_symbol.setdefault(o.symbol, []).append(o)

            for symbol, sym_orders in by_symbol.items():
                buy_qty = 0
                buy_price = 0
                buy_date = None
                for o in sym_orders:
                    if o.side == "BUY":
                        if buy_qty == 0:
                            buy_price = o.price
                            buy_date = o.filled_at.date()
                            buy_qty = o.quantity
                        else:
                            total_qty = buy_qty + o.quantity
                            buy_price = ((buy_price * buy_qty) + (o.price * o.quantity)) / total_qty
                            buy_qty = total_qty
                    elif o.side == "SELL" and buy_qty > 0:
                        qty = min(o.quantity, buy_qty)
                        pnl = (o.price - buy_price) * qty
                        holding_days = (o.filled_at.date() - buy_date).days if buy_date else 0
                        trades.append({
                            "symbol": symbol,
                            "quantity": qty,
                            "entry_price": buy_price,
                            "exit_price": o.price,
                            "realized_pnl": pnl,
                            "entry_date": buy_date.isoformat() if buy_date else None,
                            "exit_date": o.filled_at.date().isoformat(),
                            "holding_days": holding_days,
                        })
                        buy_qty -= qty
                        if buy_qty == 0:
                            buy_price = 0
                            buy_date = None
            return trades

    # --- Equity Snapshots (daily at 15:30 IST) ---
    async def save_equity_snapshot(self, total_value: float, cash: float, date: date = None):
        # Placeholder - implement when EquitySnapshot model added
        pass

    async def get_equity_curve(self, days: int = 30) -> List[Dict]:
        # Placeholder - implement when EquitySnapshot model added
        return []