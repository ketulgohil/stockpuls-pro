"""Isolated, long-only intraday paper trial driven by the existing signal engines."""

import hashlib
import json
import logging
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from core.indicators import compute_indicator_snapshot
from core.execution_policy import (
    ExecutionPolicyError,
    calculate_execution_size,
    calculate_fill_price,
    calculate_transaction_costs,
    validate_quote,
)
from core.intraday.confirmations import REWARD_RISK, eligible_adapters, is_watch_only
from core.intraday.daily_discovery import DailyDiscovery, preceding_session
from core.intraday.indicator_rules import (
    DEFAULT_STRATEGY_TEMPLATES,
    SELECTION_MODES,
    compute_trailing_stop,
    default_strategy_configs,
    detect_market_regime,
    evaluate_indicator_exits,
    evaluate_strategy_entry,
    select_strategies_for_regime,
)
from core.intraday.orb import ORBScanner
from core.intraday.paper_trading import PaperTradingDesk, guarded_mutation, validate_paper_account
from core.state_store import (
    ExecutionSuspendedError, IdempotencyConflictError, PaperExecutionControl, PersistenceError, _db_enabled,
)
from contextlib import contextmanager
from core.intraday.review_history import ReviewHistory
from core.intraday.portfolio_risk import (
    compute_portfolio_risk_summary,
    normalize_quote_timestamp,
)
from core.intraday.risk_engine import default_risk_config, validate_risk_checks
from core.intraday.signals import ConfluenceSignalEngine
from core.strategy_lab.eligibility import (
    compute_config_hash,
    evaluate_trial_strategy_eligibility,
    is_shadow_only_strategy,
    resolve_approver,
)
from core.strategy_lab.indicators import compute_agp123r_approx, compute_atr
from core.trader_core.calendar import IST
from core.upstox.stream import quote_trade_time

STARTING_CAPITAL = 50_000
MAX_ENTRIES: int | None = None  # None = no entry cap; trade until available cash runs out
POSITION_CAP = STARTING_CAPITAL * 0.15
BAR = timedelta(minutes=5)
MIN_STOP_PCT = 0.0025  # 0.25% minimum stop distance to avoid noise-tight setups
MIN_TARGET_COST_MULTIPLE = 2.5  # expected gross target profit must exceed 2.5x estimated costs

STRATEGY_LABELS = {
    "orb": "Opening range breakout",
    "confluence": "Confluence",
    "breakout_20d": "20-session breakout",
    "reclaim_ma20": "MA20 reclaim",
    "bull_flag": "Bull flag",
    "oversold_bounce": "Oversold bounce",
    "agp123r": "AGP123R 1-2-3 Reversal Map (Approx)",
    **{k: v["label"] for k, v in DEFAULT_STRATEGY_TEMPLATES.items()},
}
# The baseline rules have a live track record. New daily-confirmation and
# indicator-driven strategies stay on shadow mode until reviewed and enabled.
DEFAULT_STRATEGY_MODES = {
    "orb": "live",
    "confluence": "live",
    "breakout_20d": "shadow",
    "reclaim_ma20": "shadow",
    "bull_flag": "shadow",
    "oversold_bounce": "shadow",
    "agp123r": "shadow",
    **{k: "shadow" for k in DEFAULT_STRATEGY_TEMPLATES},
}
STRATEGY_MODES = ("shadow", "live")
MAX_DECISION_LOG = 200
PAPER_TRIAL_SNAPSHOT_INTERVAL_SECONDS = 300
_VOLATILE_STATE_KEYS = {
    "last_scan", "status", "candidates", "decision_log",
    "market_regimes", "cooldowns", "correlation_returns",
}
_MARK_TO_MARKET_POSITION_FIELDS = ("current_price", "unrealized_pnl")
logger = logging.getLogger("paper_trial")


def _state_fingerprint(value):
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _load_video_watchlist():
    """Return set of NSE symbols mentioned in Strategy Lab videos for next-day review."""
    from core.state_store import load_state
    data = load_state("video_watchlist", fallback_path=Path("data/video_watchlist.json"), default=dict)
    if isinstance(data, dict) and isinstance(data.get("symbols"), dict):
        return {sym.upper().removesuffix(".NS") for sym in data["symbols"]}
    return set()


def _volume_ratio(bars):
    """Latest completed bar volume divided by recent average (up to 20 bars)."""
    if not bars:
        return 0.0
    recent = bars[-20:]
    volumes = [max(0.0, float(b.get("volume") or 0.0)) for b in recent]
    avg = sum(volumes) / len(volumes) if volumes else 0.0
    if avg <= 0:
        return 0.0
    return volumes[-1] / avg


AGP123R_REWARD_RISK = 3.0
AGP123R_INVALIDATION_BUFFER_ATR = 0.15


def _evaluate_agp123r_bullish_retest(bars):
    """Run approximate AGP123R on completed 5m bars and return a bullish retest on the latest bar."""
    if not bars or len(bars) < 15:
        return None
    formatted = [
        {
            "time": b["timestamp"],
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
            "volume": max(0.0, float(b.get("volume") or 0.0)),
        }
        for b in bars
    ]
    latest_time = formatted[-1]["time"]
    try:
        result = compute_agp123r_approx(formatted)
    except Exception:
        return None
    retests = [
        sig for sig in result.get("signals", [])
        if sig.get("signal_kind") == "retest"
        and sig.get("direction") == "bullish"
        and sig.get("confirmed_at") == latest_time
    ]
    if not retests:
        return None
    sig = retests[-1]
    meta = sig.get("metadata") or {}
    structure_id = meta.get("structure_id")
    structure = next((s for s in result.get("structures", []) if s.get("id") == structure_id), None)
    entry = float(sig["price"])
    atrs = compute_atr(formatted, length=14, smoothing="wilder")
    latest_atr = float(atrs[-1]) if atrs and atrs[-1] is not None and math.isfinite(atrs[-1]) else 0.0
    inv_buffer = AGP123R_INVALIDATION_BUFFER_ATR * latest_atr
    stop = None
    if structure:
        p3 = (structure.get("p3") or {}).get("price")
        p1 = (structure.get("p1") or {}).get("price")
        candidate_stop = p3 if p3 and p3 < entry else p1
        if candidate_stop and 0 < float(candidate_stop) - inv_buffer < entry:
            stop = float(candidate_stop) - inv_buffer
    if stop is None:
        stop = entry * 0.985
    target = entry + AGP123R_REWARD_RISK * (entry - stop)
    return {
        "strategy": "agp123r",
        "strategy_version": "agp123r-approx-v1",
        "bar_time": latest_time,
        "entry_price": entry,
        "stop_loss": stop,
        "target_1": target,
        "reward_risk": AGP123R_REWARD_RISK,
        "evidence": {
            "structure_id": structure_id,
            "break_time": meta.get("break_time"),
            "reward_risk": AGP123R_REWARD_RISK,
            "invalidation_buffer_atr": AGP123R_INVALIDATION_BUFFER_ATR,
            "fidelity": "approximate",
        },
    }


def _fresh_quotes(quotes, now, start):
    fresh = {}
    for symbol, quote in quotes.items():
        if ("." in symbol and not symbol.endswith(".NS")) or symbol.startswith("^"):
            continue
        if not symbol or not isinstance(quote, dict):
            continue
        try:
            candidate = dict(quote)
            clean_symbol = symbol.removesuffix(".NS")
            candidate.setdefault("symbol", clean_symbol)
            normalized = validate_quote(candidate, now, 90.0)
            when = quote_trade_time(candidate.get("last_trade_time", candidate.get("provider_timestamp")))
        except (ExecutionPolicyError, TypeError, ValueError, OverflowError):
            continue
        if when and when >= start:
            fresh[normalized["symbol"].removesuffix(".NS")] = {
                **quote,
                "symbol": normalized["symbol"],
                "last_price": normalized["last_price"],
                "volume": int(normalized["volume"]),
                "bid": normalized["bid"],
                "ask": normalized["ask"],
                "vwap": float(quote.get("vwap") or 0.0),
                "when": when,
                "provider_timestamp": when.isoformat(),
            }
    return fresh


