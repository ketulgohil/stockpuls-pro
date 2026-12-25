"""Deterministic replay runner shared by Stage 2 tests and demo fixtures.

The replay runner feeds recorded/synthetic ticks and quotes through the same
``ExperimentEngine``, strategy evaluator, sizing, cost model and ledger used
by the live worker.  Given identical inputs and a fresh ledger it produces
identical decisions, orders and fills.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from core.trader_core.calendar import IST, ExchangeCalendar, get_default_calendar

from .alerts import AlertSink
from .bars import BarAggregator
from .costs import CostModel
from .engine import ExperimentEngine
from .ledger import ACCOUNT_ID, DEFAULT_INITIAL_CAPITAL, ExperimentLedger
from .state import ExperimentStore
from .session import build_session_plan
from .strategy import StrategyConfig


def _to_ist(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return _to_ist(value)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return _to_ist(parsed)


def _session_bounds(day: date) -> Tuple[datetime, datetime]:
    return (
        datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST),
        datetime(day.year, day.month, day.day, 15, 15, tzinfo=IST),
    )


@dataclass
class ReplayDay:
    trading_date: date
    history: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    events: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ReplayResult:
    database_path: str
    account_id: str
    strategy_version: str
    days: List[Dict[str, Any]] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    decisions: List[Dict[str, Any]] = field(default_factory=list)
    orders: List[Dict[str, Any]] = field(default_factory=list)
    fills: List[Dict[str, Any]] = field(default_factory=list)
    positions: List[Dict[str, Any]] = field(default_factory=list)
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "database_path": self.database_path,
            "account_id": self.account_id,
            "strategy_version": self.strategy_version,
            "days": self.days,
            "metrics": self.metrics,
            "decisions": self.decisions,
            "orders": self.orders,
            "fills": self.fills,
            "positions": self.positions,
            "equity_curve": self.equity_curve,
        }


def bar_to_ticks(
    symbol: str,
    bar: Dict[str, Any],
    *,
    volume: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Convert one OHLC bar into an ordered tick path preserving OHLC.

    Ticks are emitted inside the bar interval so the aggregator reconstructs
    the same open/high/low/close.  Volume is split across the ticks.
    """
    start = _parse_dt(bar.get("timestamp") or bar.get("start"))
    open_p = float(bar["open"])
    high_p = float(bar["high"])
    low_p = float(bar["low"])
    close_p = float(bar["close"])
    total_vol = float(volume if volume is not None else bar.get("volume", 0) or 0)
    up = close_p >= open_p
    points = [
        (start + timedelta(seconds=5), open_p),
        (start + timedelta(seconds=40), low_p if up else high_p),
        (start + timedelta(seconds=90), high_p if up else low_p),
        (start + timedelta(seconds=290), close_p),
    ]
    ticks = []
    per = total_vol / len(points)
    for ts, price in points:
        ticks.append(
            {
                "at": ts,
                "kind": "tick",
                "symbol": symbol,
                "price": float(price),
                "volume": per,
            }
        )
    return ticks


def bar_quote_event(
    symbol_prices: Dict[str, Tuple[float, float, float, float]],
    at: datetime,
) -> Dict[str, Any]:
    """Build a two-sided depth quote event for symbols.

    ``symbol_prices`` maps symbol -> (bid, ask, bid_qty, ask_qty).
    """
    quotes: Dict[str, Any] = {}
    for symbol, (bid, ask, bid_qty, ask_qty) in symbol_prices.items():
        quotes[str(symbol).upper()] = {
            "symbol": str(symbol).upper(),
            "timestamp": at.isoformat(),
            "last_price": (bid + ask) / 2.0,
            "volume": 0.0,
            "bid": bid,
            "ask": ask,
            "bid_qty": bid_qty,
            "ask_qty": ask_qty,
            "depth_present": bid > 0 and ask > 0 and bid_qty > 0 and ask_qty > 0,
        }
    return {"at": at, "kind": "quote", "quotes": quotes}


