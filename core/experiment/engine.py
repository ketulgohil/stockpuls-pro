"""Stage 2/3 simulated trading engine for the paper experiment.

The engine consumes completed five-minute bars and fresh two-sided quotes,
evaluates the frozen strategy, sizes positions, simulates fills with latency,
slippage and depth limits, enforces risk controls, and commits every decision
and fill to the durable ledger.  It never talks to a broker for orders.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from core.trader_core.calendar import IST, ExchangeCalendar, get_default_calendar

from .alerts import Alert, AlertSink, log_alert
from .bars import Bar, BarAggregator
from .costs import CostModel, adverse_tick_round, cost_model_dates
from .execution import (
    DEFAULT_LATENCY_MS,
    DEFAULT_MAX_QUOTE_AGE_SECONDS,
    DEFAULT_MAX_SPREAD_BPS,
    DEFAULT_SLIPPAGE_BPS,
    DEFAULT_TICK_SIZE,
    Quote,
    entry_risk,
    fill_price_for_side,
    opposite_depth_available,
    quote_from_raw,
    size_position,
)
from .ledger import ACCOUNT_ID, DEFAULT_INITIAL_CAPITAL, ExperimentLedger, InsufficientFundsError, LedgerError
from .session import ENTRY_END, ENTRY_START, NO_ENTRY_AFTER, SQUARE_OFF, SessionPlan, build_session_plan
from .state import ExperimentStore
from .strategy import DEFAULT_STRATEGY, STRATEGY_VERSION, StrategyConfig, StrategyEvaluator

logger = logging.getLogger(__name__)


def _to_ist(value: datetime) -> datetime:
    return value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)


def _clean(symbol: str) -> str:
    return str(symbol).upper().replace(".NS", "").replace(".BO", "").strip()


def _parse_iso(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return _to_ist(value)
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return _to_ist(parsed)
    except ValueError:
        return None


def _default_sector_map() -> Dict[str, str]:
    try:
        from core.data_fetcher import SECTOR_MAP

        return {_clean(k): str(v) for k, v in SECTOR_MAP.items()}
    except Exception:
        return {}


@dataclass
class FillOutcome:
    order_id: str
    symbol: str
    side: str
    quantity: int
    price: float
    fees: float
    position_id: Optional[str]
    created: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "price": self.price,
            "fees": self.fees,
            "position_id": self.position_id,
            "created": self.created,
        }


class ExperimentEngine:
    def __init__(
        self,
        ledger: ExperimentLedger,
        symbols: Iterable[str],
        *,
        strategy: Optional[StrategyConfig] = None,
        cost_model: Optional[CostModel] = None,
        calendar: Optional[ExchangeCalendar] = None,
        clock: Optional[Callable[[], datetime]] = None,
        alert_sink: Optional[AlertSink] = None,
        store: Optional[ExperimentStore] = None,
        account_id: str = ACCOUNT_ID,
        initial_capital: float = DEFAULT_INITIAL_CAPITAL,
        mode: str = "forward",
        latency_ms: float = DEFAULT_LATENCY_MS,
        slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
        tick_size: float = DEFAULT_TICK_SIZE,
        max_spread_bps: float = DEFAULT_MAX_SPREAD_BPS,
        max_quote_age_seconds: float = DEFAULT_MAX_QUOTE_AGE_SECONDS,
        risk_pct: float = 0.0025,
        max_position_pct: float = 0.15,
        max_positions: int = 4,
        max_per_sector: int = 2,
        max_entries_per_day: int = 8,
        entry_timeout_seconds: float = 10.0,
        daily_loss_limit_pct: float = 1.0,
        max_drawdown_pct: float = 5.0,
        sector_map: Optional[Dict[str, str]] = None,
        instrument_keys: Optional[Dict[str, str]] = None,
        liquidate_at: Optional[time] = None,
    ) -> None:
        self.ledger = ledger
        self.symbols = sorted({_clean(s) for s in symbols if str(s).strip()})
        self.strategy = strategy or DEFAULT_STRATEGY
        self.strategy_version = self.strategy.version or STRATEGY_VERSION
        self.evaluator = StrategyEvaluator(self.strategy)
        self.cost_model = cost_model or CostModel()
        self.calendar = calendar or get_default_calendar()
        self.clock = clock or (lambda: datetime.now(IST))
        self.alert_sink: AlertSink = alert_sink or log_alert
        self.store = store
        self.account_id = account_id
        self.initial_capital = float(initial_capital)
        self.mode = mode
        self.latency_seconds = max(0.0, float(latency_ms) / 1000.0)
        self.slippage_bps = float(slippage_bps)
        self.tick_size = float(tick_size)
        self.max_spread_bps = float(max_spread_bps)
        self.max_quote_age_seconds = float(max_quote_age_seconds)
        self.risk_pct = float(risk_pct)
        self.max_position_pct = float(max_position_pct)
        self.max_positions = int(max_positions)
        self.max_per_sector = int(max_per_sector)
        self.max_entries_per_day = int(max_entries_per_day)
        self.entry_timeout_seconds = float(entry_timeout_seconds)
        self.daily_loss_limit_pct = float(daily_loss_limit_pct)
        self.max_drawdown_pct = float(max_drawdown_pct)
        self.liquidate_at = liquidate_at
        self.sectors = dict(_default_sector_map())
        self.instrument_keys = dict(instrument_keys or {})
        if sector_map:
            self.sectors.update({_clean(k): v for k, v in sector_map.items()})

        now = _to_ist(self.clock())
        self.ledger.ensure_account(
            self.strategy_version,
            self.initial_capital,
            now=now,
            mode=mode,
            account_id=self.account_id,
        )
        self.ledger.record_parameters(
            self.strategy_version,
            {
                "strategy": self.strategy.to_dict(),
                "risk_budget_pct": self.risk_pct * 100.0,
                "max_position_pct": self.max_position_pct * 100.0,
                "max_positions": self.max_positions,
                "max_per_sector": self.max_per_sector,
                "max_entries_per_day": self.max_entries_per_day,
                "daily_loss_limit_pct": self.daily_loss_limit_pct,
                "max_drawdown_pct": self.max_drawdown_pct,
                "max_spread_bps": self.max_spread_bps,
                "latency_ms": self.latency_seconds * 1000.0,
                "slippage_bps": self.slippage_bps,
                "entry_timeout_seconds": self.entry_timeout_seconds,
                "tick_size": self.tick_size,
            },
            {
                "model": "costs.CostModel",
                "schedules": cost_model_dates(self.cost_model.schedules),
            },
            now=now,
            account_id=self.account_id,
        )
        self._session_date: Optional[date] = None
        self._day_str: Optional[str] = None
        self._plan: Optional[SessionPlan] = None
        self._quotes: Dict[str, Quote] = {}
        self._evaluated: Dict[str, Set[str]] = {}
        self._pending_orders: Dict[str, Dict[str, Any]] = {}
        self._order_position: Dict[str, str] = {}
        self._order_quote_seen: Dict[str, tuple] = {}
        self._entry_symbols: Set[str] = set()
        self._exit_triggered_for: Set[str] = set()
        self._daily_lock_recorded: Set[str] = set()
        self._last_snapshot_at: Optional[datetime] = None
        self.last_fills: List[FillOutcome] = []
        self.counters = {
            "bars_evaluated": 0,
            "signals_qualified": 0,
            "signals_rejected": 0,
            "orders_placed": 0,
            "fills": 0,
            "buy_fills": 0,
            "sell_fills": 0,
            "exits_triggered": 0,
            "entry_cancels": 0,
        }

    # ------------------------------------------------------------------
    # Alerts & helpers
    # ------------------------------------------------------------------
    def _now(self, now: Optional[datetime] = None) -> datetime:
        return _to_ist(now if now is not None else self.clock())

    def _emit(self, kind: str, detail: str, severity: str = "warning", symbol: Optional[str] = None, now: Optional[datetime] = None) -> None:
        when = self._now(now)
        alert = Alert(at=when, kind=kind, detail=detail, severity=severity)
        try:
            self.alert_sink(alert)
        except Exception:  # pragma: no cover
            logger.exception("alert sink failed")
        if self.store is not None:
            try:
                self.store.record_incident(kind, detail, symbol=symbol, at=when)
            except Exception:
                pass

    def sector_for(self, symbol: str) -> str:
        return self.sectors.get(_clean(symbol), "Unknown")

    def _load_runtime_state(self) -> None:
        self._pending_orders = {
            str(o["order_id"]): o for o in self.ledger.open_orders(account_id=self.account_id)
        }
        self._order_position = {}
        for order in self._pending_orders.values():
            if order.get("position_id"):
                self._order_position[str(order["order_id"])] = str(order["position_id"])

    # ------------------------------------------------------------------
    # Session lifecycle
    # ------------------------------------------------------------------
    def start_session(
        self,
        day: date,
        *,
        now: Optional[datetime] = None,
        plan: Optional[SessionPlan] = None,
    ) -> Dict[str, Any]:
        when = self._now(now)
        self._session_date = day
        self._day_str = day.isoformat()
        if plan is None:
            noon = datetime(day.year, day.month, day.day, 12, 0, tzinfo=IST)
            plan = build_session_plan(noon, self.calendar)
        self._plan = plan
        account = self.ledger.start_session(self._day_str, now=when, account_id=self.account_id)
        self._load_runtime_state()
        self._entry_symbols = set(
            self.ledger.entry_symbols_for_day(self._day_str, account_id=self.account_id)
        )
        if self._pending_orders:
            detail = ", ".join(
                "%s %s x%d (%s)"
                % (
                    o.get("symbol"),
                    o.get("side"),
                    int(o.get("quantity") or 0) - int(o.get("filled_quantity") or 0),
                    o.get("status"),
                )
                for o in self._pending_orders.values()
            )
            self._emit(
                "orders_recovered",
                "recovered %d pending order(s): %s" % (len(self._pending_orders), detail),
                "warning",
                now=when,
            )
        for pos in self.ledger.list_positions("OPEN", account_id=self.account_id):
            if str(pos.get("session_date")) == self._day_str:
                self._entry_symbols.add(_clean(pos["symbol"]))
        self._quotes = {}
        self._order_quote_seen = {}
        self._exit_triggered_for = set()
        unresolved = account.get("unresolved_positions") or []
        if unresolved or account.get("unresolved_flag"):
            detail = account.get("unresolved_detail") or "open positions from prior session"
            self._emit("unresolved_positions", "entries blocked: %s" % detail, "critical", now=when)
        self.ledger.snapshot_equity(session_date=self._day_str, now=when, account_id=self.account_id)
        self._last_snapshot_at = when
        return account

    def prime_history(self, aggregator: BarAggregator) -> int:
        """Mark currently loaded bars as seen so warm-up never triggers entries."""
        marked = 0
        for symbol in self.symbols:
            seen = self._evaluated.setdefault(symbol, set())
            for bar in aggregator.completed_bars(symbol):
                key = bar.start.isoformat()
                if key not in seen:
                    seen.add(key)
                    marked += 1
        return marked

    def end_session(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        when = self._now(now)
        self._cancel_entry_orders("session ended", now=when)
        open_exits = [
            o for o in self.ledger.open_orders(account_id=self.account_id)
            if str(o.get("side")).upper() == "SELL"
        ]
        if open_exits:
            detail = ", ".join(
                "%s %d/%d" % (
                    o["symbol"],
                    int(o.get("filled_quantity") or 0),
                    int(o.get("quantity") or 0),
                )
                for o in open_exits
            )
            self._emit(
                "exit_pending",
                "pending exit orders at session close: " + detail,
                "critical",
                now=when,
            )
        open_positions = self.ledger.list_positions("OPEN", account_id=self.account_id)
        if open_positions:
            detail = ", ".join("%s x%s" % (p["symbol"], p["quantity"]) for p in open_positions)
            self.ledger.set_unresolved(True, "unresolved positions at close: " + detail, now=when, account_id=self.account_id)
            self._emit(
                "unresolved_positions",
                "positions not closed by session end: " + detail,
                "critical",
                now=when,
            )
        else:
            self.ledger.set_unresolved(False, None, now=when, account_id=self.account_id)
        snapshot = self.ledger.snapshot_equity(session_date=self._day_str, now=when, account_id=self.account_id)
        metrics = self.ledger.portfolio_metrics(account_id=self.account_id)
        return {
            "session_date": self._day_str,
            "open_positions": len(open_positions),
            "unresolved": bool(open_positions),
            "metrics": metrics,
            "snapshot": snapshot,
            "counters": dict(self.counters),
        }

    # ------------------------------------------------------------------
    # Quotes and order execution
    # ------------------------------------------------------------------
    def _account(self) -> Dict[str, Any]:
        account = self.ledger.get_account(self.account_id)
        if account is None:
            raise LedgerError("experiment account missing")
        return account

    def on_quotes(
        self,
        quotes: Dict[str, Dict[str, Any]],
        *,
        received_at: Optional[datetime] = None,
        now: Optional[datetime] = None,
    ) -> List[FillOutcome]:
        when = self._now(now or received_at)
        outcomes: List[FillOutcome] = []
        normalized: List[Quote] = []
        for raw_symbol, raw in (quotes or {}).items():
            if isinstance(raw, Quote):
                quote = raw
                if quote.received_at is None:
                    quote.received_at = when
            elif isinstance(raw, dict):
                quote = quote_from_raw(raw.get("symbol") or raw_symbol, raw, when)
            else:
                continue
            previous = self._quotes.get(quote.symbol)
            if not quote.is_fresh(when, self.max_quote_age_seconds) or (
                previous and previous.timestamp > quote.timestamp
            ):
                continue
            self._quotes[quote.symbol] = quote
            normalized.append(quote)
        bids = {q.symbol: (q.bid, q.timestamp.timestamp()) for q in normalized if q.two_sided}
        if bids:
            self.ledger.mark_bids(bids, self.account_id)

        # Persisted controls take effect before any pending entry can fill on
        # this poll: pause/lock cancel unfilled entries, flatten-lock also
        # submits exits for open positions immediately.
        account_state = self._account()
        day_str = self._day_str or when.date().isoformat()
        if account_state.get("flatten_locked"):
            self._flatten_all("FLATTEN_AND_LOCK", when)
        elif account_state.get("paused_entries") or account_state.get("unresolved_flag"):
            self._cancel_entry_orders("entries paused", when)
        elif account_state.get("daily_lock_date") == day_str:
            self._cancel_entry_orders("daily loss lock", when)

        self._check_portfolio_risk(when)
        for quote in normalized:
            self._check_quote_exit_triggers(quote, when)
            self._process_orders_for_symbol(quote, when, outcomes)
        if outcomes:
            self.ledger.mark_bids(bids, self.account_id)
        # Trigger protective exits on every fresh valid quote after fills.
        for quote in normalized:
            self._check_quote_exit_triggers(quote, when)
        if outcomes:
            self.ledger.update_peak(self.ledger.portfolio_metrics(account_id=self.account_id)["equity"], now=when, account_id=self.account_id)
        self._check_portfolio_risk(when)
        return outcomes

    def _process_orders_for_symbol(self, quote: Quote, when: datetime, outcomes: List[FillOutcome]) -> None:
        orders = [
            o for o in list(self._pending_orders.values())
            if _clean(o["symbol"]) == quote.symbol
        ]
        orders.sort(key=lambda o: float(o.get("created_at") or 0.0))
        for order in orders:
            order_id = str(order["order_id"])
            if order_id not in self._pending_orders:
                continue
            # Entry orders expire after the configured timeout.
            expires_at = order.get("expires_at")
            if order.get("side") == "BUY" and expires_at is not None and when.timestamp() >= float(expires_at):
                self._cancel_order(order_id, "entry timeout expired", "EXPIRED", when)
                continue
            if not quote.is_fresh(when, self.max_quote_age_seconds):
                continue
            if not quote.two_sided or not opposite_depth_available(quote):
                continue
            if quote.timestamp.timestamp() < float(order["created_at"]) + self.latency_seconds:
                continue
            identity = quote.identity()
            if self._order_quote_seen.get(order_id) == identity:
                continue
            side = str(order["side"]).upper()
            remaining = int(order["quantity"]) - int(order["filled_quantity"])
            available = int(math.floor(quote.ask_qty if side == "BUY" else quote.bid_qty))
            if available <= 0:
                continue
            qty = min(remaining, available)
            if qty <= 0:
                continue
            fill_price = fill_price_for_side(quote, side, self.slippage_bps, self.tick_size)
            if fill_price is None or fill_price <= 0:
                continue
            base_price = float(quote.ask if side == "BUY" else quote.bid)  # type: ignore[arg-type]
            position_id = self._order_position.get(order_id) or order.get("position_id")

            trade_date = self._session_date or quote.timestamp.date()
            # Recheck the whole order, including any fills before a restart.
            if side == "BUY":
                if quote.spread_bps() > self.max_spread_bps:
                    continue
                metrics = self.ledger.portfolio_metrics(account_id=self.account_id)
                equity = max(float(metrics.get("equity", 0.0)), 0)
                max_value = equity * self.max_position_pct
                existing = None
                if position_id:
                    for p in self.ledger.list_positions("OPEN", account_id=self.account_id):
                        if p["position_id"] == position_id:
                            existing = p
                            break
                existing_value = float(existing["entry_price"]) * int(existing["quantity"]) if existing else 0.0
                cap_qty = int(math.floor(max(0.0, max_value - existing_value) / fill_price))
                if cap_qty < qty:
                    qty = cap_qty
                if qty <= 0:
                    self._cancel_order(order_id, "position value cap recheck rejected fill", "CANCELLED", when)
                    self._emit("fill_rejected", "%s entry skipped: 15%% position cap at fill" % quote.symbol, "warning", quote.symbol, when)
                    continue

                detail = order.get("detail") or {}
                risk_per_share = float(detail.get("risk_per_share") or 0.0)
                account = self.ledger.get_account(self.account_id)
                budget = account["start_of_day_equity"] * self.risk_pct
                prior = int(order["filled_quantity"])
                prior_cost = prior * float(order["avg_fill_price"] or 0)
                prior_slip = self.ledger.order_slippage(order_id) if prior else 0
                while qty > 0:
                    average = (prior_cost + fill_price * qty) / (prior + qty)
                    risk = entry_risk(
                        self.cost_model, trade_date, prior + qty, average, risk_per_share,
                        prior_slip + abs(fill_price - base_price) * qty, self.slippage_bps, self.tick_size,
                    )
                    if 0 < risk_per_share and risk <= budget + 1e-9:
                        break
                    qty -= 1
                if not qty:
                    self._cancel_order(order_id, "risk budget rejected fill", "CANCELLED", when)
                    self._emit("fill_rejected", "Entry exceeds risk budget", "warning", quote.symbol, when)
                    continue

            charges = self.cost_model.incremental(
                side, fill_price, qty, trade_date,
                int(order["filled_quantity"]), float(order["avg_fill_price"] or 0),
            )
            fees = charges.total
            slippage_cost = abs(fill_price - base_price) * qty
            spec: Dict[str, Any] = {}
            if side == "BUY":
                spec = {
                    "strategy_version": detail.get("strategy_version") or self.strategy_version,
                    "sector": detail.get("sector") or self.sector_for(order["symbol"]),
                    "session_date": detail.get("session_date") or self._day_str,
                    "risk_per_share": risk_per_share,
                    "stop": fill_price - risk_per_share,
                    "target": fill_price + 2 * risk_per_share,
                    "detail": {
                        "decision_id": order.get("decision_id"),
                        "entry_bar": detail.get("entry_bar"),
                        "decision_close": detail.get("close"),
                        "adx": detail.get("adx"),
                        "spread_bps": detail.get("spread_bps"),
                    },
                }
            else:
                spec = {}
            try:
                fill, created = self.ledger.record_fill(
                    order_id,
                    quantity=qty,
                    price=fill_price,
                    fees=fees,
                    slippage_cost=slippage_cost,
                    quote_timestamp=quote.timestamp.isoformat(),
                    fill_key=f"{order_id}|{quote.timestamp.isoformat()}",
                    filled_at=when,
                    position_id=position_id,
                    position_spec=spec,
                    detail={
                        "decision_id": order.get("decision_id"),
                        "exit_reason": (order.get("detail") or {}).get("exit_reason"),
                        "trigger_price": (order.get("detail") or {}).get("trigger_price"),
                        "bid": quote.bid,
                        "ask": quote.ask,
                        "displayed_qty": available,
                        "charges": charges.to_dict(),
                        "base_price": base_price,
                    },
                    account_id=self.account_id,
                )
            except InsufficientFundsError as exc:
                self._cancel_order(order_id, "insufficient cash at fill: %s" % exc, "CANCELLED", when)
                self._emit("fill_rejected", "%s %s fill rejected: %s" % (quote.symbol, side, exc), "critical", quote.symbol, when)
                continue
            except LedgerError as exc:
                self._cancel_order(order_id, "fill rejected: %s" % exc, "CANCELLED", when)
                self._emit("fill_rejected", "%s %s fill rejected: %s" % (quote.symbol, side, exc), "warning", quote.symbol, when)
                continue

            self._order_quote_seen[order_id] = identity
            if side == "BUY":
                self._order_position[order_id] = str(fill["position_id"])
                position_id = str(fill["position_id"])
                # For subsequent partial fills, attach the position to the order.
                if not order.get("position_id"):
                    order["position_id"] = position_id
            updated = self.ledger.get_order(order_id)
            if updated is not None:
                self._pending_orders[order_id] = updated
            if (
                side == "SELL"
                and updated is not None
                and updated.get("status") == "PARTIAL"
            ):
                remaining = int(updated["quantity"]) - int(updated["filled_quantity"])
                self._emit(
                    "exit_pending",
                    "%s SELL partial fill %d/%d; %d share(s) remain pending"
                    % (
                        quote.symbol,
                        int(updated.get("filled_quantity") or 0),
                        int(updated.get("quantity") or 0),
                        remaining,
                    ),
                    "warning",
                    quote.symbol,
                    when,
                )
            if created:
                self.counters["fills"] += 1
                if side == "BUY":
                    self.counters["buy_fills"] += 1
                else:
                    self.counters["sell_fills"] += 1
                self.last_fills.append(
                    FillOutcome(
                        order_id=order_id,
                        symbol=quote.symbol,
                        side=side,
                        quantity=qty,
                        price=fill_price,
                        fees=fees,
                        position_id=position_id,
                        created=True,
                    )
                )
                outcomes.append(self.last_fills[-1])
                self._emit(
                    "fill",
                    "%s %s %d @ %.2f (fees ₹%.2f)" % (side, quote.symbol, qty, fill_price, fees),
                    "info",
                    quote.symbol,
                    when,
                )
            if updated is not None and updated.get("status") in ("FILLED", "CANCELLED", "EXPIRED"):
                self._pending_orders.pop(order_id, None)
                self._order_quote_seen.pop(order_id, None)
                if side == "BUY" and updated.get("status") == "FILLED":
                    self._order_position.pop(order_id, None)

    def _cancel_order(self, order_id: str, reason: str, status: str, now: datetime) -> None:
        order = self._pending_orders.get(order_id)
        if order is None:
            return
        position_id = self._order_position.get(order_id) or order.get("position_id")
        had_partial = int(order.get("filled_quantity") or 0) > 0
        self.ledger.cancel_order(order_id, reason=reason, status=status, now=now)
        self._pending_orders.pop(order_id, None)
        self._order_quote_seen.pop(order_id, None)
        if str(order.get("side")).upper() == "BUY":
            self.counters["entry_cancels"] += 1
            if had_partial and position_id:
                self._emit(
                    "entry_partial_cancelled",
                    "%s entry remainder cancelled (%s); partial position protected" % (order["symbol"], reason),
                    "warning",
                    order["symbol"],
                    now,
                )
            else:
                self._emit(
                    "entry_cancelled",
                    "%s entry order cancelled: %s" % (order["symbol"], reason),
                    "warning",
                    order["symbol"],
                    now,
                )
        else:
            self._emit(
                "exit_pending",
                "%s exit remainder remains pending after %s" % (order["symbol"], reason),
                "warning",
                order["symbol"],
                now,
            )

    def _cancel_entry_orders(self, reason: str, now: datetime, status: str = "CANCELLED") -> None:
        for order_id, order in list(self._pending_orders.items()):
            if str(order.get("side")).upper() == "BUY":
                self._cancel_order(order_id, reason, status, now)

    # ------------------------------------------------------------------
    # Protective exits
    # ------------------------------------------------------------------
    def _has_pending_exit(self, position_id: str) -> bool:
        for order in self._pending_orders.values():
            if str(order.get("side")).upper() == "SELL" and order.get("position_id") == position_id:
                return True
        return False

    def _create_exit_order(
        self,
        position: Dict[str, Any],
        *,
        reason: str,
        reference_price: float,
        now: datetime,
        bar_start: Optional[str] = None,
        trigger_price: Optional[float] = None,
        detail_extra: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        position_id = str(position["position_id"])
        if self._has_pending_exit(position_id):
            return None
        if int(position.get("quantity") or 0) <= 0:
            return None
        symbol = _clean(position["symbol"])
        for oid, pending in list(self._pending_orders.items()):
            if pending["side"] == "BUY" and pending["symbol"] == symbol:
                self._cancel_order(oid, "protective exit triggered", "CANCELLED", now)
        moment = now
        key_bar = bar_start or moment.isoformat()
        detail = {
            "exit_reason": reason,
            "trigger_price": trigger_price,
            "entry_price": float(position["entry_price"]),
            "stop": float(position["stop"]),
            "target": float(position["target"]),
        }
        if detail_extra:
            detail.update(detail_extra)
        decision_id, created = self.ledger.record_decision(
            strategy_version=self.strategy_version,
            session_date=self._day_str or moment.date().isoformat(),
            bar_start=key_bar,
            bar_end=None,
            symbol=symbol,
            sector=position.get("sector") or self.sector_for(symbol),
            action="EXIT",
            status="TRIGGERED",
            reason=reason,
            qualified=True,
            close=reference_price,
            indicators={},
            checks={},
            sizing={"quantity": int(position["quantity"])},
            detail=detail,
            now=moment,
            account_id=self.account_id,
        )
        order = self.ledger.create_order(
            symbol=symbol,
            side="SELL",
            quantity=int(position["quantity"]),
            reference_price=float(reference_price),
            decision_id=decision_id,
            position_id=position_id,
            reason=reason,
            detail=detail,
            now=moment,
            account_id=self.account_id,
        )
        self._pending_orders[str(order["order_id"])] = order
        self.counters["exits_triggered"] += 1
        self._emit(
            "exit_triggered",
            "%s exit triggered (%s) qty=%d trigger=%.2f"
            % (symbol, reason, int(position["quantity"]), float(trigger_price if trigger_price is not None else reference_price)),
            "warning",
            symbol,
            moment,
        )
        return order

    def _check_quote_exit_triggers(self, quote: Quote, when: datetime) -> None:
        if not quote.is_fresh(when, self.max_quote_age_seconds):
            return
        if not quote.two_sided or quote.bid is None or quote.bid <= 0:
            return
        bid = float(quote.bid)
        for position in self.ledger.list_positions("OPEN", account_id=self.account_id):
            if _clean(position["symbol"]) != quote.symbol:
                continue
            pos_id = str(position["position_id"])
            if self._has_pending_exit(pos_id):
                continue
            if bid <= float(position["stop"]):
                self._create_exit_order(
                    position,
                    reason="STOP_LOSS",
                    reference_price=bid,
                    now=when,
                    bar_start=quote.timestamp.isoformat(),
                    trigger_price=float(position["stop"]),
                    detail_extra={"bid": bid, "stop": float(position["stop"])},
                )
            elif bid >= float(position["target"]):
                self._create_exit_order(
                    position,
                    reason="TARGET",
                    reference_price=bid,
                    now=when,
                    bar_start=quote.timestamp.isoformat(),
                    trigger_price=float(position["target"]),
                    detail_extra={"bid": bid, "target": float(position["target"])},
                )

    def _flatten_all(self, reason: str, now: datetime, *, cancel_entries: bool = True) -> int:
        if cancel_entries:
            self._cancel_entry_orders(reason, now)
        created = 0
        for position in self.ledger.list_positions("OPEN", account_id=self.account_id):
            symbol = _clean(position["symbol"])
            quote = self._quotes.get(symbol)
            if quote is not None and quote.bid and quote.bid > 0:
                reference = float(quote.bid)
            else:
                reference = float(position.get("last_price") or position["entry_price"])
            order = self._create_exit_order(
                position,
                reason=reason,
                reference_price=reference,
                now=now,
                bar_start=("flatten:%s:%s" % (reason, now.isoformat())),
                trigger_price=None,
                detail_extra={"reference_bid": quote.bid if quote else None},
            )
            if order is not None:
                created += 1
        return created

    # ------------------------------------------------------------------
    # Cycle maintenance, risk controls, bar evaluation
    # ------------------------------------------------------------------
    def on_cycle(
        self,
        now: Optional[datetime] = None,
        aggregator: Optional[BarAggregator] = None,
    ) -> None:
        when = self._now(now)
        if self._day_str is None:
            day = when.date()
            self.start_session(day, now=when)
        # Expire unfilled entry orders.
        for order_id, order in list(self._pending_orders.items()):
            if str(order.get("side")).upper() != "BUY":
                continue
            expires = order.get("expires_at")
            if expires is not None and when.timestamp() >= float(expires):
                self._cancel_order(order_id, "entry timeout expired", "EXPIRED", when)
        account = self._account()
        if account.get("flatten_locked"):
            self._flatten_all("FLATTEN_AND_LOCK", when)
        elif account.get("paused_entries"):
            self._cancel_entry_orders("entries paused", when)
        if account.get("daily_lock_date") == self._day_str:
            self._cancel_entry_orders("daily loss lock", when)

        plan = self._plan
        square_off_at = plan.square_off_at if plan is not None else None
        session_end = plan.session_end if plan is not None else None
        if square_off_at is not None and when >= square_off_at:
            self._cancel_entry_orders("square-off 15:15", when)
            self._flatten_all("TIME_EXIT", when, cancel_entries=False)
        if aggregator is not None and self._session_date is not None:
            self._evaluate_new_bars(when, aggregator)
        self._check_portfolio_risk(when)
        if session_end is not None and when >= session_end:
            self._cancel_entry_orders("session closed", when)

    def _check_portfolio_risk(self, when: datetime) -> None:
        account = self._account()
        metrics = self.ledger.portfolio_metrics(account_id=self.account_id)
        equity = float(metrics.get("equity", 0.0))
        peak = max(float(account.get("peak_equity") or 0.0), equity)
        self.ledger.update_peak(peak, now=when, account_id=self.account_id)
        day_str = self._day_str or when.date().isoformat()
        start_equity = float(account.get("start_of_day_equity") or self.initial_capital)
        daily_pnl = equity - start_equity
        if self.daily_loss_limit_pct > 0 and start_equity > 0:
            threshold = -abs(self.daily_loss_limit_pct) / 100.0 * start_equity
            if daily_pnl <= threshold and account.get("daily_lock_date") != day_str:
                self.ledger.set_daily_lock(day_str, now=when, account_id=self.account_id)
                self._daily_lock_recorded.add(day_str)
                self._emit(
                    "risk_daily_loss_lock",
                    "daily P&L %.2f reached %.2f%% lock; entries cancelled and positions flattened"
                    % (daily_pnl, daily_pnl / start_equity * 100.0),
                    "critical",
                    now=when,
                )
                self._flatten_all("DAILY_LOSS_LOCK", when)
        if self.max_drawdown_pct > 0 and peak > 0:
            drawdown_pct = (equity - peak) / peak * 100.0
            if drawdown_pct <= -abs(self.max_drawdown_pct) and not account.get("paused_entries"):
                self.ledger.set_control(
                    "pause_entries",
                    True,
                    "risk_engine",
                    "%.2f%% drawdown from peak equity" % drawdown_pct,
                    now=when,
                    account_id=self.account_id,
                )
                self._cancel_entry_orders("5% drawdown pause", when)
                self._emit(
                    "risk_drawdown_pause",
                    "drawdown %.2f%% reached limit; entries paused pending review" % drawdown_pct,
                    "critical",
                    now=when,
                )

    def _evaluate_new_bars(self, when: datetime, aggregator: BarAggregator) -> None:
        assert self._session_date is not None
        day = self._session_date
        day_str = self._day_str or day.isoformat()
        new_by_symbol: Dict[str, Bar] = {}
        evals: Dict[str, Any] = {}
        for symbol in self.symbols:
            bars = aggregator.completed_bars(symbol)
            if not bars:
                continue
            seen = self._evaluated.setdefault(symbol, set())
            latest = bars[-1]
            key = latest.start.isoformat()
            if key in seen:
                continue
            if not latest.is_complete:
                continue
            # Only process bars from this session that have completed.
            if latest.start.date() != day or latest.end > when:
                continue
            if not bars:
                continue
            seen.add(key)
            new_by_symbol[symbol] = latest
            evals[symbol] = self.evaluator.evaluate(symbol, bars, session_date=day)
        if not new_by_symbol:
            return

        # Bar-based exits first (trend breaks) then evaluate entries.
        for symbol, bar in new_by_symbol.items():
            position = next(
                (p for p in self.ledger.list_positions("OPEN", account_id=self.account_id)
                 if _clean(p["symbol"]) == symbol and str(p.get("session_date")) == day_str),
                None,
            )
            if position is None:
                continue
            ev = evals.get(symbol)
            if ev is None:
                continue
            ema9 = ev.indicators.get("ema9")
            ema21 = ev.indicators.get("ema21")
            vwap_v = ev.indicators.get("session_vwap")
            trend_break = (
                (vwap_v is not None and ev.close < vwap_v)
                or (ema9 is not None and ema21 is not None and ema9 < ema21)
            )
            if trend_break and not self._has_pending_exit(str(position["position_id"])):
                reason = "TREND_EXIT"
                exit_detail = {"vwap": vwap_v, "ema9": ema9, "ema21": ema21, "close": ev.close}
                self._create_exit_order(
                    position,
                    reason=reason,
                    reference_price=ev.close,
                    now=when,
                    bar_start=ev.bar_start,
                    trigger_price=ev.close,
                    detail_extra=exit_detail,
                )

        # Entry evaluation only on completed bars ending in the entry window.
        candidates: List[Dict[str, Any]] = []
        for symbol, bar in new_by_symbol.items():
            if not self.evaluator.in_entry_window(bar.end):
                continue
            ev = evals.get(symbol)
            if ev is None:
                continue
            self.counters["bars_evaluated"] += 1
            if self.ledger.decision_exists(
                strategy_version=self.strategy_version,
                session_date=day_str,
                bar_start=ev.bar_start,
                symbol=symbol,
                action="ENTRY",
                account_id=self.account_id,
            ):
                continue
            base_payload = dict(
                strategy_version=self.strategy_version,
                session_date=day_str,
                bar_start=ev.bar_start,
                bar_end=ev.bar_end,
                symbol=symbol,
                sector=self.sector_for(symbol),
                action="ENTRY",
                qualified=ev.qualified,
                close=ev.close,
                atr=ev.atr,
                indicators=ev.indicators,
                checks=ev.checks,
                now=when,
                account_id=self.account_id,
            )
            if not ev.qualified:
                self.counters["signals_rejected"] += 1
                self.ledger.record_decision(
                    **base_payload,
                    status="REJECTED_SIGNAL",
                    reason="; ".join(ev.reasons) or "signal conditions not met",
                    detail={"reasons": ev.reasons, "missing_inputs": ev.missing_inputs, "trigger_pass": ev.trigger_pass},
                )
                continue
            quote = self._quotes.get(symbol)
            if quote is None:
                self.ledger.record_decision(
                    **base_payload,
                    status="SKIPPED",
                    reason="no fresh two-sided quote",
                    detail={"check": "quote_missing"},
                )
                continue
            if not quote.is_fresh(when, self.max_quote_age_seconds):
                self.ledger.record_decision(
                    **base_payload,
                    status="SKIPPED",
                    reason="quote stale (%s)" % quote.timestamp.isoformat(),
                    detail={"quote": quote.to_dict()},
                )
                continue
            if not quote.two_sided:
                self.ledger.record_decision(
                    **base_payload,
                    status="SKIPPED",
                    reason="two-sided depth unavailable",
                    detail={"quote": quote.to_dict()},
                )
                continue
            spread_bps = quote.spread_bps()
            if spread_bps is None or spread_bps > self.max_spread_bps:
                self.ledger.record_decision(
                    **base_payload,
                    status="SKIPPED",
                    reason="spread %.2f bps exceeds limit %.2f" % (spread_bps or 0.0, self.max_spread_bps),
                    spread_bps=spread_bps,
                    detail={"quote": quote.to_dict()},
                )
                continue
            self.counters["signals_qualified"] += 1
            candidates.append({
                "symbol": symbol,
                "eval": ev,
                "quote": quote,
                "spread_bps": float(spread_bps),
                "adx": float(ev.indicators.get("adx14") or 0.0),
                "base": base_payload,
            })

        # Rank by narrowest spread, then highest ADX, then instrument ID.
        candidates.sort(key=lambda c: (c["spread_bps"], -c["adx"],
                                       self.instrument_keys.get(c["symbol"], c["symbol"])))
        for cand in candidates:
            self._try_place_entry(cand, when, aggregator)
        self.ledger.update_peak(self.ledger.portfolio_metrics(account_id=self.account_id)["equity"], now=when, account_id=self.account_id)
        if self._last_snapshot_at is None or (when - self._last_snapshot_at).total_seconds() >= 60:
            self.ledger.snapshot_equity(session_date=day_str, now=when, account_id=self.account_id)
            self._last_snapshot_at = when

    def _entry_block_reason(self, account: Dict[str, Any], day_str: str) -> Optional[str]:
        if self.mode == "validation":
            return "data validation only; trading disabled"
        if account.get("flatten_locked"):
            return "flatten and lock active"
        if account.get("paused_entries"):
            return "entries paused"
        if account.get("daily_lock_date") == day_str:
            return "daily loss lock active"
        if account.get("unresolved_flag"):
            return "unresolved position from prior session: %s" % (account.get("unresolved_detail") or "unresolved")
        return None

    def _try_place_entry(self, cand: Dict[str, Any], when: datetime, aggregator: BarAggregator) -> None:
        symbol = cand["symbol"]
        ev = cand["eval"]
        quote: Quote = cand["quote"]
        base = cand["base"]
        day_str = self._day_str or when.date().isoformat()
        account = self._account()
        reason = self._entry_block_reason(account, day_str)
        if not self._plan or not self._plan.entries_allowed or when.date() != self._session_date:
            reason = "session closed for entries"
        elif not aggregator.is_warmed_up(symbol, required=200):
            reason = "insufficient warm-up"
        elif when.time() >= NO_ENTRY_AFTER or (when - datetime.fromisoformat(ev.bar_end)).total_seconds() > self.max_quote_age_seconds:
            reason = "late scan; retrospective entries disabled"
        positions = self.ledger.list_positions("OPEN", account_id=self.account_id)
        pending_buys = [o for o in self._pending_orders.values() if str(o.get("side")).upper() == "BUY"]
        if reason is None:
            if symbol in self._entry_symbols:
                reason = "one entry per symbol per day (symbol already entered)"
            elif any(_clean(p["symbol"]) == symbol for p in positions):
                reason = "position already open for symbol"
            elif int(account.get("entries_today") or 0) >= self.max_entries_per_day:
                reason = "max entries per day reached (%d)" % self.max_entries_per_day
            elif len(positions) + len(pending_buys) >= self.max_positions:
                reason = "max open/reserved positions reached (%d)" % self.max_positions
            else:
                sector = cand["base"].get("sector") or self.sector_for(symbol)
                sector_count = sum(
                    1 for p in positions if (p.get("sector") or self.sector_for(p["symbol"])) == sector
                ) + sum(
                    1 for o in pending_buys if (o.get("detail") or {}).get("sector") == sector
                )
                if sector_count >= self.max_per_sector:
                    reason = "max positions per sector reached (%s)" % sector
        if reason is not None:
            self.ledger.record_decision(
                **base,
                status="SKIPPED",
                reason=reason,
                spread_bps=cand["spread_bps"],
                detail={"check": "portfolio_or_control", "spread_bps": cand["spread_bps"], "adx": cand["adx"]},
            )
            return

        bars = aggregator.completed_bars(symbol)
        if not bars:
            return
        latest_volume = float(bars[-1].volume)
        free_cash = float(account["cash"]) - float(account.get("reserved_cash") or 0.0)
        reference_price = float(quote.ask or ev.close)
        sizing = size_position(
            start_equity=float(account.get("start_of_day_equity") or self.initial_capital),
            price=reference_price,
            atr=float(ev.atr or 0.0),
            prev_bar_volume=latest_volume,
            trade_date=self._session_date or when.date(),
            cost_model=self.cost_model,
            risk_pct=self.risk_pct,
            max_position_pct=self.max_position_pct,
            slippage_bps=self.slippage_bps,
            tick_size=self.tick_size,
            available_cash=free_cash,
        )
        if not sizing.ok:
            self.ledger.record_decision(
                **base,
                status="SKIPPED",
                reason="sizing rejected: %s" % sizing.reason,
                spread_bps=cand["spread_bps"],
                sizing=sizing.to_dict(),
                detail={"quote": quote.to_dict()},
            )
            return
        qty = int(sizing.quantity)
        estimated = adverse_tick_round(reference_price * (1 + self.slippage_bps / 10000), "BUY", self.tick_size)
        buy_fees_est = self.cost_model.total("BUY", estimated, qty, self._session_date or when.date())
        reserve = qty * estimated + buy_fees_est
        expires_at = when + timedelta(seconds=self.entry_timeout_seconds)
        detail = {
            "risk_per_share": sizing.risk_per_share,
            "sector": base.get("sector") or self.sector_for(symbol),
            "session_date": day_str,
            "strategy_version": self.strategy_version,
            "entry_bar": ev.bar_start,
            "close": ev.close,
            "adx": cand["adx"],
            "spread_bps": cand["spread_bps"],
            "quote": quote.to_dict(),
            "reference_price": reference_price,
            "sizing": sizing.to_dict(),
        }
        decision_id, created = self.ledger.record_decision(
            **base,
            status="ORDER_PLACED",
            reason="qualified and sized",
            spread_bps=cand["spread_bps"],
            sizing=sizing.to_dict(),
            detail=detail,
        )
        if not created:
            return
        order = self.ledger.create_order(
            symbol=symbol,
            side="BUY",
            quantity=qty,
            reference_price=reference_price,
            decision_id=decision_id,
            expires_at=expires_at,
            reason="entry",
            reserved_cash=reserve,
            detail=detail,
            now=when,
            account_id=self.account_id,
        )
        self.ledger.increment_entries_today(now=when, account_id=self.account_id)
        self._entry_symbols.add(symbol)
        self._pending_orders[str(order["order_id"])] = order
        self.counters["orders_placed"] += 1
        self._emit(
            "entry_order",
            "%s BUY %d limit-ready qty (ref %.2f, stop=%.2f, target=%.2f, ATR=%.2f)"
            % (
                symbol, qty, reference_price,
                sizing.stop_reference, sizing.target_reference, float(ev.atr or 0.0),
            ),
            "info",
            symbol,
            when,
        )
