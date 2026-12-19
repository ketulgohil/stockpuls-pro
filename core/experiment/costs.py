"""Transaction-cost model for the paper-trading experiment.

Charges are Indian equity-intraday statutory/brokerage rates versioned by
effective date and side.  Each component is rounded to paise like a contract
note; ``CostBreakdown.total`` is the amount debited from realised P&L.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from core.trader_core.calendar import IST


@dataclass(frozen=True)
class CostSchedule:
    version: str
    effective_from: date
    brokerage_flat: float = 20.0
    brokerage_pct: float = 0.00025  # 0.025% per order, capped at flat
    stt_sell_pct: float = 0.00025  # 0.025% on sell turnover
    exchange_pct: float = 0.0000297  # NSE equity transaction charge
    sebi_pct: float = 0.000001  # Rs 10/crore
    gst_rate: float = 0.18
    stamp_duty_buy_pct: float = 0.00003  # 0.003% on buy turnover
    tick_size: float = 0.05


# Newest schedule first; lookup picks the newest effective <= the trade date.
DEFAULT_SCHEDULES: List[CostSchedule] = [
    # NSE transaction rate effective March 2026. Brokerage is the account's
    # observed intraday quote on 2026-12-19, not a universal Upstox tariff.
    CostSchedule(version="upstox-nse-intraday-2026-03-01", effective_from=date(2026, 3, 1),
                 brokerage_pct=0.0006, exchange_pct=0.0000307),
    CostSchedule(version="india-intraday-2024-10-01", effective_from=date(2024, 10, 1)),
    CostSchedule(
        version="india-intraday-2020-07-01",
        effective_from=date(2020, 7, 1),
        stt_sell_pct=0.00025,
        exchange_pct=0.0000325,
    ),
]


def _round_paise(value: float) -> float:
    return round(float(value) + 1e-9, 2)


@dataclass
class CostBreakdown:
    version: str
    trade_date: str
    side: str
    turnover: float
    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    gst: float = 0.0
    stamp_duty: float = 0.0

    @property
    def total(self) -> float:
        return _round_paise(
            self.brokerage
            + self.stt
            + self.exchange
            + self.sebi
            + self.gst
            + self.stamp_duty
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "trade_date": self.trade_date,
            "side": self.side,
            "turnover": self.turnover,
            "brokerage": self.brokerage,
            "stt": self.stt,
            "exchange": self.exchange,
            "sebi": self.sebi,
            "gst": self.gst,
            "stamp_duty": self.stamp_duty,
            "total": self.total,
        }


class CostModel:
    def __init__(self, schedules: Optional[List[CostSchedule]] = None) -> None:
        self.schedules = sorted(
            schedules or DEFAULT_SCHEDULES, key=lambda s: s.effective_from, reverse=True
        )

    def schedule_for(self, trade_date: date) -> CostSchedule:
        for schedule in self.schedules:
            if trade_date >= schedule.effective_from:
                return schedule
        return self.schedules[-1]

    def charges(self, side: str, price: float, quantity: int, trade_date: date) -> CostBreakdown:
        side_upper = str(side).upper()
        if side_upper not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        qty = int(quantity)
        if qty <= 0:
            return CostBreakdown(
                version=self.schedule_for(trade_date).version,
                trade_date=trade_date.isoformat(),
                side=side_upper,
                turnover=0.0,
            )
        schedule = self.schedule_for(trade_date)
        turnover = _round_paise(float(price) * qty)
        brokerage = _round_paise(min(schedule.brokerage_flat, turnover * schedule.brokerage_pct))
        stt = _round_paise(turnover * schedule.stt_sell_pct) if side_upper == "SELL" else 0.0
        exchange = _round_paise(turnover * schedule.exchange_pct)
        sebi = _round_paise(turnover * schedule.sebi_pct)
        gst = _round_paise((brokerage + exchange + sebi) * schedule.gst_rate)
        stamp = _round_paise(turnover * schedule.stamp_duty_buy_pct) if side_upper == "BUY" else 0.0
        return CostBreakdown(
            version=schedule.version,
            trade_date=trade_date.isoformat(),
            side=side_upper,
            turnover=turnover,
            brokerage=brokerage,
            stt=stt,
            exchange=exchange,
            sebi=sebi,
            gst=gst,
            stamp_duty=stamp,
        )

    def total(self, side: str, price: float, quantity: int, trade_date: date) -> float:
        return self.charges(side, price, quantity, trade_date).total

    def incremental(self, side, price, quantity, trade_date, prior_qty=0, prior_avg=0.0):
        """Charge the change in cumulative order fees, including after restart."""
        total_qty = prior_qty + quantity
        average = (prior_qty * prior_avg + price * quantity) / total_qty
        before = self.charges(side, prior_avg, prior_qty, trade_date)
        after = self.charges(side, average, total_qty, trade_date)
        components = ("turnover", "brokerage", "stt", "exchange", "sebi", "gst", "stamp_duty")
        return CostBreakdown(
            version=after.version, trade_date=after.trade_date, side=after.side,
            **{key: _round_paise(getattr(after, key) - getattr(before, key)) for key in components},
        )

    def round_trip(self, buy_price: float, sell_price: float, quantity: int, trade_date: date) -> float:
        return _round_paise(
            self.total("BUY", buy_price, quantity, trade_date)
            + self.total("SELL", sell_price, quantity, trade_date)
        )

    def estimate_round_trip_per_share(
        self, price: float, quantity: int, trade_date: date, slippage_bps: float
    ) -> float:
        """Per-share round-trip cost estimate used before a fill."""
        if quantity <= 0:
            return 0.0
        fees = self.round_trip(price, price, quantity, trade_date)
        slippage = price * quantity * (slippage_bps / 10000.0) * 2.0
        return (fees + slippage) / quantity


def adverse_tick_round(price: float, side: str, tick_size: float = 0.05) -> float:
    """Round a fill price adversely (up for BUY, down for SELL) to a tick."""
    tick = float(tick_size)
    if tick <= 0:
        return round(float(price), 4)
    steps = float(price) / tick
    if str(side).upper() == "BUY":
        rounded = int(steps)
        if rounded + 1e-9 < steps:
            rounded += 1
        return round(rounded * tick, 4)
    rounded = int(steps + 1e-9)
    return round(max(0, rounded) * tick, 4)


def cost_model_dates(schedules: Optional[List[CostSchedule]] = None) -> List[Dict[str, Any]]:
    model = CostModel(schedules)
    return [
        {
            "version": s.version,
            "effective_from": s.effective_from.isoformat(),
            "brokerage_flat": s.brokerage_flat,
            "brokerage_pct": s.brokerage_pct,
            "stt_sell_pct": s.stt_sell_pct,
            "exchange_pct": s.exchange_pct,
            "sebi_pct": s.sebi_pct,
            "gst_rate": s.gst_rate,
            "stamp_duty_buy_pct": s.stamp_duty_buy_pct,
        }
        for s in model.schedules
    ]