class SessionTape:
    """Build completed five-minute bars from cumulative exchange volume."""

    def __init__(self, start, end=None):
        self.start = start
        self.end = end
        self.quotes = {}
        self.bars = {}
        self.previous = {}
        self.completed_before = start

    def record(self, quotes, now):
        self.quotes = quotes
        self.completed_before = now
        for symbol, quote in quotes.items():
            when = quote["when"]
            volume = quote["volume"]
            price = quote["last_price"]
            previous = self.previous.get(symbol)
            if previous and when <= previous[0]:
                continue
            self.previous[symbol] = (when, volume)
            bucket = self.start + ((when - self.start) // BAR) * BAR
            rows = self.bars.setdefault(symbol, {})
            bar = rows.get(bucket)
            if bar and bar.get("verified"):
                continue
            if bar is None:
                bar = rows[bucket] = dict(timestamp=bucket.isoformat(), open=price, high=price, low=price,
                                         close=price, volume=0, covered=when - bucket <= timedelta(seconds=30))
            bar["close"] = price
            bar["high"] = max(bar["high"], price)
            bar["low"] = min(bar["low"], price)
            if previous:
                bar["volume"] += max(0, volume - previous[1])

    def get_latest_quotes(self):
        return self.quotes

    def get_5m_candles(self, symbol):
        rows = self.bars.get(symbol, {})
        return [rows[bucket] for bucket in sorted(rows)
                if rows[bucket]["covered"] and bucket + BAR <= self.completed_before]

    def restore_bars(self, symbol, candles, now):
        for candle in candles:
            bucket = candle.timestamp.astimezone(IST)
            if (candle.is_complete and self.start <= bucket and bucket + BAR <= now
                    and (bucket - self.start) % BAR == timedelta(0)):
                self.bars.setdefault(symbol, {})[bucket] = {
                    "timestamp": bucket.isoformat(), "open": float(candle.open),
                    "high": float(candle.high), "low": float(candle.low),
                    "close": float(candle.close), "volume": int(candle.volume),
                    "covered": True, "verified": True,
                }

    def has_candle_gap(self, symbol, now):
        rows = self.bars.get(symbol, {})
        completed = (now - self.start) // BAR
        return any(not rows.get(self.start + index * BAR, {}).get("covered")
                   for index in range(completed))

    def get_opening_range(self, symbol):
        rows = self.bars.get(symbol, {})
        opening = [rows.get(self.start + i * BAR) for i in range(3)]
        if self.completed_before < self.start + 3 * BAR or not all(row and row["covered"] for row in opening):
            return {}
        return {"locked": True, "high": max(row["high"] for row in opening), "low": min(row["low"] for row in opening)}


class PaperTrialDesk(PaperTradingDesk):
    _mutation_fields = PaperTradingDesk._mutation_fields + (
        "last_scan", "status", "candidates", "tape", "last_confirmation_bar",
        "strategy_modes", "strategy_configs", "strategy_config_history", "strategy_approvals",
        "validation_artifacts", "risk_config", "selection_mode", "fixed_strategy_id",
        "product_type", "kill_switch", "decision_log", "market_regimes", "cooldowns",
        "correlation_returns", "discovery_session", "discovery_session_day", "order_receipts",
    )

    def __init__(self, storage_file, db_key: Optional[str] = None):
        self._db_key = db_key
        self._authoritative_loaded = False
        self._last_successful_sync_at = None
        self._next_portfolio_probe = 0.0
        self._execution_control = PaperExecutionControl(
            "auto_trial" if db_key == "paper_auto_trial" else db_key, storage_file,
        ) if db_key else None
        self._revision = 0
        self._execution_session = None
        self._execution_record = None
        self._trial_receipt = None
        self.order_receipts = {}
        self.schedule_available = False
        self.last_scan = None
        self.status = "paused"
        self.candidates = []
        self.tape = None
        self.discovery_session = None
        self.discovery_session_day = None
        self.last_confirmation_bar = {}
        self.strategy_modes = dict(DEFAULT_STRATEGY_MODES)
        self.strategy_configs = default_strategy_configs()
        self.strategy_config_history: dict[str, list[dict]] = {}
        self.strategy_approvals: dict[str, dict] = {}
        self.validation_artifacts: dict[str, dict] = {}
        self.risk_config = default_risk_config()
        self.selection_mode = "multi"
        self.fixed_strategy_id = None
        self.product_type = "MIS"
        self.kill_switch = {"active": False, "reason": None, "triggered_at": None}
        self.decision_log = []
        self.market_regimes = {}
        self.cooldowns = {}
        self.correlation_returns = None
        self._persisted_critical_fingerprint = None
        self._last_persist_at = None
        self.discovery = DailyDiscovery(
            Path(storage_file).with_name("paper_trial_discovery.json"),
            db_key="paper_trial_discovery" if db_key else None,
        )
        self.review_history = ReviewHistory(
            Path(storage_file).with_name("paper_trial_review.json"),
            use_db=bool(db_key),
        )
        super().__init__(initial_capital=STARTING_CAPITAL, storage_file=str(storage_file))
        self._round_settlement = db_key is not None

    def _load_state(self):
        from core.state_store import load_state
        if self._execution_control is None:
            self._load_trial_payload(load_state(None, fallback_path=self.storage_file))
            return
        try:
            # Load the committed state for inspection even when execution is blocked.
            payload = load_state(self._db_key, authoritative=True)
            if not isinstance(payload, dict):
                raise PersistenceError("Paper trial account is unavailable")
            self._load_trial_payload(payload)
            self._authoritative_loaded = True
            self._last_successful_sync_at = datetime.now(timezone.utc).isoformat()
            with self._execution_transaction():
                pass
        except PersistenceError as exc:
            if not self._authoritative_loaded:
                self._next_portfolio_probe = time.monotonic() + 5
            self._handle_persistence_failure(exc)
        self._hwm_needs_persist = False

    def portfolio_view(self):
        """Read-only availability; no snapshot may become execution state."""
        from core.paper_read_snapshot import read_verified_snapshot
        from core.state_store import get_state_updated_at, load_state

        if self._db_key is None:
            return self.review()
        now = time.monotonic()
        if now >= self._next_portfolio_probe:
            self._next_portfolio_probe = now + 30
            try:
                # Probe only updated_at first so unchanged dashboard polls avoid
                # re-downloading the full paper_trial JSON payload from Neon.
                remote_updated_at = None
                try:
                    remote_updated_at = get_state_updated_at(self._db_key)
                except Exception:
                    remote_updated_at = None
                last_updated_at = getattr(self, "_last_read_updated_at", None)
                if (
                    remote_updated_at is not None
                    and last_updated_at is not None
                    and remote_updated_at == last_updated_at
                    and self._authoritative_loaded
                ):
                    # Unchanged authoritative state was successfully verified; refresh sync timestamp.
                    self._last_successful_sync_at = datetime.now(timezone.utc).isoformat()
                    payload = None
                else:
                    payload = load_state(self._db_key, authoritative=True)
                    if not isinstance(payload, dict):
                        raise PersistenceError("Paper trial account is unavailable")
                    if remote_updated_at is not None:
                        self._last_read_updated_at = remote_updated_at
                if payload is not None:
                    incoming_key = (
                        int(payload.get("reset_generation", 0)),
                        int(payload.get("_revision", 0)),
                    )
                    with self._mutation_lock:
                        exec_key = (
                            int(getattr(self, "reset_generation", 0)),
                            int(getattr(self, "_revision", 0)),
                        )
                        last_read_key = getattr(self, "_last_accepted_read_key", (0, 0))
                        floor_key = max(exec_key, last_read_key)
                        # Store detached read projection without mutating shared execution desk
                        # or allowing read revisions to ever move backwards.
                        if (not self._authoritative_loaded) or incoming_key >= floor_key:
                            self._read_projection_payload = payload
                            self._last_accepted_read_key = incoming_key
                            self._authoritative_loaded = True
                            self._last_successful_sync_at = datetime.now(timezone.utc).isoformat()
                            from core.paper_read_snapshot import write_verified_snapshot
                            write_verified_snapshot(
                                "auto_trial",
                                self.storage_file,
                                payload,
                                incoming_key[1],
                                incoming_key[0],
                            )
            except PersistenceError as exc:
                self._authoritative_loaded = False
                self._next_portfolio_probe = now + 30
                self._handle_persistence_failure(exc)
        suspended = self._execution_control.locally_blocked
        projection = getattr(self, "_read_projection_payload", None)
        if self._authoritative_loaded:
            if isinstance(projection, dict):
                draft = self.draft(projection)
                draft._load_trial_payload(projection)
                review_data = draft.review()
            else:
                review_data = self.review()
            return {
                **review_data, "data_status": "fresh", "data_source": "postgres",
                "last_successful_sync_at": self._last_successful_sync_at,
                "snapshot_at": None, "execution_suspended": suspended,
                "suspension_reason": "persistence_failure" if suspended else None,
                "requires_reconciliation": suspended,
            }
        snapshot = read_verified_snapshot("auto_trial", self.storage_file)
        if snapshot is None:
            return None
        draft = self.draft(snapshot["payload"])
        draft._load_trial_payload(snapshot["payload"])
        return {
            **draft.review(), "data_status": "stale", "data_source": "local_snapshot",
            "last_successful_sync_at": snapshot["snapshot_at"],
            "snapshot_at": snapshot["snapshot_at"],
            "execution_suspended": True, "suspension_reason": "database_unavailable",
            "requires_reconciliation": True,
        }

    def _load_trial_payload(self, data):
        if not isinstance(data, dict):
            return
        self._persisted_critical_fingerprint = None
        self._last_persist_at = None
        self._load_account_payload(data)
        self._revision = int(data.get("_revision", 0))
        self.order_receipts = data.get("order_receipts", {})
        self.auto_trade_enabled = data.get("enabled") is True
        self.last_scan = data.get("last_scan")
        self.status = data.get("status", self.status)
        self.candidates = data.get("candidates", [])
        self.last_confirmation_bar = data.get("last_confirmation_bar", {})
        saved_modes = data.get("strategy_modes") or {}
        raw_modes = {
            **DEFAULT_STRATEGY_MODES,
            **{
                key: mode for key, mode in saved_modes.items()
                if key in STRATEGY_LABELS and mode in STRATEGY_MODES
            },
        }
        saved_cfgs = data.get("strategy_configs") or {}
        merged_cfgs = default_strategy_configs()
        for key, cfg in saved_cfgs.items():
            if isinstance(cfg, dict):
                base = merged_cfgs.get(key, {})
                merged_cfgs[key] = {**base, **cfg}
        self.strategy_configs = merged_cfgs
        if isinstance(data.get("strategy_config_history"), dict):
            self.strategy_config_history = data["strategy_config_history"]
        if isinstance(data.get("strategy_approvals"), dict):
            self.strategy_approvals = data["strategy_approvals"]
        if isinstance(data.get("validation_artifacts"), dict):
            self.validation_artifacts = data["validation_artifacts"]
        self.strategy_modes = {
            key: self._effective_mode_for(key, mode)
            for key, mode in raw_modes.items()
        }
        saved_risk = data.get("risk_config") or {}
        if isinstance(saved_risk, dict):
            self.risk_config = {**default_risk_config(), **saved_risk}
        mode = data.get("selection_mode")
        if mode in SELECTION_MODES:
            self.selection_mode = mode
        self.fixed_strategy_id = data.get("fixed_strategy_id")
        pt = str(data.get("product_type") or "MIS").upper()
        if pt in ("MIS", "CNC"):
            self.product_type = pt
        if isinstance(data.get("kill_switch"), dict):
            self.kill_switch = {
                "active": bool(data["kill_switch"].get("active")),
                "reason": data["kill_switch"].get("reason"),
                "triggered_at": data["kill_switch"].get("triggered_at"),
            }
        if isinstance(data.get("decision_log"), list):
            self.decision_log = data["decision_log"][-MAX_DECISION_LOG:]
        if isinstance(data.get("market_regimes"), dict):
            self.market_regimes = data["market_regimes"]
        if isinstance(data.get("cooldowns"), dict):
            self.cooldowns = data["cooldowns"]
        if isinstance(data.get("correlation_returns"), dict):
            self.correlation_returns = data["correlation_returns"]

    def _read_trial_payload(self, session, control_record):
        from sqlalchemy import select
        from db.models import AppStateRecord

        row = session.execute(select(AppStateRecord).filter_by(
            namespace="data_json", key=self._db_key,
        )).scalar_one_or_none()
        if row is not None:
            return row.payload_json
        if self._revision or (control_record is not None and control_record.payload_json.get("established")):
            raise PersistenceError("Previously persisted paper trial state is missing")
        return None

    @contextmanager
    def _execution_transaction(self):
        control = self._execution_control
        if control is None:
            yield
            return
        from db.database import sync_session_factory

        control.publish_local_block()
        if not _db_enabled(self._db_key):
            raise PersistenceError("Paper trial execution requires PostgreSQL")
        with self._trial_session(sync_session_factory) as session:
            try:
                record = control.record(session)
                control.check(record)
                payload = self._read_trial_payload(session, record)
                if payload is not None and payload.get("_revision", 0) != self._revision:
                    self._load_trial_payload(payload)
            except PersistenceError:
                raise
            except Exception as exc:
                raise PersistenceError("Could not read the authoritative paper trial account") from exc
            self._execution_session = session
            self._execution_record = record
            try:
                yield
            finally:
                self._execution_session = None
                self._execution_record = None
                self._trial_receipt = None

    @staticmethod
    @contextmanager
    def _trial_session(factory):
        from contextlib import ExitStack

        with ExitStack() as resources:
            try:
                session = resources.enter_context(factory())
            except Exception as exc:
                raise PersistenceError("Could not open the authoritative paper trial account") from exc
            yield session

    @property
    def execution_suspended(self):
        return self.status == "persistence_suspended"

    def refresh_suspension(self):
        """Observe another worker's explicit resume without attempting execution."""
        if not self.execution_suspended:
            return
        with self._mutation_lock:
            try:
                with self._execution_transaction():
                    self.status = "waiting" if self.auto_trade_enabled else "paused"
            except PersistenceError as exc:
                self._handle_persistence_failure(exc)

    def _handle_persistence_failure(self, exc):
        if self._execution_control is not None:
            if not isinstance(exc, ExecutionSuspendedError):
                self._execution_control.suspend()
            self.status = "persistence_suspended"

    def reconcile_and_resume(self):
        if self._execution_control is None:
            raise ValueError("Reconciliation requires a PostgreSQL-backed paper account")
        with self._mutation_lock:
            self._execution_control.resume(
                self._reconcile_trial,
            )
            self.status = "waiting" if self.auto_trade_enabled else "paused"

    def _reconcile_trial(self, session, record):
        payload = self._read_trial_payload(session, record)
        if payload is not None:
            validate_paper_account(payload, reconcile_positions=True)
            self._load_trial_payload(payload)

    def _critical_state(self, payload):
        positions = [
            {
                key: value for key, value in position.items()
                if key not in _MARK_TO_MARKET_POSITION_FIELDS
            } if isinstance(position, dict) else position
            for position in payload.get("positions", [])
        ]
        critical = {
            key: value for key, value in payload.items()
            if key not in _VOLATILE_STATE_KEYS and key != "positions"
        }
        critical["positions"] = positions
        return critical

    def _persist_state(self):
        payload = {
            "initial_capital": self.initial_capital, "cash": self.cash, "positions": self.positions,
            "equity_high_water_mark": self.equity_high_water_mark,
            "equity_high_water_mark_at": self.equity_high_water_mark_at,
            "equity_high_water_mark_legacy_initialized": (
                self.equity_high_water_mark_legacy_initialized
            ),
            "enabled": self.auto_trade_enabled, "last_scan": self.last_scan,
            "status": self.status, "candidates": self.candidates,
            "last_confirmation_bar": self.last_confirmation_bar,
            "strategy_modes": self.strategy_modes,
            "strategy_configs": self.strategy_configs,
            "strategy_config_history": self.strategy_config_history,
            "strategy_approvals": self.strategy_approvals,
            "validation_artifacts": self.validation_artifacts,
            "risk_config": self.risk_config,
            "selection_mode": self.selection_mode,
            "fixed_strategy_id": self.fixed_strategy_id,
            "product_type": self.product_type,
            "kill_switch": self.kill_switch,
            "decision_log": self.decision_log[-MAX_DECISION_LOG:],
            "market_regimes": self.market_regimes,
            "cooldowns": self.cooldowns,
            "correlation_returns": self.correlation_returns,
            "order_receipts": self.order_receipts,
        }
        critical_fingerprint = _state_fingerprint(self._critical_state(payload))
        now = time.monotonic()
        unchanged = critical_fingerprint == self._persisted_critical_fingerprint
        if (
            unchanged
            and self._last_persist_at is not None
            and now - self._last_persist_at < PAPER_TRIAL_SNAPSHOT_INTERVAL_SECONDS
        ):
            return
        from core.state_store import save_state
        if self._db_key:
            control = self._execution_control
            session = self._execution_session
            try:
                token = control.reserve(session, self._execution_record)
                session.commit()
                record = control.record(session)
                control.check_reservation(record, token)
                if self._trial_receipt is not None:
                    session.add(self._trial_receipt)
                control.update_record(session, record, pending=None, established=True)
            except PersistenceError:
                raise
            except Exception as exc:
                raise PersistenceError("Could not reserve the paper trial write") from exc
            next_revision = self._revision + 1
            outbox_entries = []
            wakeup_channel_name = None
            try:
                from core.intraday.paper_telegram import (
                    build_paper_telegram_outbox_events,
                    paper_telegram_wakeup_channel,
                )

                outbox_entries = build_paper_telegram_outbox_events(self.storage_file, payload["positions"])
                if outbox_entries:
                    wakeup_channel_name = paper_telegram_wakeup_channel()
            except Exception as exc:
                logger.warning("Could not stage durable Paper Telegram events (%s)", type(exc).__name__)
                outbox_entries = []
                wakeup_channel_name = None
            persisted = save_state(
                self._db_key, {**payload, "_revision": next_revision}, cache_path=self.storage_file,
                authoritative=True, session=self._execution_session,
                outbox_events=outbox_entries, wakeup_channel=wakeup_channel_name,
                wakeup=getattr(self, "_wakeup", None),
            )
            if not persisted:
                raise PersistenceError("Paper trial authoritative state persistence failed")
            self._revision = next_revision
            from core.paper_read_snapshot import write_verified_snapshot
            write_verified_snapshot(
                "auto_trial", self.storage_file,
                {**payload, "_revision": next_revision},
                next_revision, int(payload.get("reset_generation", 0)),
            )
        else:
            save_state(None, payload, cache_path=self.storage_file)
        self.equity_high_water_mark_persisted = True
        self._persisted_critical_fingerprint = critical_fingerprint
        self._last_persist_at = now
        try:
            from core.intraday.paper_telegram import publish_paper_telegram_outbox
            publish_paper_telegram_outbox(self.storage_file, self.positions)
        except Exception:
            logger.warning("Failed to publish Paper Telegram outbox", exc_info=True)

    @guarded_mutation
    def apply_manual_order(self, key, fingerprint, execute):
        receipt = None
        receipt_key = None
        if key is not None:
            if self._execution_session is None:
                receipt = self.order_receipts.get(key)
            else:
                from sqlalchemy import select
                from db.models import AppStateRecord

                receipt_key = _state_fingerprint([self._db_key, key])
                try:
                    record = self._execution_session.execute(select(AppStateRecord).filter_by(
                        namespace="paper_trial_order_receipt", key=receipt_key,
                    )).scalar_one_or_none()
                except Exception as exc:
                    raise PersistenceError("Could not read the paper trial order receipt") from exc
                if record is not None:
                    receipt = record.payload_json
        if receipt is not None:
            if receipt["fingerprint"] != fingerprint:
                raise IdempotencyConflictError("Idempotency key already used with different order parameters")
            return dict(receipt["position"]), True
        position = dict(execute())
        if key is not None:
            receipt = {"fingerprint": fingerprint, "position": position}
            if receipt_key is None:
                self.order_receipts[key] = receipt
            else:
                self._trial_receipt = AppStateRecord(
                    namespace="paper_trial_order_receipt", key=receipt_key, payload_json=receipt,
                )
        self._save_state()
        return position, False

    @guarded_mutation
    def register_validation_artifact(
        self,
        *,
        strategy_id: str,
        artifact_id: str,
        artifact_hash: str,
        version: int,
        config_hash: str,
        eligible: bool = True,
        status: str = "verified",
    ) -> dict:
        """Persist validation evidence produced by the server-side validator.

        This is intentionally not exposed as a caller-facing approval field.
        The validation pipeline must register the artifact before an operator
        can reference it in an approval request.
        """
        if not artifact_id or not isinstance(artifact_hash, str) or len(artifact_hash) != 64:
            raise ValueError("validation artifact id and SHA-256 hash are required")
        if status != "verified" or not eligible:
            raise ValueError("validation artifact is not approval-eligible")
        record = {
            "artifact_id": artifact_id,
            "artifact_hash": artifact_hash.lower(),
            "strategy_id": strategy_id,
            "version": int(version),
            "config_hash": config_hash,
            "eligible": True,
            "status": "verified",
        }
        self.validation_artifacts[artifact_id] = record
        self._save_state()
        return dict(record)

    @guarded_mutation
    def set_enabled(self, enabled):
        self.auto_trade_enabled = enabled
        self.status = "waiting" if enabled else "paused"
        self._save_state()

    @guarded_mutation
    def set_initial_capital(self, initial_capital: float) -> dict:
        """Update auto-trial initial capital and adjust available cash by the delta."""
        new_cap = float(initial_capital)
        if not math.isfinite(new_cap) or new_cap <= 0:
            raise ValueError("initial_capital must be a positive finite number")
        delta = round(new_cap - float(self.initial_capital), 2)
        new_cash = round(float(self.cash) + delta, 2)
        if new_cash < 0:
            raise ValueError(
                f"Cannot reduce initial capital by {abs(delta):.2f}; only {self.cash:.2f} available cash"
            )
        self.initial_capital = round(new_cap, 2)
        self.cash = new_cash
        self._save_state()
        return {"initial_capital": self.initial_capital, "cash": self.cash, "delta": delta}

    @guarded_mutation
    def update_position_levels(
        self,
        position_id: str,
        stop_loss: Optional[float] = None,
        target: Optional[float] = None,
    ) -> dict:
        """Update stop-loss and/or target on an OPEN paper position."""
        if stop_loss is None and target is None:
            raise ValueError("Provide at least stop_loss or target to update")
        pos = next(
            (p for p in self.positions if p.get("id") == position_id and p.get("status") == "OPEN"),
            None,
        )
        if pos is None:
            raise KeyError(f"Open paper position not found: {position_id}")

        new_sl = float(stop_loss) if stop_loss is not None else float(pos.get("stop_loss") or 0.0)
        new_target = float(target) if target is not None else float(pos.get("target") or 0.0)

        if stop_loss is not None and (not math.isfinite(new_sl) or new_sl <= 0):
            raise ValueError("stop_loss must be a positive number")
        if target is not None and (not math.isfinite(new_target) or new_target <= 0):
            raise ValueError("target must be a positive number")

        direction = str(pos.get("direction") or "LONG").upper()
        if new_sl > 0 and new_target > 0:
            if direction == "SHORT" and new_sl <= new_target:
                raise ValueError("For SHORT positions, stop_loss must be greater than target")
            if direction != "SHORT" and new_sl >= new_target:
                raise ValueError("For LONG positions, stop_loss must be less than target")

        if stop_loss is not None:
            pos["stop_loss"] = round(new_sl, 2)
        if target is not None:
            pos["target"] = round(new_target, 2)
        self._save_state()
        return dict(pos)

    @guarded_mutation
    def set_selection_mode(self, mode: str, fixed_strategy_id: str | None = None):
        if mode not in SELECTION_MODES:
            raise ValueError(f"selection_mode must be one of {SELECTION_MODES}")
        self.selection_mode = mode
        if fixed_strategy_id is not None:
            self.fixed_strategy_id = fixed_strategy_id
        self._save_state()
        return {"selection_mode": self.selection_mode, "fixed_strategy_id": self.fixed_strategy_id}

    @guarded_mutation
    def set_product_type(self, product_type: str):
        pt = str(product_type or "").upper().strip()
        if pt not in ("MIS", "CNC"):
            raise ValueError("product_type must be 'MIS' or 'CNC'")
        self.product_type = pt
        self._save_state()
        return self.product_type

    @guarded_mutation
    def set_risk_config(self, updates: dict):
        if not isinstance(updates, dict):
            raise ValueError("risk_config updates must be a dict")
        allowed = set(default_risk_config().keys()) | {"fee_bps", "slippage_bps", "lot_size"}
        for k, v in updates.items():
            if k in allowed:
                self.risk_config[k] = v
        self._save_state()
        return self.risk_config

    @guarded_mutation
    def update_risk_controls(self, selection_mode, fixed_strategy_id, product_type, risk_config):
        if selection_mode is not None:
            self.set_selection_mode(selection_mode, fixed_strategy_id)
        if product_type is not None:
            self.set_product_type(product_type)
        if risk_config is not None:
            self.set_risk_config(risk_config)

    def _effective_mode_for(self, strategy_id: str, requested_mode: str) -> str:
        if requested_mode != "live":
            return "shadow"
        cfg = self.strategy_configs.get(strategy_id)
        approval = self.strategy_approvals.get(strategy_id)
        if not isinstance(cfg, dict) or not isinstance(approval, dict):
            return "shadow"
        artifact = self.validation_artifacts.get(approval.get("artifact_id"))
        if (
            not isinstance(artifact, dict)
            or artifact.get("artifact_hash") != approval.get("artifact_hash")
            or artifact.get("strategy_id") != strategy_id
            or artifact.get("version") != cfg.get("version")
            or artifact.get("config_hash") != approval.get("config_hash")
            or artifact.get("status") != "verified"
            or artifact.get("eligible") is not True
        ):
            return "shadow"
        eligibility = evaluate_trial_strategy_eligibility(
            strategy_id,
            requested_mode="live",
            config=self._config_hash_payload(cfg),
            approved_config_hash=approval.get("config_hash"),
            verified=approval.get("verified") is True,
            approved=approval.get("status") == "approved" and cfg.get("status") == "approved",
            deprecated=approval.get("deprecated") is True,
        )
        return eligibility["effective_mode"]

    def _config_hash_payload(self, cfg: dict) -> dict:
        return {
            k: v for k, v in cfg.items()
            if k not in ("version", "status", "config_hash", "approved_by", "approved_at", "mode")
        }

    @guarded_mutation
    def update_strategy_config(self, strategy_id: str, updates: dict):
        if not strategy_id or not isinstance(updates, dict):
            raise ValueError("Valid strategy_id and updates dict required")
        if "mode" in updates and updates["mode"] not in STRATEGY_MODES:
            raise ValueError(f"mode must be one of {', '.join(STRATEGY_MODES)}")

        existing = dict(self.strategy_configs.get(strategy_id, {"strategy_id": strategy_id, "version": 0}))
        approval = self.strategy_approvals.get(strategy_id)
        was_approved = (
            existing.get("status") == "approved"
            or (isinstance(approval, dict) and approval.get("status") == "approved")
        )
        if was_approved:
            history = self.strategy_config_history.setdefault(strategy_id, [])
            if not any(h.get("version") == existing.get("version") for h in history):
                history.append(dict(existing))

        new_version = int(existing.get("version", 0)) + 1
        merged = {**existing, **updates, "strategy_id": strategy_id, "version": new_version}
        if was_approved:
            merged["status"] = "draft"
            merged["mode"] = "shadow"
            merged.pop("approved_by", None)
            merged.pop("approved_at", None)
            if isinstance(approval, dict):
                approval["status"] = "deprecated"
                self.strategy_approvals[strategy_id] = approval
        else:
            merged.setdefault("status", "draft")

        cfg_hash = compute_config_hash(self._config_hash_payload(merged))
        merged["config_hash"] = cfg_hash

        requested_mode = merged.get("mode", self.strategy_modes.get(strategy_id, "shadow"))
        if requested_mode == "live":
            elig = evaluate_trial_strategy_eligibility(
                strategy_id,
                requested_mode="live",
                config=self._config_hash_payload(merged),
                approved_config_hash=(approval or {}).get("config_hash") if isinstance(approval, dict) else None,
                verified=bool((approval or {}).get("verified")) if isinstance(approval, dict) else False,
                approved=bool(isinstance(approval, dict) and approval.get("status") == "approved"),
                deprecated=bool(isinstance(approval, dict) and approval.get("status") == "deprecated"),
            )
            if not elig["paper_execution_allowed"]:
                raise ValueError(
                    f"strategy '{strategy_id}' is not eligible for live paper execution: "
                    + ", ".join(elig["reasons"])
                )

        self.strategy_configs[strategy_id] = merged
        self.strategy_config_history.setdefault(strategy_id, []).append(dict(merged))
        if "mode" in updates:
            self.strategy_modes[strategy_id] = self._effective_mode_for(strategy_id, merged["mode"])
        elif was_approved:
            self.strategy_modes[strategy_id] = "shadow"
        self._save_state()
        return merged

    @guarded_mutation
    def approve_trial_strategy(
        self,
        strategy_id: str,
        *,
        approved_by: str | None = None,
        authenticated_identity: str | None = None,
        verified: bool = False,
        reason: str | None = None,
        expected_version: int | None = None,
        expected_config_hash: str | None = None,
        artifact_id: str | None = None,
        artifact_hash: str | None = None,
        activate_live: bool = False,
    ) -> dict:
        if strategy_id not in self.strategy_configs and strategy_id not in STRATEGY_LABELS:
            raise ValueError(f"unknown strategy: {strategy_id}")
        if verified is not None and type(verified) is not bool:
            raise ValueError("verified must be a strict boolean")
        approver = resolve_approver(authenticated_identity, approved_by)
        if (
            approver.lower() in {"ai", "agent", "assistant", "system"}
            or approver.lower().startswith(("ai", "agent:", "assistant:", "system:"))
        ):
            raise ValueError("AI cannot approve or activate strategies")
        cfg = dict(self.strategy_configs.get(strategy_id, {"strategy_id": strategy_id, "version": 1}))
        current_version = int(cfg.get("version", 1))
        if expected_version is not None and current_version != int(expected_version):
            raise ValueError(f"strategy version mismatch: expected {expected_version}, got {current_version}")
        cfg_hash = compute_config_hash(self._config_hash_payload(cfg))
        if expected_config_hash is not None and cfg_hash != expected_config_hash:
            raise ValueError("strategy config_hash mismatch")
        if not artifact_id or not artifact_hash:
            raise ValueError("server-side validation artifact is required")
        artifact = self.validation_artifacts.get(artifact_id)
        if not isinstance(artifact, dict):
            raise ValueError("validation artifact not found")
        if str(artifact.get("artifact_hash", "")).lower() != str(artifact_hash).lower():
            raise ValueError("validation artifact hash mismatch")
        if (
            artifact.get("strategy_id") != strategy_id
            or int(artifact.get("version", -1)) != current_version
            or artifact.get("config_hash") != cfg_hash
            or artifact.get("status") != "verified"
            or artifact.get("eligible") is not True
        ):
            raise ValueError("validation artifact does not match strategy version/configuration")
        server_verified = True
        now_iso = datetime.now(IST).isoformat()
        approval_record = {
            "strategy_id": strategy_id,
            "version": current_version,
            "config_hash": cfg_hash,
            "approved_by": approver,
            "approved_at": now_iso,
            "reason": reason,
            "artifact_id": artifact_id,
            "artifact_hash": artifact_hash,
            "verified": server_verified,
            "deprecated": False,
            "status": "approved",
        }
        cfg["status"] = "approved"
        cfg["config_hash"] = cfg_hash
        cfg["approved_by"] = approver
        cfg["approved_at"] = now_iso
        self.strategy_configs[strategy_id] = cfg
        self.strategy_approvals[strategy_id] = approval_record
        self.strategy_config_history.setdefault(strategy_id, []).append(dict(cfg))
        if activate_live:
            self.set_strategy_modes({strategy_id: "live"})
        self._save_state()
        return approval_record

    @guarded_mutation
    def revoke_trial_strategy(
        self,
        strategy_id: str,
        *,
        revoked_by: str | None = None,
        authenticated_identity: str | None = None,
        reason: str | None = None,
    ) -> dict:
        """Revoke approval for a trial strategy, forcing shadow mode while preserving exits."""
        if strategy_id not in self.strategy_configs and strategy_id not in STRATEGY_LABELS:
            raise ValueError(f"unknown strategy: {strategy_id}")
        actor = resolve_approver(authenticated_identity, revoked_by)
        now_iso = datetime.now(IST).isoformat()
        cfg = dict(self.strategy_configs.get(strategy_id, {"strategy_id": strategy_id, "version": 1}))
        cfg["status"] = "deprecated"
        cfg["revoked_by"] = actor
        cfg["revoked_at"] = now_iso
        cfg["revoke_reason"] = reason
        self.strategy_configs[strategy_id] = cfg
        approval = dict(self.strategy_approvals.get(strategy_id, {"strategy_id": strategy_id}))
        approval.update({
            "status": "deprecated",
            "deprecated": True,
            "verified": False,
            "revoked_by": actor,
            "revoked_at": now_iso,
            "revoke_reason": reason,
        })
        self.strategy_approvals[strategy_id] = approval
        self.strategy_modes[strategy_id] = "shadow"
        self.strategy_config_history.setdefault(strategy_id, []).append(dict(cfg))
        self._save_state()
        return approval

    @guarded_mutation
    def trigger_kill_switch(self, reason: str, close_existing: bool | None = None, now: datetime | None = None):
        ts = (now or datetime.now(IST)).isoformat()
        self.kill_switch = {"active": True, "reason": reason, "triggered_at": ts}
        self.auto_trade_enabled = False
        self.status = "kill_switch_active"
        should_close = self.risk_config.get("kill_switch_close_existing", False) if close_existing is None else close_existing
        if should_close:
            for pos in self.positions:
                if pos["status"] == "OPEN":
                    self.close_position(pos["id"], reason="KILL_SWITCH_EXIT", exit_time=ts)
                    pos["exit_explanation"] = f"Kill switch triggered: {reason}"
        self._save_state()
        return self.kill_switch

    @guarded_mutation
    def reset_kill_switch(self):
        self.kill_switch = {"active": False, "reason": None, "triggered_at": None}
        if self.status == "kill_switch_active":
            self.status = "paused"
        self._save_state()
        return self.kill_switch

    def _record_decision(self, record: dict):
        self.decision_log.append(record)
        if len(self.decision_log) > MAX_DECISION_LOG:
            self.decision_log = self.decision_log[-MAX_DECISION_LOG:]

    def review(self):
        return {**self.get_summary(), "enabled": self.auto_trade_enabled, "status": self.status,
                "last_scan": self.last_scan, "candidates": self.candidates,
                "max_entries": MAX_ENTRIES, "position_cap": POSITION_CAP,
                "selection_mode": self.selection_mode,
                "fixed_strategy_id": self.fixed_strategy_id,
                "product_type": self.product_type,
                "kill_switch": self.kill_switch,
                "risk_config": self.risk_config,
                "market_regimes": self.market_regimes,
                "strategy_configs": self.strategy_configs,
                "decision_log_count": len(self.decision_log),
                "strategies": [
                    {"key": key, "label": self.strategy_configs.get(key, {}).get("label", label),
                     "mode": self.strategy_mode(key)}
                    for key, label in STRATEGY_LABELS.items()
                ],
                "review_sessions": self.review_history.available_sessions(),
                "discovery": self.discovery.review()}

    def strategy_mode(self, strategy):
        requested = self.strategy_modes.get(strategy, "shadow")
        return self._effective_mode_for(strategy, requested)

    @guarded_mutation
    def set_strategy_modes(self, modes):
        """Update per-strategy paper execution modes."""
        unknown = sorted(key for key in modes if key not in STRATEGY_LABELS)
        if unknown:
            raise ValueError("unknown strategies: %s" % ", ".join(unknown))
        invalid = sorted({mode for mode in modes.values() if mode not in STRATEGY_MODES})
        if invalid:
            raise ValueError("mode must be one of %s, not %s" % (
                ", ".join(STRATEGY_MODES), ", ".join(invalid)))
        for key, mode in modes.items():
            if mode == "live" and self._effective_mode_for(key, mode) != "live":
                raise ValueError(f"strategy '{key}' is not eligible for live mode")
        self.strategy_modes.update(modes)
        for key, mode in modes.items():
            if key in self.strategy_configs:
                self.strategy_configs[key]["mode"] = mode
        self._save_state()
        return self.strategy_modes

    def run_discovery(self, now, **kwargs):
        """Evaluate the last completed session's daily setups in shadow mode."""
        return self.discovery.run(now, **kwargs)

    def scan(self, engine, now, windows):
        self._scan(engine, now, windows)
        self.review_history.record_candidates(now.date().isoformat(), self.candidates, now.isoformat())
        self._record_review()

    @guarded_mutation
    def _scan(self, engine, now, windows):
        self.last_scan = now.isoformat()
        self.candidates = []
        today = now.date().isoformat()
        day_ends = [end for _, end in windows if end.date() == now.date()]
        session_end = max(day_ends, default=None)
        session = next(((start, end) for start, end in windows if start <= now < end), None)
        tape = self.tape
        quotes = {}
        if session is not None:
            start, end = session
            quotes = _fresh_quotes(engine.get_latest_quotes(), now, start)
            if quotes:
                if not tape or tape.start != start:
                    tape = self.tape = SessionTape(start, end)
                tape.record(quotes, now)
        else:
            quotes = _fresh_quotes(
                engine.get_latest_quotes(), now, now - timedelta(seconds=90)
            )
            if quotes and tape:
                tape.quotes = quotes
        for position in self.positions:
            if position["status"] != "OPEN":
                continue
            if str(position.get("product_type") or "MIS").upper() == "CNC":
                continue
            entry_day = position.get("session_day") or position["created_at"][:10]
            end = session_end or quote_trade_time(position.get("session_end"))
            if entry_day < today or (entry_day == today and end and now >= end):
                quote = quotes.get(position["symbol"])
                if not quote:
                    logger.warning(
                        "Deferring session exit for %s: no current validated quote",
                        position["symbol"],
                    )
                    continue
                self.close_position(
                    position["id"], reason="SESSION_EXIT_LAST_MARK",
                    exit_price=calculate_fill_price(
                        quote["last_price"], "SELL", self._execution_config()["slippage_bps"]
                    ),
                    exit_time=now.isoformat(),
                )
        if session is None:
            self.status = "market_closed" if self.auto_trade_enabled else "paused"
            self._save_state()
            return
        start, end = session
        if not quotes:
            self.status = "no_fresh_quotes"
            self._save_state()
            return

        if self.positions:
            self.update_mtm(quotes, exit_time=now.isoformat())
            self._manage_open_positions(tape, quotes, now)
        if end - now <= BAR:
            for position in self.positions:
                if str(position.get("product_type") or "MIS").upper() == "CNC":
                    continue
                quote = quotes.get(position["symbol"])
                if position["status"] == "OPEN" and quote:
                    self.close_position(
                        position["id"], exit_price=quote["last_price"], engine=tape,
                        reason="SESSION_EXIT", exit_time=now.isoformat(),
                    )
            self.status = "entries_closed" if self.auto_trade_enabled else "paused"
        elif self.kill_switch.get("active"):
            self.status = "kill_switch_active"
        elif not self.auto_trade_enabled:
            self.status = "paused"
        else:
            self._scan_entries(tape, now)
        self._save_state()

    def _manage_open_positions(self, tape, quotes, now):
        """Apply dynamic ATR trailing stops and indicator-based exits to open positions."""
        for pos in self.positions:
            if pos["status"] != "OPEN":
                continue
            symbol = pos["symbol"]
            quote = quotes.get(symbol)
            if not quote:
                continue
            ltp = float(quote["last_price"])
            bars = tape.get_5m_candles(symbol)
            strat_id = pos.get("strategy")
            strat_cfg = self.strategy_configs.get(strat_id) if strat_id else None
            if not bars:
                continue
            snapshot = compute_indicator_snapshot(bars, quote_vwap=float(quote.get("vwap") or 0.0))
            if not snapshot.get("valid"):
                continue

            # 1. Trailing stop-loss (only tightens, never widens)
            if strat_cfg and strat_cfg.get("trailing_stop_enabled", True):
                new_sl = compute_trailing_stop(
                    pos,
                    ltp=ltp,
                    atr_value=snapshot.get("atr_14"),
                    atr_mult=float(strat_cfg.get("trailing_stop_atr_mult", 2.0)),
                )
                if new_sl is not None and new_sl > float(pos.get("stop_loss") or 0.0):
                    pos["stop_loss"] = new_sl
                    pos["trailing_stop_updated_at"] = now.isoformat()

            # 2. Indicator-based exit rules (hard SL/target already checked in update_mtm)
            if strat_cfg:
                exit_sig = evaluate_indicator_exits(pos, strat_cfg, snapshot, now=now)
                if exit_sig:
                    slip_bps = self._execution_config()["slippage_bps"]
                    fill_price = calculate_fill_price(ltp, "SELL", slip_bps)
                    self.close_position(
                        pos["id"],
                        exit_price=fill_price,
                        reason=exit_sig["reason"],
                        exit_time=now.isoformat(),
                    )
                    pos["exit_explanation"] = exit_sig["explanation"]
                    pos["exit_indicators"] = exit_sig["indicator_values"]
                    self._record_decision({
                        "timestamp": now.isoformat(),
                        "symbol": symbol,
                        "strategy": strat_id,
                        "strategy_version": pos.get("strategy_version"),
                        "action": "EXIT",
                        "decision": exit_sig["reason"],
                        "explanation": exit_sig["explanation"],
                        "exit_price": fill_price,
                        "realized_pnl": pos.get("realized_pnl"),
                        "indicator_values": exit_sig["indicator_values"],
                    })

    def _record_review(self):
        """Persist fills and exits once per position id, by entry session."""
        for position in self.positions:
            session_date = position.get("session_day") or str(position.get("created_at") or "")[:10]
            if session_date:
                self.review_history.record_position(position, session_date)

    def _current_portfolio_risk_summary(self, tape, now):
        """Build the same server-authoritative risk inputs used by risk-summary."""
        from core.data_fetcher import SECTOR_MAP

        positions = []
        latest_quotes = tape.get_latest_quotes() if tape is not None else {}
        for position in self.positions:
            snapshot = dict(position)
            symbol = str(snapshot.get("symbol") or "").upper().removesuffix(".NS")
            quote = latest_quotes.get(symbol) or latest_quotes.get(f"{symbol}.NS") or {}
            if isinstance(quote, dict):
                if quote.get("last_price") is not None:
                    snapshot["current_price"] = quote["last_price"]
                mark_time = (
                    quote.get("provider_timestamp")
                    or quote.get("last_trade_time")
                    or (quote.get("when").isoformat() if quote.get("when") else None)
                )
                if mark_time is not None:
                    snapshot["mark_timestamp"] = normalize_quote_timestamp(mark_time) or ""
            positions.append(snapshot)
        sector_map = {
            str(symbol).upper().removesuffix(".NS"): sector
            for symbol, sector in SECTOR_MAP.items()
            if sector
        }
        return compute_portfolio_risk_summary(
            account_id="auto_trial",
            cash=self.cash,
            initial_capital=self.initial_capital,
            positions=positions,
            risk_config=self.risk_config,
            sector_map=sector_map,
            high_water_equity=self.equity_high_water_mark,
            as_of=now.isoformat(),
            mark_freshness_seconds=90.0,
            correlation_returns=self.correlation_returns,
            now=now,
        )

    def _scan_entries(self, tape, now):
        orb, confluence = ORBScanner(), ConfluenceSignalEngine()
        candidates = []
        available = False
        watch_only = []
        today = now.date().isoformat()
        # Each confirmation adapter sees a completed bar at most once. Bars are
        # keyed by symbol and strategy and pruned when the session rolls over.
        self.last_confirmation_bar = {
            key: value for key, value in self.last_confirmation_bar.items()
            if str(value).startswith(today)
        }
        if self.discovery_session_day != today:
            try:
                completed = preceding_session(now.date())
            except Exception:
                completed = None
            if completed is not None:
                self.discovery_session = completed.isoformat()
                self.discovery_session_day = today
        expected = self.discovery_session if self.discovery_session_day == today else None
        watchlist = {} if expected is None else {
            row["symbol"]: row for row in self.discovery.review(expected)["setups"]
            if row.get("session_date") == expected
        }

        video_watchlist = _load_video_watchlist()
        for symbol in tape.quotes:
            bars = tape.get_5m_candles(symbol)
            if not bars or now - datetime.fromisoformat(bars[-1]["timestamp"]) >= 2 * BAR:
                continue
            if len(bars) >= 20 or tape.get_opening_range(symbol):
                available = True
            vol_ratio = _volume_ratio(bars)
            is_video_watch = 1 if symbol in video_watchlist else 0
            breakout = orb.scan(symbol, engine=tape)
            signal = confluence.evaluate(symbol, engine=tape)
            agp_signal = _evaluate_agp123r_bullish_retest(bars)
            if signal and signal["qualified"]:
                signal["bar_time"] = bars[-1]["timestamp"]
                candidates.append((signal["confluence_score"], is_video_watch, vol_ratio, symbol, "confluence", "Confluence", signal))
            if breakout:
                breakout["bar_time"] = bars[-1]["timestamp"]
                candidates.append((0, is_video_watch, vol_ratio, symbol, "orb", "Opening range breakout", breakout))
            if agp_signal:
                candidates.append((0, is_video_watch, vol_ratio, symbol, "agp123r", STRATEGY_LABELS["agp123r"], agp_signal))

            # Unified indicator snapshot, market regime, and configurable indicator strategies
            if len(bars) >= 15:
                q_vwap = float(tape.quotes[symbol].get("vwap") or 0.0)
                snapshot = compute_indicator_snapshot(
                    bars, quote_vwap=q_vwap, orb_range=tape.get_opening_range(symbol)
                )
                if snapshot.get("valid"):
                    regime_info = detect_market_regime(snapshot)
                    self.market_regimes[symbol] = regime_info
                    active_strats = select_strategies_for_regime(
                        self.strategy_configs,
                        regime_info["regime"],
                        selection_mode=self.selection_mode,
                        fixed_strategy_id=self.fixed_strategy_id,
                    )
                    for strat_cfg in active_strats:
                        ev = evaluate_strategy_entry(strat_cfg, snapshot)
                        if ev["qualified"]:
                            candidates.append((
                                ev["alignment_score"],
                                is_video_watch,
                                vol_ratio,
                                symbol,
                                strat_cfg["strategy_id"],
                                strat_cfg.get("label", strat_cfg["strategy_id"]),
                                ev,
                            ))

            record = watchlist.get(symbol)
            if record is None:
                continue
            available = True
            if is_watch_only(record):
                watch_only.append(record)
                continue
            bar = bars[-1]
            if tape.quotes[symbol]["when"] < datetime.fromisoformat(bar["timestamp"]) + BAR:
                continue
            for adapter in eligible_adapters(record):
                key = "%s:%s" % (symbol, adapter.tag)
                if self.last_confirmation_bar.get(key) == bar["timestamp"]:
                    continue
                self.last_confirmation_bar[key] = bar["timestamp"]
                confirmation = adapter.confirm(record, bar)
                if confirmation:
                    candidates.append((0, is_video_watch, vol_ratio, symbol, adapter.tag, adapter.label, confirmation))

        self.status = "scanning" if available else "warming_up"
        entries = [p for p in self.positions if (p.get("session_day") or p["created_at"][:10]) == today]
        seen = {p["symbol"] for p in self.positions if p["status"] == "OPEN"} | {p["symbol"] for p in entries}
        open_count = sum(p["status"] == "OPEN" for p in self.positions)
        portfolio_summary = self._current_portfolio_risk_summary(tape, now)
        portfolio_breaches = portfolio_summary.get("limit_breaches", [])
        for score, is_video_watch, vol_ratio, symbol, strategy, source, signal in sorted(
            candidates, key=lambda row: (-row[0], -row[1], -row[2], row[3])
        ):
            price = tape.quotes[symbol]["last_price"]
            stop = signal.get("stop_loss") or signal.get("invalidation_sl") or price * 0.98
            target = signal.get("target_1") or price * 1.03
            if signal.get("strategy") and signal.get("stop_loss"):
                # Re-base target on the observed fill using the strategy's reward:risk ratio.
                rr = float(signal.get("reward_risk") or REWARD_RISK)
                target = price + rr * (price - stop)
            risk_check_result = None
            _q = tape.quotes.get(symbol) or {}
            quote_ts = _q.get("provider_timestamp") or (_q["when"].isoformat() if _q.get("when") else None)
            today_realized_pnl = sum(
                float(p.get("realized_pnl") or 0.0)
                for p in self.positions
                if p.get("status") == "CLOSED" and str(p.get("closed_at") or "")[:10] == today
            )
            current_invested = sum(
                float(p.get("entry_price") or 0.0) * int(p.get("quantity") or 0)
                for p in self.positions
                if p.get("status") == "OPEN"
            )
            total_equity = self.cash + sum(
                float(p.get("current_price") or p.get("entry_price") or 0.0) * int(p.get("quantity") or 0)
                for p in self.positions
                if p.get("status") == "OPEN"
            )
            strat_cfg = self.strategy_configs.get(strategy) or {}
            slip_bps = self._execution_config()["slippage_bps"]
            fill_price = calculate_fill_price(price, "BUY", slip_bps)
            sizing = calculate_execution_size(
                available_cash=self.cash,
                total_capital=self.initial_capital,
                entry_price=price,
                stop_loss=stop,
                risk_config={
                    **self.risk_config,
                    "risk_per_trade_pct": float(
                        strat_cfg.get("risk_per_trade_pct", self.risk_config.get("risk_per_trade_pct", 1.0))
                    ),
                    "slippage_bps": slip_bps,
                },
                current_invested=current_invested,
            )
            proposed = sizing["quantity"]
            est_costs = calculate_transaction_costs(
                price, target, max(proposed, 1),
                float(self.risk_config.get("fee_bps", 0.0)), slip_bps,
            )["total_cost"] if proposed > 0 else 0.0
            risk_check_result = validate_risk_checks(
                symbol=symbol,
                entry_price=fill_price,
                stop_loss=stop,
                target=target,
                quantity=proposed,
                available_cash=self.cash,
                initial_capital=self.initial_capital,
                total_equity=total_equity,
                today_realized_pnl=today_realized_pnl,
                open_positions_count=open_count,
                today_entries_count=len(entries),
                positions=self.positions,
                risk_config=self.risk_config,
                kill_switch_active=bool(self.kill_switch.get("active")),
                estimated_costs=est_costs,
                portfolio_breaches=portfolio_breaches,
            )
            if risk_check_result.get("kill_switch_triggered") and not self.kill_switch.get("active"):
                self.trigger_kill_switch(risk_check_result["explanation"], now=now)
            price_to_fill = fill_price

            mode = self.strategy_mode(strategy)
            result, reason, approved = "Opened", None, proposed
            if symbol in seen:
                result, reason, approved = "Already traded or open this session", "duplicate_symbol", 0
            elif mode == "shadow":
                result, reason, approved = "Shadow mode: candidate recorded, not filled", "shadow_mode", 0
            elif self.kill_switch.get("active"):
                result, reason, approved = "Kill switch active: new entries blocked", "kill_switch", 0
            elif MAX_ENTRIES is not None and (len(entries) >= MAX_ENTRIES or open_count >= MAX_ENTRIES):
                result, reason, approved = "Daily or open position limit reached", "daily_limit", 0
            elif proposed < 1:
                result, reason, approved = "Above available position budget", "budget", 0
            elif risk_check_result is not None and not risk_check_result["passed"]:
                result, reason, approved = risk_check_result["explanation"], risk_check_result["rejection_reason"], 0
            elif signal.get("level") and price < signal["level"]:
                result, reason, approved = "Price fell back below the confirmation level", "below_level", 0
            elif not 0 < stop < price_to_fill < target:
                result, reason, approved = "Price outside the signal’s entry range", "invalid_entry_range", 0
            elif (price_to_fill - stop) / price_to_fill < MIN_STOP_PCT:
                result, reason, approved = "Stop distance too tight for intraday noise", "stop_too_tight", 0
            elif (target - price_to_fill) * proposed < MIN_TARGET_COST_MULTIPLE * calculate_transaction_costs(
                price, target, proposed,
                float(self.risk_config.get("fee_bps", 0.0)), slip_bps,
            )["total_cost"]:
                result, reason, approved = "Expected target profit too small after costs", "reward_below_costs", 0
            else:
                position = self.execute_buy(
                    symbol, proposed, stop, target, notes=source, entry_price=price,
                    entry_time=now.isoformat(), engine=tape, metadata=dict(
                        session_day=today, strategy=strategy, signal_source=source,
                        direction=signal.get("direction", "LONG"),
                        product_type=self.product_type,
                        session_end=tape.end.isoformat() if tape.end else None,
                        signal_score=score or None,
                        signal_bar=signal.get("bar_time") or signal.get("timestamp"),
                        signal_entry=signal.get("entry_price"), signal_level=signal.get("level"),
                        strategy_version=signal.get("strategy_version"),
                        market_regime=signal.get("market_regime"),
                        entry_explanation=signal.get("explanation"),
                        passed_conditions=signal.get("passed_conditions"),
                        failed_conditions=signal.get("failed_conditions"),
                        indicator_values=signal.get("indicator_values"),
                        risk_checks=risk_check_result["checks"] if risk_check_result else None,
                        proposed_quantity=proposed, approved_quantity=proposed,
                        quote_timestamp=quote_ts,
                        signal_evidence=signal.get("evidence"),
                    ),
                )
                entries.append(position)
                open_count += 1
                seen.add(symbol)
            candidate_row = {
                "symbol": symbol, "strategy": strategy, "source": source, "mode": mode,
                "product_type": self.product_type,
                "score": score or None, "entry_price": price_to_fill, "stop_loss": stop, "target": target,
                "proposed_quantity": proposed, "approved_quantity": approved,
                "rejection_reason": reason, "result": result,
                "signal_bar": signal.get("bar_time") or signal.get("timestamp"),
                "strategy_version": signal.get("strategy_version"),
                "fill_id": position["id"] if approved else None,
                "signal_evidence": signal.get("evidence"),
                "video_watch": bool(is_video_watch),
                "market_regime": signal.get("market_regime"),
                "explanation": signal.get("explanation"),
                "passed_conditions": signal.get("passed_conditions"),
                "failed_conditions": signal.get("failed_conditions"),
                "risk_checks": risk_check_result["checks"] if risk_check_result else None,
            }
            self.candidates.append(candidate_row)
            self._record_decision({
                "timestamp": now.isoformat(),
                "symbol": symbol,
                "strategy": strategy,
                "strategy_version": signal.get("strategy_version"),
                "action": "ENTRY",
                "direction": signal.get("direction", "LONG"),
                "product_type": self.product_type,
                "mode": mode,
                "decision": "APPROVED" if approved else (reason or "REJECTED"),
                "alignment_score": score or None,
                "market_regime": signal.get("market_regime"),
                "explanation": signal.get("explanation") or result,
                "passed_conditions": signal.get("passed_conditions"),
                "failed_conditions": signal.get("failed_conditions"),
                "risk_checks": risk_check_result["checks"] if risk_check_result else None,
                "indicator_values": signal.get("indicator_values"),
                "entry_price": price_to_fill,
                "stop_loss": stop,
                "target": target,
                "quantity": approved,
            })

        for record in watch_only:
            self.candidates.append({
                "symbol": record["symbol"], "strategy": "oversold", "source": "Oversold watchlist",
                "mode": "shadow", "score": None, "entry_price": None, "stop_loss": None, "target": None,
                "proposed_quantity": 0, "approved_quantity": 0,
                "rejection_reason": "watchlist_only", "result": "Watchlist only",
                "signal_bar": None, "strategy_version": None,
            })

    def backtest_indicator_strategy(
        self,
        strategy_id: str,
        symbol: str,
        candles_5m: list,
        initial_capital: float = STARTING_CAPITAL,
    ) -> dict:
        """Backtest any indicator strategy using the exact same shared rule engine."""
        if strategy_id not in self.strategy_configs:
            raise ValueError(f"Unknown indicator strategy: {strategy_id}")
        strategy = self.strategy_configs[strategy_id]
        if not candles_5m or len(candles_5m) < 20:
            return {
                "symbol": symbol,
                "strategy_id": strategy_id,
                "strategy_version": f"{strategy_id}-v{strategy.get('version', 1)}",
                "total_trades": 0,
                "winning_trades": 0,
                "losing_trades": 0,
                "win_rate": 0.0,
                "net_pnl": 0.0,
                "total_costs": 0.0,
                "profit_factor": 0.0,
                "max_drawdown_pct": 0.0,
                "trades": [],
            }

        slip_bps = self._execution_config()["slippage_bps"]
        cash = float(initial_capital)
        equity = [cash]
        trades = []
        open_pos = None

        for i in range(19, len(candles_5m)):
            bar = candles_5m[i]
            hist = candles_5m[: i + 1]
            bar_time = str(bar.get("timestamp") or bar.get("time") or "")
            session_day = bar_time[:10] if len(bar_time) >= 10 else "2026-01-01"
            try:
                now_dt = datetime.fromisoformat(bar_time.replace("Z", "+00:00"))
            except ValueError:
                now_dt = None

            if open_pos is not None:
                high = float(bar.get("high", bar["close"]))
                low = float(bar.get("low", bar["close"]))
                close = float(bar["close"])
                exit_price = None
                exit_reference = None
                exit_reason = None
                exit_explanation = None

                # Conservative stop-first resolution with gap-down open awareness
                open_p = float(bar.get("open", close))
                if low <= open_pos["stop_loss"]:
                    stop_ref = min(open_p, open_pos["stop_loss"])
                    exit_reference = stop_ref
                    exit_price = calculate_fill_price(stop_ref, "SELL", slip_bps)
                    exit_reason = "STOP_GAP_EXIT" if open_p < open_pos["stop_loss"] else "STOP_LOSS_HIT"
                    exit_explanation = f"Open {open_p:.2f} / Low {low:.2f} breached SL {open_pos['stop_loss']:.2f}"
                elif high >= open_pos["target"]:
                    exit_reference = open_pos["target"]
                    exit_price = calculate_fill_price(open_pos["target"], "SELL", slip_bps)
                    exit_reason = "TARGET_HIT"
                    exit_explanation = f"High {high:.2f} reached target {open_pos['target']:.2f}"
                else:
                    snap = compute_indicator_snapshot(hist)
                    if strategy.get("trailing_stop_enabled", True):
                        new_sl = compute_trailing_stop(
                            open_pos, close, snap.get("atr_14"),
                            atr_mult=float(strategy.get("trailing_stop_atr_mult", 2.0)),
                        )
                        if new_sl is not None and new_sl > open_pos["stop_loss"]:
                            open_pos["stop_loss"] = new_sl
                    ex = evaluate_indicator_exits(open_pos, strategy, snap, now=now_dt)
                    if ex:
                        exit_reference = close
                        exit_price = calculate_fill_price(close, "SELL", slip_bps)
                        exit_reason = ex["reason"]
                        exit_explanation = ex["explanation"]

                if exit_price is not None:
                    qty = open_pos["quantity"]
                    gross = (exit_price - open_pos["entry_price"]) * qty
                    entry_reference = open_pos.get("entry_reference_price", open_pos["entry_price"])
                    exit_reference = exit_reference or exit_price
                    costs = calculate_transaction_costs(
                        entry_reference, exit_reference, qty,
                        float(self.risk_config.get("fee_bps", 0.0)), slip_bps,
                    )["total_cost"]
                    net = (exit_reference - entry_reference) * qty - costs
                    fee_bps = float(self.risk_config.get("fee_bps", 0.0))
                    entry_fee = open_pos.get("entry_fee", 0.0)
                    exit_fee = exit_price * qty * fee_bps / 10_000.0
                    cash += qty * exit_price - exit_fee
                    trades.append({
                        **open_pos,
                        "exit_time": bar_time,
                        "exit_reference_price": exit_reference or exit_price,
                        "exit_price": round(exit_price, 4),
                        "exit_reason": exit_reason,
                        "exit_explanation": exit_explanation,
                        "gross_pnl": round(gross, 2),
                        "estimated_costs": round(costs, 2),
                        "net_pnl": round(net, 2),
                    })
                    open_pos = None
            else:
                snap = compute_indicator_snapshot(hist)
                ev = evaluate_strategy_entry(strategy, snap)
                if ev["qualified"] and ev["direction"] == "LONG":
                    # Never fill without a next eligible bar in the same session.
                    if i + 1 >= len(candles_5m):
                        continue
                    next_bar = candles_5m[i + 1]
                    next_bar_time = str(next_bar.get("timestamp") or next_bar.get("time") or "")
                    next_session_day = next_bar_time[:10] if len(next_bar_time) >= 10 else session_day
                    if next_session_day != session_day:
                        continue
                    raw_entry = float(next_bar.get("open", next_bar["close"]))
                    fill_entry = calculate_fill_price(raw_entry, "BUY", slip_bps)
                    sizing = calculate_execution_size(
                        available_cash=cash,
                        total_capital=initial_capital,
                        entry_price=raw_entry,
                        stop_loss=ev["stop_loss"],
                        risk_config={
                            **self.risk_config,
                            "risk_per_trade_pct": float(strategy.get("risk_per_trade_pct", 1.0)),
                            "slippage_bps": slip_bps,
                        },
                    )
                    qty = sizing["quantity"]
                    if qty > 0 and ev["stop_loss"] < fill_entry < ev["target_1"]:
                        entry_fee = fill_entry * qty * float(self.risk_config.get("fee_bps", 0.0)) / 10_000.0
                        cash -= qty * fill_entry + entry_fee
                        open_pos = {
                            "symbol": symbol,
                            "strategy": strategy_id,
                            "strategy_version": ev["strategy_version"],
                            "direction": "LONG",
                            "signal_time": bar_time,
                            "entry_time": next_bar_time,
                            "created_at": next_bar_time,
                            "entry_price": round(fill_entry, 4),
                            "entry_reference_price": raw_entry,
                            "entry_fee": entry_fee,
                            "stop_loss": ev["stop_loss"],
                            "target": ev["target_1"],
                            "quantity": qty,
                            "alignment_score": ev["alignment_score"],
                            "market_regime": ev["market_regime"],
                            "entry_explanation": ev["explanation"],
                        }

            mark = cash + (open_pos["quantity"] * float(bar["close"]) if open_pos else 0.0)
            equity.append(mark)

        wins = [t for t in trades if t["net_pnl"] > 0]
        losses = [t for t in trades if t["net_pnl"] < 0]
        gross_profit = sum(t["net_pnl"] for t in wins)
        gross_loss = abs(sum(t["net_pnl"] for t in losses))
        pf = (gross_profit / gross_loss) if gross_loss > 0 else (float("inf") if gross_profit > 0 else 0.0)
        peak = equity[0]
        max_dd = 0.0
        for val in equity:
            if val > peak:
                peak = val
            dd = ((peak - val) / peak * 100.0) if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd

        return {
            "symbol": symbol,
            "strategy_id": strategy_id,
            "strategy_version": f"{strategy_id}-v{strategy.get('version', 1)}",
            "total_trades": len(trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate": round((len(wins) / len(trades) * 100.0) if trades else 0.0, 2),
            "net_pnl": round(sum(t["net_pnl"] for t in trades), 2),
            "total_costs": round(sum(t["estimated_costs"] for t in trades), 2),
            "profit_factor": round(pf, 2) if pf != float("inf") else "inf",
            "max_drawdown_pct": round(max_dd, 2),
            "trades": trades,
        }
