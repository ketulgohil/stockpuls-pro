"""Quote normalization, position sizing and fill-price helpers.

These functions are shared by the live worker engine and the historical
replay runner.  Missing depth is never inferred: a quote without a valid
two-sided bid/ask is unavailable for simulated execution.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Optional

from core.trader_core.calendar import IST

from .costs import CostModel, adverse_tick_round

DEFAULT_TICK_SIZE = 0.05
DEFAULT_SLIPPAGE_BPS = 5.0
DEFAULT_LATENCY_MS = 500
DEFAULT_MAX_SPREAD_BPS = 10.0  # 0.10% of midpoint
DEFAULT_MAX_QUOTE_AGE_SECONDS = 5.0


def _to_ist(value: datetime) -> datetime:
    return value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)


def _parse_ts(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, datetime):
        return _to_ist(value)
    if isinstance(value, (int, float)):
        return _to_ist(datetime.fromtimestamp(float(value) / (1000.0 if value > 1e11 else 1.0), IST))
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return _to_ist(parsed)
        except ValueError:
            pass
    return _to_ist(fallback)


def _first_level(levels: Any) -> Optional[dict]:
    if not isinstance(levels, list):
        return None
    for level in levels:
        if isinstance(level, dict):
            try:
                price = float(level.get("price") or 0.0)
                qty = float(level.get("quantity", level.get("qty", 0)) or 0.0)
            except (TypeError, ValueError):
                continue
            if price > 0 and qty > 0:
                return {"price": price, "quantity": qty}
    return None


@dataclass
class Quote:
    symbol: str
    timestamp: datetime
    received_at: datetime
    bid: Optional[float]
    ask: Optional[float]
    bid_qty: float
    ask_qty: float
    last_price: Optional[float]
    depth_present: bool

    @property
    def mid(self) -> Optional[float]:
        if self.bid and self.ask and self.bid > 0 and self.ask > 0:
            return (self.bid + self.ask) / 2.0
        return None

    @property
    def two_sided(self) -> bool:
        return bool(
            self.depth_present
            and self.bid is not None
            and self.ask is not None
            and all(math.isfinite(x) for x in (self.bid, self.ask, self.bid_qty, self.ask_qty))
            and self.bid > 0
            and self.ask > 0
            and self.ask >= self.bid
            and self.bid_qty > 0
            and self.ask_qty > 0
        )

    def spread_bps(self) -> Optional[float]:
        mid = self.mid
        if mid is None or mid <= 0:
            return None
        assert self.bid is not None and self.ask is not None
        return (self.ask - self.bid) / mid * 10000.0

    def age_seconds(self, now: datetime) -> float:
        return max(0.0, (_to_ist(now) - self.timestamp).total_seconds())

    def is_fresh(self, now: datetime, max_age_seconds: float = DEFAULT_MAX_QUOTE_AGE_SECONDS) -> bool:
        age = self.age_seconds(now)
        return self.timestamp <= _to_ist(now) and age <= float(max_age_seconds)

    def identity(self) -> tuple:
        return (
            self.timestamp.isoformat(),
            self.bid,
            self.ask,
            self.bid_qty,
            self.ask_qty,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "received_at": self.received_at.isoformat(),
            "bid": self.bid,
            "ask": self.ask,
            "bid_qty": self.bid_qty,
            "ask_qty": self.ask_qty,
            "last_price": self.last_price,
            "depth_present": self.depth_present,
            "spread_bps": self.spread_bps(),
            "two_sided": self.two_sided,
        }


def quote_from_raw(symbol: str, raw: Dict[str, Any], received_at: datetime) -> Quote:
    """Normalize a provider/feed quote, preserving depth availability."""
    clean = str(symbol).upper().replace(".NS", "").replace(".BO", "").strip()
    fallback_time = _to_ist(received_at)
    event_time = _parse_ts(raw.get("timestamp"), datetime.fromtimestamp(0, IST))
    last_price = raw.get("last_price", raw.get("price", raw.get("ltp")))
    try:
        last_f = float(last_price) if last_price is not None else None
    except (TypeError, ValueError):
        last_f = None

    depth = raw.get("depth")
    bid_level = ask_level = None
    depth_present = False
    if isinstance(depth, dict):
        bid_level = _first_level(depth.get("buy"))
        ask_level = _first_level(depth.get("sell"))
        depth_present = bid_level is not None and ask_level is not None
    # Adapter-normalized top-level best bid/ask (explicit depth)
    if "bid" in raw and "ask" in raw:
        try:
            bid_f = float(raw.get("bid")) if raw.get("bid") is not None else None
            ask_f = float(raw.get("ask")) if raw.get("ask") is not None else None
            bid_q = float(raw.get("bid_qty", raw.get("bid_quantity", 0)) or 0)
            ask_q = float(raw.get("ask_qty", raw.get("ask_quantity", 0)) or 0)
        except (TypeError, ValueError):
            bid_f = ask_f = None
            bid_q = ask_q = 0.0
        return Quote(
            symbol=clean,
            timestamp=event_time,
            received_at=fallback_time,
            bid=bid_f,
            ask=ask_f,
            bid_qty=bid_q,
            ask_qty=ask_q,
            last_price=last_f,
            depth_present=bool(raw.get("depth_present", bid_f is not None and ask_f is not None)),
        )
    if bid_level is not None and ask_level is not None:
        return Quote(
            symbol=clean,
            timestamp=event_time,
            received_at=fallback_time,
            bid=float(bid_level["price"]),
            ask=float(ask_level["price"]),
            bid_qty=float(bid_level["quantity"]),
            ask_qty=float(ask_level["quantity"]),
            last_price=last_f,
            depth_present=True,
        )
    return Quote(
        symbol=clean,
        timestamp=event_time,
        received_at=fallback_time,
        bid=None,
        ask=None,
        bid_qty=0.0,
        ask_qty=0.0,
        last_price=last_f,
        depth_present=False,
    )


def opposite_depth_available(quote: Quote) -> bool:
    """Buy fills need ask depth; sell fills need bid depth; reject crossed books."""
    return bool(
        quote.depth_present
        and quote.bid is not None
        and quote.ask is not None
        and quote.bid > 0
        and quote.ask > 0
        and quote.ask >= quote.bid
        and quote.bid_qty > 0
        and quote.ask_qty > 0
    )


def fill_price_for_side(quote: Quote, side: str, slippage_bps: float, tick_size: float = DEFAULT_TICK_SIZE) -> Optional[float]:
    """Adverse fill price: buy at ask + slippage, sell at bid - slippage."""
    if not opposite_depth_available(quote):
        return None
    if str(side).upper() == "BUY":
        raw = float(quote.ask) * (1.0 + float(slippage_bps) / 10000.0)  # type: ignore[arg-type]
        return adverse_tick_round(raw, "BUY", tick_size)
    raw = float(quote.bid) * (1.0 - float(slippage_bps) / 10000.0)  # type: ignore[arg-type]
    return adverse_tick_round(max(tick_size, raw), "SELL", tick_size)


@dataclass
class SizingResult:
    quantity: int
    risk_per_share: float
    budget: float
    estimated_cost: float
    caps: Dict[str, Optional[int]]
    reason: str = ""
    stop_reference: float = 0.0
    target_reference: float = 0.0

    @property
    def ok(self) -> bool:
        return self.quantity > 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "quantity": self.quantity,
            "risk_per_share": self.risk_per_share,
            "budget": self.budget,
            "estimated_cost": self.estimated_cost,
            "caps": self.caps,
            "reason": self.reason,
            "stop_reference": self.stop_reference,
            "target_reference": self.target_reference,
        }


def ceil_to_tick(value: float, tick: float = DEFAULT_TICK_SIZE) -> float:
    tick = float(tick)
    if tick <= 0:
        return float(value)
    steps = math.ceil(float(value) / tick - 1e-9)
    return round(steps * tick, 4)


def entry_risk(model, trade_date, quantity, average, distance, buy_slippage, bps, tick):
    """Estimate cumulative entry and stop execution costs for one position."""
    stop = average - distance
    if stop < tick:
        return math.inf
    exit_price = adverse_tick_round(stop * (1 - bps / 10000), "SELL", tick)
    fees = model.round_trip(average, exit_price, quantity, trade_date)
    return quantity * (distance + stop - exit_price) + buy_slippage + fees


def size_position(
    *,
    start_equity: float,
    price: float,
    atr: float,
    prev_bar_volume: float,
    trade_date: date,
    cost_model: CostModel,
    risk_pct: float = 0.0025,
    max_position_pct: float = 0.15,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    tick_size: float = DEFAULT_TICK_SIZE,
    available_cash: Optional[float] = None,
) -> SizingResult:
    """Largest integer quantity fitting risk, cash, liquidity and position caps."""
    budget = float(start_equity) * float(risk_pct)
    if not math.isfinite(price) or price <= 0 or atr is None or atr <= 0 or not math.isfinite(atr):
        return SizingResult(0, 0.0, budget, 0.0, {}, "invalid price or ATR")
    if prev_bar_volume is None or prev_bar_volume <= 0:
        return SizingResult(0, ceil_to_tick(1.5 * atr, tick_size), budget, 0.0, {}, "no prior bar volume")
    d = ceil_to_tick(1.5 * float(atr), tick_size)
    if d <= 0:
        return SizingResult(0, 0.0, budget, 0.0, {}, "invalid stop distance")

    liquidity_cap = int(math.floor(0.01 * float(prev_bar_volume)))
    entry = adverse_tick_round(price * (1 + slippage_bps / 10000), "BUY", tick_size)
    value_cap = int(math.floor(float(start_equity) * float(max_position_pct) / entry))
    cash = float(available_cash) if available_cash is not None else float(start_equity)
    cash_cap = int(math.floor(cash / entry))
    caps = {
        "risk": None,
        "liquidity": max(0, liquidity_cap),
        "position_value": max(0, value_cap),
        "cash": max(0, cash_cap),
    }
    hard_cap = min(v for v in caps.values() if v is not None)
    if hard_cap < 1:
        return SizingResult(0, d, budget, 0.0, caps, "no quantity fits caps", price - d, price + 2 * d)

    # Start from the risk-only upper bound and shrink until total cost fits.
    upper = int(math.floor(budget / d)) if d > 0 else 0
    quantity = min(hard_cap, max(0, upper))
    while quantity >= 1:
        total = entry_risk(cost_model, trade_date, quantity, entry, d,
                           (entry - price) * quantity, slippage_bps, tick_size)
        debit = entry * quantity + cost_model.total("BUY", entry, quantity, trade_date)
        if total <= budget + 1e-9 and debit <= cash + 1e-9:
            caps["risk"] = quantity
            return SizingResult(
                quantity=quantity,
                risk_per_share=d,
                budget=budget,
                estimated_cost=round(total, 2),
                caps=caps,
                reason="ok",
                stop_reference=price - d,
                target_reference=price + 2 * d,
            )
        quantity -= 1
    caps["risk"] = 0
    return SizingResult(0, d, budget, 0.0, caps, "risk budget too small for one share", price - d, price + 2 * d)