def run_replay(
    database_path: str,
    symbols: Sequence[str],
    days: Sequence[ReplayDay],
    *,
    strategy: Optional[StrategyConfig] = None,
    cost_model: Optional[CostModel] = None,
    calendar: Optional[ExchangeCalendar] = None,
    initial_capital: float = DEFAULT_INITIAL_CAPITAL,
    mode: str = "replay",
    account_id: str = ACCOUNT_ID,
    sector_map: Optional[Dict[str, str]] = None,
    alert_sink: Optional[AlertSink] = None,
    **engine_kwargs: Any,
) -> ReplayResult:
    """Run every replay day through the shared engine and ledger."""
    clean_symbols = sorted({str(s).upper().replace(".NS", "").replace(".BO", "").strip() for s in symbols})
    if os.path.exists(database_path) and database_path != ":memory:":
        # Caller controls fresh ledgers; remove only when explicitly empty path? Keep existing data.
        pass
    ledger = ExperimentLedger(database_path)
    store = ExperimentStore(database_path)
    result = ReplayResult(
        database_path=database_path,
        account_id=account_id,
        strategy_version=(strategy or StrategyConfig()).version,
    )
    cal = calendar or get_default_calendar()
    try:
        for replay_day in sorted(days, key=lambda d: d.trading_date):
            noon = datetime.combine(replay_day.trading_date, time(12, 0), tzinfo=IST)
            plan = build_session_plan(noon, cal)
            if not plan.is_trading_day or plan.session_start is None or plan.session_end is None:
                # Holidays / special sessions without a validated schedule do
                # not evaluate or trade even when events were supplied.
                result.days.append(
                    {
                        "session_date": replay_day.trading_date.isoformat(),
                        "skipped_reason": plan.reason,
                        "open_positions": len(ledger.list_positions("OPEN", account_id=account_id)),
                        "unresolved": bool((ledger.get_account(account_id) or {}).get("unresolved_flag")),
                        "metrics": ledger.portfolio_metrics(account_id),
                        "counters": {},
                    }
                )
                continue
            aggregator = BarAggregator(max_bars=500)
            for symbol in clean_symbols:
                history = replay_day.history.get(symbol) or replay_day.history.get(symbol + ".NS") or []
                if history:
                    aggregator.load_history(symbol, history)
            start_clock_value = datetime.combine(replay_day.trading_date, time(8, 55), tzinfo=IST)
            clock_dt = [start_clock_value]

            def _clock() -> datetime:
                return clock_dt[0]

            engine = ExperimentEngine(
                ledger,
                clean_symbols,
                strategy=strategy,
                cost_model=cost_model,
                calendar=cal,
                clock=_clock,
                alert_sink=alert_sink,
                store=store,
                account_id=account_id,
                initial_capital=initial_capital,
                mode=mode,
                sector_map=sector_map,
                **engine_kwargs,
            )
            engine.prime_history(aggregator)
            ledger.record_universe(clean_symbols, as_of=replay_day.trading_date.isoformat(),
                                   source="replay", now=start_clock_value, account_id=account_id)
            engine.start_session(replay_day.trading_date, now=start_clock_value)
            sorted_events = sorted(
                enumerate(replay_day.events),
                key=lambda pair: (_parse_dt(pair[1]["at"]), pair[0]),
            )
            for _, event in sorted_events:
                at = _parse_dt(event["at"])
                if not plan.session_start <= at <= plan.session_end:
                    continue
                clock_dt[0] = at
                kind = str(event.get("kind")).lower()
                if kind == "tick":
                    aggregator.ingest(
                        event["symbol"],
                        float(event["price"]),
                        float(event.get("volume", 0.0)),
                        at,
                        received_time=at,
                    )
                elif kind == "quote":
                    aggregator.complete_due(at)
                    engine.on_quotes(event.get("quotes") or {}, now=at)
                    engine.on_cycle(at, aggregator=aggregator)
                elif kind == "cycle":
                    aggregator.complete_due(at)
                    engine.on_cycle(at, aggregator=aggregator)
            close_at = plan.square_off_at or datetime.combine(
                replay_day.trading_date, time(15, 15), tzinfo=IST
            )
            if clock_dt[0] < close_at:
                clock_dt[0] = close_at
                aggregator.complete_due(close_at)
                engine.on_cycle(close_at, aggregator=aggregator)
            end_at = plan.session_end or datetime.combine(
                replay_day.trading_date, time(15, 30), tzinfo=IST
            )
            clock_dt[0] = end_at
            summary = engine.end_session(now=end_at)
            result.days.append(
                {
                    "session_date": replay_day.trading_date.isoformat(),
                    "open_positions": summary.get("open_positions", 0),
                    "unresolved": summary.get("unresolved", False),
                    "metrics": summary.get("metrics", {}),
                    "counters": summary.get("counters", {}),
                }
            )
        result.metrics = ledger.portfolio_metrics(account_id)
        data_fingerprint = hashlib.sha256(
            json.dumps(
                [
                    {
                        "trading_date": d.trading_date.isoformat(),
                        "history_symbols": sorted(d.history.keys()),
                        "event_count": len(d.events),
                    }
                    for d in sorted(days, key=lambda item: item.trading_date)
                ],
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        result.metrics["validation_evidence"] = {
            "strategy_version": result.strategy_version,
            "data_hash": data_fingerprint,
            "day_count": len(days),
            "symbols": clean_symbols,
            "mode": mode,
        }
        result.decisions = ledger.list_decisions(limit=10000, account_id=account_id)
        result.orders = ledger.list_orders(limit=5000, account_id=account_id)
        result.fills = ledger.list_fills(limit=5000, account_id=account_id)
        result.positions = ledger.list_positions(None, account_id=account_id)
        result.equity_curve = ledger.list_equity_snapshots(limit=5000, account_id=account_id)
    finally:
        store.close()
        ledger.close()
    return result
