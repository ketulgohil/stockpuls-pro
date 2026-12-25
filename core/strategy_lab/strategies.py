"""Strategy composition, immutable versions, historical replay, and forward parity for Phase 5.

Pure Python (no numpy/pandas/network imports) so it imports cleanly under `python -S`
and remains completely isolated from production trading stores.

Key guarantees:
- Zero lookahead: signals are eligible only once ``confirmed_at <= bar["time"]``.
- Next-bar-open entry fills: never fills at a signal's close price.
- Explicit costs: slippage (bps) and fees (bps) applied on both entry and exit.
- Gap handling: exits fill at the bar open when price gaps past stop or target.
- Same-bar ambiguity: explicitly handled via ``stop_first`` (default),
  ``target_first``, or ``ambiguous_skip``.
- Version approval requires at least one recorded ``out_of_sample`` backtest and
  blocks approving strategies backed by unresolved indicator open questions
  unless explicitly confirmed as approximate/modified.
"""

import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from .eligibility import (
    check_strategy_approval_eligibility,
    compute_strategy_version_hash,
    parse_strict_bool,
    resolve_approver,
)
from .indicators import _parse_iso, _validate_bars
from .media import LabError
from .validation import (
    DEFAULT_MIN_COVERAGE_RATIO,
    DEFAULT_MIN_TRADES,
    build_validation_artifact,
    resolve_indicator_signals,
)

FIDELITIES = ("exact", "approximate", "modified")
STRATEGY_STATUSES = ("draft", "approved", "deprecated")
SPLITS = ("in_sample", "out_of_sample", "full")
SAME_BAR_POLICIES = ("stop_first", "target_first", "ambiguous_skip")
DIRECTIONS = ("bullish", "bearish")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

DEFAULT_RULES: Dict[str, Any] = {
    "allowed_directions": ["bullish", "bearish"],
    "entry_on": ["break"],
    "cooldown_bars": 0,
    "sma_filter_length": None,
}

DEFAULT_SESSION: Dict[str, Any] = {
    "start_utc_hhmm": None,
    "end_utc_hhmm": None,
    "allowed_weekdays": [0, 1, 2, 3, 4, 5, 6],
}

DEFAULT_EXITS: Dict[str, Any] = {
    "stop_loss_pct": 1.0,
    "take_profit_pct": 2.0,
    "trailing_stop_pct": None,
    "max_hold_bars": 20,
}

DEFAULT_SIZING: Dict[str, Any] = {
    "risk_pct_per_trade": 1.0,
    "max_exposure_pct": 20.0,
    "max_open_positions": 5,
    "daily_loss_limit_pct": 3.0,
    "lot_size": 1,
}

DEFAULT_COSTS: Dict[str, Any] = {
    "fee_bps": 5.0,
    "slippage_bps": 5.0,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_slug(slug: Any) -> str:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise LabError("invalid_slug")
    return slug


def _validate_non_empty(value: Any, code: str = "invalid_input") -> str:
    if not isinstance(value, str) or not value.strip():
        raise LabError(code)
    return value.strip()


def _validate_fidelity(value: Any) -> str:
    if value not in FIDELITIES:
        raise LabError("invalid_fidelity")
    return value


def _validate_hhmm(value: Optional[str]) -> Optional[int]:
    if value is None:
        return None
    if not isinstance(value, str) or not HHMM_RE.fullmatch(value):
        raise LabError("invalid_session")
    hh, mm = value.split(":")
    return int(hh) * 60 + int(mm)


def _merge_and_validate_config(
    rules: Optional[Dict[str, Any]],
    session: Optional[Dict[str, Any]],
    exits: Optional[Dict[str, Any]],
    sizing: Optional[Dict[str, Any]],
    costs: Optional[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    r = {**DEFAULT_RULES, **(rules or {})}
    s = {**DEFAULT_SESSION, **(session or {})}
    e = {**DEFAULT_EXITS, **(exits or {})}
    z = {**DEFAULT_SIZING, **(sizing or {})}
    c = {**DEFAULT_COSTS, **(costs or {})}

    if not isinstance(r["allowed_directions"], list) or not r["allowed_directions"]:
        raise LabError("invalid_rules")
    if any(d not in DIRECTIONS for d in r["allowed_directions"]):
        raise LabError("invalid_rules")
    if not isinstance(r["entry_on"], list) or not r["entry_on"]:
        raise LabError("invalid_rules")
    if int(r["cooldown_bars"]) < 0:
        raise LabError("invalid_rules")
    if r["sma_filter_length"] is not None and int(r["sma_filter_length"]) < 2:
        raise LabError("invalid_rules")

    start_min = _validate_hhmm(s["start_utc_hhmm"])
    end_min = _validate_hhmm(s["end_utc_hhmm"])
    if (start_min is None) != (end_min is None):
        raise LabError("invalid_session")
    if not isinstance(s["allowed_weekdays"], list) or not s["allowed_weekdays"]:
        raise LabError("invalid_session")
    if any(type(d) is not int or not (0 <= d <= 6) for d in s["allowed_weekdays"]):
        raise LabError("invalid_session")

    if e["stop_loss_pct"] is not None and float(e["stop_loss_pct"]) <= 0:
        raise LabError("invalid_exits")
    if e["take_profit_pct"] is not None and float(e["take_profit_pct"]) <= 0:
        raise LabError("invalid_exits")
    if e["trailing_stop_pct"] is not None and float(e["trailing_stop_pct"]) <= 0:
        raise LabError("invalid_exits")
    if e["max_hold_bars"] is not None and int(e["max_hold_bars"]) < 1:
        raise LabError("invalid_exits")

    if not (0 < float(z["risk_pct_per_trade"]) <= 100):
        raise LabError("invalid_sizing")
    if not (0 < float(z["max_exposure_pct"]) <= 100):
        raise LabError("invalid_sizing")
    if int(z["max_open_positions"]) < 1:
        raise LabError("invalid_sizing")
    if not (0 < float(z["daily_loss_limit_pct"]) <= 100):
        raise LabError("invalid_sizing")
    if float(z["lot_size"]) <= 0:
        raise LabError("invalid_sizing")

    if float(c["fee_bps"]) < 0 or float(c["slippage_bps"]) < 0:
        raise LabError("invalid_costs")

    return {"rules": r, "session": s, "exits": e, "sizing": z, "costs": c}


def _decode_strategy(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    return dict(row)


def _decode_version(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    for key in ("rules", "session", "exits", "sizing", "costs"):
        item[key] = json.loads(item[key]) if isinstance(item[key], str) else item[key]
    item["config_hash"] = compute_strategy_version_hash(item)
    return item


def _decode_backtest(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    for key in ("config", "metrics", "trades", "signals"):
        item[key] = json.loads(item[key]) if isinstance(item[key], str) else item[key]
    return item


def _resolve_strategy(db, slug_or_id: str):
    row = db.execute(
        "SELECT * FROM trading_strategies WHERE slug=? OR id=?",
        (slug_or_id, slug_or_id),
    ).fetchone()
    if row is None:
        raise LabError("not_found")
    return row


def create_strategy(
    store,
    *,
    slug: str,
    name: str,
    description: Optional[str] = None,
    symbol: Optional[str] = None,
    timeframe: Optional[str] = None,
    fidelity: str = "approximate",
) -> Dict[str, Any]:
    slug = _validate_slug(slug)
    name = _validate_non_empty(name)
    fidelity = _validate_fidelity(fidelity)
    now = _now()
    strategy_id = uuid4().hex
    with store._transaction() as db:
        if db.execute("SELECT 1 FROM trading_strategies WHERE slug=?", (slug,)).fetchone():
            raise LabError("duplicate_strategy")
        db.execute(
            """INSERT INTO trading_strategies
               (id, slug, name, description, symbol, timeframe, fidelity, status, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,'draft',?,?)""",
            (
                strategy_id, slug, name, description,
                symbol.upper() if symbol else None, timeframe, fidelity, now, now,
            ),
        )
        row = db.execute("SELECT * FROM trading_strategies WHERE id=?", (strategy_id,)).fetchone()
        return _decode_strategy(row)


def list_strategies(store) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        rows = db.execute(
            "SELECT * FROM trading_strategies ORDER BY created_at DESC, slug ASC"
        ).fetchall()
        return [_decode_strategy(r) for r in rows]


def get_strategy(store, slug_or_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = _resolve_strategy(db, slug_or_id)
        strat = _decode_strategy(row)
        versions = db.execute(
            "SELECT * FROM strategy_versions WHERE strategy_id=? ORDER BY version ASC",
            (strat["id"],),
        ).fetchall()
        strat["versions"] = [_decode_version(v) for v in versions]
        return strat


def create_strategy_version(
    store,
    slug_or_id: str,
    *,
    indicator_version_id: Optional[str] = None,
    rules: Optional[Dict[str, Any]] = None,
    session: Optional[Dict[str, Any]] = None,
    exits: Optional[Dict[str, Any]] = None,
    sizing: Optional[Dict[str, Any]] = None,
    costs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = _merge_and_validate_config(rules, session, exits, sizing, costs)
    now = _now()
    version_id = uuid4().hex
    with store._transaction() as db:
        strat = _resolve_strategy(db, slug_or_id)
        if indicator_version_id is not None:
            iv = db.execute(
                "SELECT id FROM indicator_versions WHERE id=?",
                (indicator_version_id,),
            ).fetchone()
            if iv is None:
                raise LabError("not_found")
        next_ver = db.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM strategy_versions WHERE strategy_id=?",
            (strat["id"],),
        ).fetchone()[0]
        db.execute(
            """INSERT INTO strategy_versions
               (id, strategy_id, version, indicator_version_id, rules, session,
                exits, sizing, costs, status, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,'draft',?)""",
            (
                version_id, strat["id"], next_ver, indicator_version_id,
                json.dumps(cfg["rules"], sort_keys=True),
                json.dumps(cfg["session"], sort_keys=True),
                json.dumps(cfg["exits"], sort_keys=True),
                json.dumps(cfg["sizing"], sort_keys=True),
                json.dumps(cfg["costs"], sort_keys=True),
                now,
            ),
        )
        row = db.execute("SELECT * FROM strategy_versions WHERE id=?", (version_id,)).fetchone()
        return _decode_version(row)


def list_strategy_versions(store, slug_or_id: str) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        strat = _resolve_strategy(db, slug_or_id)
        rows = db.execute(
            "SELECT * FROM strategy_versions WHERE strategy_id=? ORDER BY version ASC",
            (strat["id"],),
        ).fetchall()
        return [_decode_version(r) for r in rows]


def get_strategy_version(store, version_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = db.execute("SELECT * FROM strategy_versions WHERE id=?", (version_id,)).fetchone()
        return _decode_version(row)


_FORBIDDEN_CODE_KEYS = frozenset({"code", "python", "script", "eval", "exec", "lambda", "source_code", "handler"})


def _reject_code_keys(obj: Any) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).strip().lower() in _FORBIDDEN_CODE_KEYS:
                raise LabError("invalid_input")
            _reject_code_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _reject_code_keys(item)


def build_draft_from_spec(spec: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Build a deterministic strategy draft config from a validated schema dict.

    Rejects unknown top-level keys and any executable code fields at any depth.
    """
    if not isinstance(spec, dict):
        raise LabError("invalid_input")
    allowed_sections = {"rules", "session", "exits", "sizing", "costs"}
    forbidden_keys = set(spec.keys()) - allowed_sections
    if forbidden_keys:
        raise LabError("invalid_input")
    _reject_code_keys(spec)
    return _merge_and_validate_config(
        spec.get("rules"),
        spec.get("session"),
        spec.get("exits"),
        spec.get("sizing"),
        spec.get("costs"),
    )


def diff_strategy_versions(store, from_version_id: str, to_version_id: str) -> Dict[str, Any]:
    """Compute a structured, auditable diff between two strategy versions."""
    left = get_strategy_version(store, from_version_id)
    right = get_strategy_version(store, to_version_id)
    if left["strategy_id"] != right["strategy_id"]:
        raise LabError("invalid_input")

    changes: Dict[str, Any] = {}
    for field in ("indicator_version_id", "status", "rules", "session", "exits", "sizing", "costs"):
        if left.get(field) != right.get(field):
            if isinstance(left.get(field), dict) and isinstance(right.get(field), dict):
                sub_keys = sorted(set(left[field]) | set(right[field]))
                section_diff = {
                    k: {"from": left[field].get(k), "to": right[field].get(k)}
                    for k in sub_keys
                    if left[field].get(k) != right[field].get(k)
                }
                if section_diff:
                    changes[field] = section_diff
            else:
                changes[field] = {"from": left.get(field), "to": right.get(field)}

    return {
        "strategy_id": left["strategy_id"],
        "from_version": {"id": left["id"], "version": left["version"], "config_hash": left["config_hash"]},
        "to_version": {"id": right["id"], "version": right["version"], "config_hash": right["config_hash"]},
        "identical": left["config_hash"] == right["config_hash"] and left["status"] == right["status"],
        "changes": changes,
    }


def approve_strategy_version(
    store,
    version_id: str,
    *,
    approved_by: Optional[str] = None,
    authenticated_identity: Optional[str] = None,
    approval_note: Optional[str] = None,
    confirm_approximate: bool = False,
) -> Dict[str, Any]:
    effective_approver = resolve_approver(authenticated_identity, approved_by)
    now = _now()
    with store._transaction() as db:
        ver = db.execute("SELECT * FROM strategy_versions WHERE id=?", (version_id,)).fetchone()
        if ver is None:
            raise LabError("not_found")
        check_strategy_approval_eligibility(
            db,
            ver,
            confirm_approximate=confirm_approximate,
        )
        db.execute(
            """UPDATE strategy_versions
               SET status='approved', approved_by=?, approval_note=?, approved_at=?
               WHERE id=?""",
            (effective_approver, approval_note, now, version_id),
        )
        db.execute(
            "UPDATE trading_strategies SET status='approved', updated_at=? WHERE id=?",
            (now, ver["strategy_id"]),
        )
        updated = db.execute("SELECT * FROM strategy_versions WHERE id=?", (version_id,)).fetchone()
        return _decode_version(updated)


def deprecate_strategy_version(
    store,
    version_id: str,
    *,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    now = _now()
    with store._transaction() as db:
        ver = db.execute("SELECT * FROM strategy_versions WHERE id=?", (version_id,)).fetchone()
        if ver is None:
            raise LabError("not_found")
        db.execute(
            """UPDATE strategy_versions
               SET status='deprecated', approval_note=COALESCE(?, approval_note)
               WHERE id=?""",
            (reason, version_id),
        )
        updated = db.execute("SELECT * FROM strategy_versions WHERE id=?", (version_id,)).fetchone()
        return _decode_version(updated)


# ---------------------------------------------------------------------------
# Deterministic rule evaluation & historical replay engine
# ---------------------------------------------------------------------------

def _in_session(dt: datetime, session: Dict[str, Any]) -> bool:
    if dt.weekday() not in session["allowed_weekdays"]:
        return False
    start_min = _validate_hhmm(session.get("start_utc_hhmm"))
    end_min = _validate_hhmm(session.get("end_utc_hhmm"))
    if start_min is None or end_min is None:
        return True
    cur = dt.hour * 60 + dt.minute
    if start_min <= end_min:
        return start_min <= cur <= end_min
    return cur >= start_min or cur <= end_min


def evaluate_strategy_signals(
    bars_input: List[Dict[str, Any]],
    indicator_signals: List[Dict[str, Any]],
    rules: Optional[Dict[str, Any]] = None,
    session: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Filter confirmed indicator signals through strategy rules and session constraints.

    Zero lookahead: a signal is mapped strictly to the first closed bar at or after
    its ``confirmed_at`` timestamp. Signals confirmed after the last bar are ignored.
    """
    bars = _validate_bars(bars_input)
    cfg = _merge_and_validate_config(rules, session, None, None, None)
    r = cfg["rules"]
    s = cfg["session"]

    allowed_dirs = set(r["allowed_directions"])
    entry_kinds = set(r["entry_on"])
    cooldown = int(r["cooldown_bars"])
    sma_len = int(r["sma_filter_length"]) if r["sma_filter_length"] is not None else None

    bar_dts = [b["dt"] for b in bars]
    closes = [b["close"] for b in bars]

    # Sort deterministically by confirmed_at
    ordered = sorted(indicator_signals, key=lambda sig: _parse_iso(sig["confirmed_at"]))
    emitted: List[Dict[str, Any]] = []
    last_emit_idx: Optional[int] = None

    for sig in ordered:
        direction = sig.get("direction")
        kind = sig.get("signal_kind")
        if direction not in allowed_dirs or kind not in entry_kinds:
            continue
        conf_dt = _parse_iso(sig["confirmed_at"])
        if conf_dt > bar_dts[-1]:
            continue
        # Find earliest bar index where bar_time >= confirmed_at
        idx = next((i for i, bdt in enumerate(bar_dts) if bdt >= conf_dt), None)
        if idx is None:
            continue
        if not _in_session(bar_dts[idx], s):
            continue
        if last_emit_idx is not None and (idx - last_emit_idx) <= cooldown:
            continue
        if sma_len is not None:
            if idx + 1 < sma_len:
                continue
            sma_val = sum(closes[idx - sma_len + 1 : idx + 1]) / sma_len
            if direction == "bullish" and closes[idx] < sma_val:
                continue
            if direction == "bearish" and closes[idx] > sma_val:
                continue
        last_emit_idx = idx
        emitted.append({
            "bar_index": idx,
            "bar_time": bars[idx]["time"],
            "confirmed_at": bar_dts[idx].isoformat(),
            "source_confirmed_at": conf_dt.isoformat(),
            "direction": direction,
            "signal_kind": kind,
            "signal_close": closes[idx],
        })
    return emitted


def _apply_slippage(price: float, direction: str, is_entry: bool, slip_bps: float) -> float:
    frac = slip_bps / 10_000.0
    if (direction == "bullish" and is_entry) or (direction == "bearish" and not is_entry):
        return price * (1.0 + frac)
    return price * (1.0 - frac)


def _compute_qty(
    equity: float,
    entry_price: float,
    stop_distance: float,
    sizing: Dict[str, Any],
) -> float:
    risk_budget = equity * (float(sizing["risk_pct_per_trade"]) / 100.0)
    max_exposure = equity * (float(sizing["max_exposure_pct"]) / 100.0)
    lot = float(sizing["lot_size"])
    if entry_price <= 0 or stop_distance <= 0:
        return 0.0
    qty_by_risk = risk_budget / stop_distance
    qty_by_exposure = max_exposure / entry_price
    raw_qty = min(qty_by_risk, qty_by_exposure)
    return math.floor(raw_qty / lot) * lot


def replay_bars(
    bars_input: List[Dict[str, Any]],
    strategy_signals: List[Dict[str, Any]],
    *,
    exits: Optional[Dict[str, Any]] = None,
    sizing: Optional[Dict[str, Any]] = None,
    costs: Optional[Dict[str, Any]] = None,
    initial_capital: float = 100_000.0,
    same_bar_policy: str = "stop_first",
) -> Dict[str, Any]:
    """Simulate trades strictly on closed bars with next-bar-open fills."""
    if same_bar_policy not in SAME_BAR_POLICIES:
        raise LabError("invalid_input")
    if initial_capital <= 0:
        raise LabError("invalid_input")
    bars = _validate_bars(bars_input)
    cfg = _merge_and_validate_config(None, None, exits, sizing, costs)
    ex = cfg["exits"]
    sz = cfg["sizing"]
    co = cfg["costs"]

    fee_rate = float(co["fee_bps"]) / 10_000.0
    slip_bps = float(co["slippage_bps"])
    sl_pct = float(ex["stop_loss_pct"]) / 100.0 if ex["stop_loss_pct"] is not None else None
    tp_pct = float(ex["take_profit_pct"]) / 100.0 if ex["take_profit_pct"] is not None else None
    trail_pct = float(ex["trailing_stop_pct"]) / 100.0 if ex["trailing_stop_pct"] is not None else None
    max_hold = int(ex["max_hold_bars"]) if ex["max_hold_bars"] is not None else None
    max_open = int(sz["max_open_positions"])
    daily_loss_limit = float(sz["daily_loss_limit_pct"]) / 100.0

    # Schedule entries at bar_index + 1 open (never at the signal bar close).
    pending_by_entry_idx: Dict[int, List[Dict[str, Any]]] = {}
    for sig in strategy_signals:
        entry_idx = sig["bar_index"] + 1
        if entry_idx < len(bars):
            pending_by_entry_idx.setdefault(entry_idx, []).append(sig)

    cash = float(initial_capital)
    peak_equity = float(initial_capital)
    max_drawdown = 0.0
    open_positions: List[Dict[str, Any]] = []
    trades: List[Dict[str, Any]] = []
    skipped_signals: List[Dict[str, Any]] = []
    day_realized: Dict[str, float] = {}
    day_start_equity: Dict[str, float] = {}

    for i, bar in enumerate(bars):
        day_key = bar["dt"].date().isoformat()
        if day_key not in day_start_equity:
            day_start_equity[day_key] = cash
            day_realized[day_key] = 0.0

        # 1. Process pending entries at bar open.
        for sig in pending_by_entry_idx.get(i, []):
            if len(open_positions) >= max_open:
                skipped_signals.append({"signal": sig, "reason": "max_open_positions"})
                continue
            if day_realized[day_key] <= -(day_start_equity[day_key] * daily_loss_limit):
                skipped_signals.append({"signal": sig, "reason": "daily_loss_limit"})
                continue
            direction = sig["direction"]
            raw_entry = bar["open"]
            entry_fill = _apply_slippage(raw_entry, direction, True, slip_bps)
            stop_dist = entry_fill * (sl_pct if sl_pct is not None else 0.01)
            qty = _compute_qty(cash, entry_fill, stop_dist, sz)
            if qty <= 0:
                skipped_signals.append({"signal": sig, "reason": "size_zero"})
                continue
            notional = qty * entry_fill
            entry_fee = notional * fee_rate
            if notional + entry_fee > cash:
                skipped_signals.append({"signal": sig, "reason": "insufficient_cash"})
                continue
            entry_slip_cost = abs(entry_fill - raw_entry) * qty
            cash -= notional + entry_fee
            stop_price = (
                entry_fill * (1.0 - sl_pct)
                if direction == "bullish"
                else entry_fill * (1.0 + sl_pct)
            ) if sl_pct is not None else None
            target_price = (
                entry_fill * (1.0 + tp_pct)
                if direction == "bullish"
                else entry_fill * (1.0 - tp_pct)
            ) if tp_pct is not None else None
            open_positions.append({
                "direction": direction,
                "signal_kind": sig["signal_kind"],
                "signal_confirmed_at": sig["confirmed_at"],
                "entry_idx": i,
                "entry_time": bar["time"],
                "raw_entry_price": raw_entry,
                "entry_price": entry_fill,
                "qty": qty,
                "entry_fee": entry_fee,
                "entry_slippage": entry_slip_cost,
                "stop_price": stop_price,
                "target_price": target_price,
                "extreme_price": entry_fill,
            })

        # 2. Evaluate exits on open positions.
        still_open: List[Dict[str, Any]] = []
        for pos in open_positions:
            direction = pos["direction"]
            stop_p = pos["stop_price"]
            target_p = pos["target_price"]
            exit_raw: Optional[float] = None
            exit_reason: Optional[str] = None
            same_bar_ambiguous = False

            # Gap checks at bar open take precedence over intrabar high/low.
            if direction == "bullish":
                if stop_p is not None and bar["open"] <= stop_p:
                    exit_raw, exit_reason = bar["open"], "stop_gap"
                elif target_p is not None and bar["open"] >= target_p:
                    exit_raw, exit_reason = bar["open"], "target_gap"
            else:
                if stop_p is not None and bar["open"] >= stop_p:
                    exit_raw, exit_reason = bar["open"], "stop_gap"
                elif target_p is not None and bar["open"] <= target_p:
                    exit_raw, exit_reason = bar["open"], "target_gap"

            if exit_raw is None:
                hit_stop = stop_p is not None and (
                    (direction == "bullish" and bar["low"] <= stop_p)
                    or (direction == "bearish" and bar["high"] >= stop_p)
                )
                hit_target = target_p is not None and (
                    (direction == "bullish" and bar["high"] >= target_p)
                    or (direction == "bearish" and bar["low"] <= target_p)
                )
                if hit_stop and hit_target:
                    same_bar_ambiguous = True
                    if same_bar_policy == "stop_first":
                        exit_raw, exit_reason = stop_p, "stop_loss"
                    elif same_bar_policy == "target_first":
                        exit_raw, exit_reason = target_p, "take_profit"
                    else:
                        exit_raw, exit_reason = bar["close"], "ambiguous_skip"
                elif hit_stop:
                    exit_raw, exit_reason = stop_p, "stop_loss"
                elif hit_target:
                    exit_raw, exit_reason = target_p, "take_profit"
                elif max_hold is not None and (i - pos["entry_idx"]) >= max_hold:
                    exit_raw, exit_reason = bar["close"], "max_hold"

            if exit_raw is not None:
                exit_fill = _apply_slippage(exit_raw, direction, False, slip_bps)
                exit_fee = pos["qty"] * exit_fill * fee_rate
                exit_slip_cost = abs(exit_fill - exit_raw) * pos["qty"]
                gross = (
                    (exit_fill - pos["entry_price"]) * pos["qty"]
                    if direction == "bullish"
                    else (pos["entry_price"] - exit_fill) * pos["qty"]
                )
                # Return original notional + gross pnl - exit fee (entry fee already deducted).
                cash += pos["qty"] * pos["entry_price"] + gross - exit_fee
                net = gross - pos["entry_fee"] - exit_fee
                day_realized[day_key] = day_realized.get(day_key, 0.0) + net
                trades.append({
                    "direction": direction,
                    "signal_kind": pos["signal_kind"],
                    "signal_confirmed_at": pos["signal_confirmed_at"],
                    "entry_time": pos["entry_time"],
                    "exit_time": bar["time"],
                    "entry_price": round(pos["entry_price"], 6),
                    "exit_price": round(exit_fill, 6),
                    "qty": pos["qty"],
                    "gross_pnl": round(gross, 6),
                    "fees": round(pos["entry_fee"] + exit_fee, 6),
                    "slippage": round(pos["entry_slippage"] + exit_slip_cost, 6),
                    "net_pnl": round(net, 6),
                    "exit_reason": exit_reason,
                    "same_bar_ambiguous": same_bar_ambiguous,
                })
            else:
                # Update trailing stop after bar closes for next bar only.
                if trail_pct is not None:
                    if direction == "bullish":
                        pos["extreme_price"] = max(pos["extreme_price"], bar["high"])
                        new_stop = pos["extreme_price"] * (1.0 - trail_pct)
                        if pos["stop_price"] is None or new_stop > pos["stop_price"]:
                            pos["stop_price"] = new_stop
                    else:
                        pos["extreme_price"] = min(pos["extreme_price"], bar["low"])
                        new_stop = pos["extreme_price"] * (1.0 + trail_pct)
                        if pos["stop_price"] is None or new_stop < pos["stop_price"]:
                            pos["stop_price"] = new_stop
                still_open.append(pos)
        open_positions = still_open

        # Mark-to-market equity for drawdown tracking.
        mtm = cash
        for pos in open_positions:
            unreal = (
                (bar["close"] - pos["entry_price"]) * pos["qty"]
                if pos["direction"] == "bullish"
                else (pos["entry_price"] - bar["close"]) * pos["qty"]
            )
            mtm += pos["qty"] * pos["entry_price"] + unreal
        if mtm > peak_equity:
            peak_equity = mtm
        if peak_equity > 0:
            dd = (peak_equity - mtm) / peak_equity
            if dd > max_drawdown:
                max_drawdown = dd

    # Force-close remaining open positions at final bar close? No: mark them open in metrics.
    final_equity = cash + sum(
        pos["qty"] * pos["entry_price"]
        + (
            (bars[-1]["close"] - pos["entry_price"]) * pos["qty"]
            if pos["direction"] == "bullish"
            else (pos["entry_price"] - bars[-1]["close"]) * pos["qty"]
        )
        for pos in open_positions
    )

    wins = [t["net_pnl"] for t in trades if t["net_pnl"] > 0]
    losses = [t["net_pnl"] for t in trades if t["net_pnl"] <= 0]
    gross_wins = sum(wins)
    gross_losses = abs(sum(losses))
    profit_factor = round(gross_wins / gross_losses, 4) if gross_losses > 0 else None
    net_pnl = sum(t["net_pnl"] for t in trades)
    total_fees = sum(t["fees"] for t in trades)
    total_slip = sum(t["slippage"] for t in trades)

    streak = 0
    max_losing_streak = 0
    for t in trades:
        if t["net_pnl"] <= 0:
            streak += 1
            if streak > max_losing_streak:
                max_losing_streak = streak
        else:
            streak = 0

    metrics = {
        "initial_capital": round(float(initial_capital), 2),
        "final_equity": round(final_equity, 2),
        "net_pnl": round(net_pnl, 4),
        "return_pct": round(((final_equity - initial_capital) / initial_capital) * 100.0, 4),
        "total_fees": round(total_fees, 4),
        "total_slippage": round(total_slip, 4),
        "trade_count": len(trades),
        "open_positions_at_end": len(open_positions),
        "skipped_count": len(skipped_signals),
        "win_rate": round(len(wins) / len(trades), 4) if trades else 0.0,
        "avg_win": round(sum(wins) / len(wins), 4) if wins else 0.0,
        "avg_loss": round(sum(losses) / len(losses), 4) if losses else 0.0,
        "expectancy": round(net_pnl / len(trades), 4) if trades else 0.0,
        "profit_factor": profit_factor,
        "max_drawdown_pct": round(max_drawdown * 100.0, 4),
        "max_losing_streak": max_losing_streak,
        "sparse_sample": len(trades) < 30,
        "same_bar_policy": same_bar_policy,
    }
    return {
        "metrics": metrics,
        "trades": trades,
        "skipped_signals": skipped_signals,
        "open_positions": open_positions,
    }


def run_backtest(
    store,
    version_id: str,
    symbol: str,
    timeframe: str,
    bars_input: List[Dict[str, Any]],
    *,
    split: str = "in_sample",
    indicator_signals: Optional[List[Dict[str, Any]]] = None,
    initial_capital: float = 100_000.0,
    same_bar_policy: str = "stop_first",
    run_kind: Optional[str] = None,
    data_source: Optional[str] = None,
    data_verified: bool = False,
    min_trades: int = DEFAULT_MIN_TRADES,
    min_coverage_ratio: float = DEFAULT_MIN_COVERAGE_RATIO,
    holidays: Optional[Any] = None,
    calendar_revision: Optional[str] = None,
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
    dataset_ref: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if split not in SPLITS:
        raise LabError("invalid_split")
    data_verified = parse_strict_bool(data_verified, field="invalid_input")
    bars = _validate_bars(bars_input)
    version = get_strategy_version(store, version_id)

    indicator_version: Optional[Dict[str, Any]] = None
    if version["indicator_version_id"] is not None:
        with store._transaction() as db:
            iv_row = db.execute(
                "SELECT * FROM indicator_versions WHERE id=?",
                (version["indicator_version_id"],),
            ).fetchone()
            if iv_row is not None:
                indicator_version = dict(iv_row)
                for key in ("parameters", "formula_spec", "open_questions"):
                    if isinstance(indicator_version.get(key), str):
                        indicator_version[key] = json.loads(indicator_version[key])

    resolved_signals, signal_origin, engine_name = resolve_indicator_signals(
        indicator_version,
        bars,
        supplied_signals=indicator_signals,
    )

    # Caller-supplied fixture signals are never eligible for approval.
    effective_run_kind = run_kind
    if signal_origin == "external_fixture" or not data_verified:
        effective_run_kind = "external_fixture"
    elif effective_run_kind is None:
        effective_run_kind = "verified_validation"

    effective_source = data_source or (
        "external_fixture" if effective_run_kind == "external_fixture" else "verified_feed"
    )

    strat_signals = evaluate_strategy_signals(
        bars, resolved_signals, rules=version["rules"], session=version["session"]
    )
    replay = replay_bars(
        bars,
        strat_signals,
        exits=version["exits"],
        sizing=version["sizing"],
        costs=version["costs"],
        initial_capital=initial_capital,
        same_bar_policy=same_bar_policy,
    )

    artifact = build_validation_artifact(
        version_id=version_id,
        version_config_hash=version["config_hash"],
        bars=bars,
        timeframe=timeframe,
        split=split,
        costs=version["costs"],
        trade_count=replay["metrics"]["trade_count"],
        signal_origin=signal_origin,
        indicator_engine=engine_name,
        indicator_signals=resolved_signals,
        run_kind=effective_run_kind,
        data_source=effective_source,
        data_verified=data_verified,
        min_trades=min_trades,
        min_coverage_ratio=min_coverage_ratio,
        holidays=holidays,
        calendar_revision=calendar_revision,
        range_start=range_start,
        range_end=range_end,
        dataset_ref=dataset_ref,
    )

    backtest_id = uuid4().hex
    now = _now()
    config = {
        "initial_capital": initial_capital,
        "same_bar_policy": same_bar_policy,
        "rules": version["rules"],
        "session": version["session"],
        "exits": version["exits"],
        "sizing": version["sizing"],
        "costs": version["costs"],
        "validation_artifact": artifact,
    }
    with store._transaction() as db:
        db.execute(
            """INSERT INTO strategy_backtests
               (id, strategy_version_id, split, symbol, timeframe, start_time, end_time,
                bar_count, config, metrics, trades, signals, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                backtest_id, version_id, split, symbol.upper(), timeframe,
                bars[0]["time"], bars[-1]["time"], len(bars),
                json.dumps(config, sort_keys=True),
                json.dumps(replay["metrics"], sort_keys=True),
                json.dumps(replay["trades"]),
                json.dumps(strat_signals),
                now,
            ),
        )
        row = db.execute("SELECT * FROM strategy_backtests WHERE id=?", (backtest_id,)).fetchone()
        return _decode_backtest(row)


def get_validation_artifact(
    store,
    version_id: str,
    *,
    backtest_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return the persisted validation artifact for a strategy version backtest."""
    with store._transaction() as db:
        if backtest_id is not None:
            row = db.execute(
                "SELECT * FROM strategy_backtests WHERE id=? AND strategy_version_id=?",
                (backtest_id, version_id),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT * FROM strategy_backtests WHERE strategy_version_id=? AND split='out_of_sample' "
                "ORDER BY created_at DESC LIMIT 1",
                (version_id,),
            ).fetchone()
        if row is None:
            raise LabError("not_found")
        decoded = _decode_backtest(row)
        artifact = (decoded.get("config") or {}).get("validation_artifact")
        if not isinstance(artifact, dict):
            raise LabError("validation_evidence_invalid")
        return {
            "backtest_id": decoded["id"],
            "strategy_version_id": decoded["strategy_version_id"],
            "split": decoded["split"],
            "metrics": decoded["metrics"],
            "validation_artifact": artifact,
        }


def list_backtests(store, version_id: str, *, split: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses = ["strategy_version_id=?"]
    params: List[Any] = [version_id]
    if split is not None:
        if split not in SPLITS:
            raise LabError("invalid_split")
        clauses.append("split=?")
        params.append(split)
    with store._transaction() as db:
        rows = db.execute(
            f"SELECT * FROM strategy_backtests WHERE {' AND '.join(clauses)} ORDER BY created_at DESC",
            tuple(params),
        ).fetchall()
        return [_decode_backtest(r) for r in rows]


def compare_replay_with_forward(
    bars_input: List[Dict[str, Any]],
    indicator_signals: List[Dict[str, Any]],
    forward_signals: List[Dict[str, Any]],
    *,
    rules: Optional[Dict[str, Any]] = None,
    session: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify historical replay emits the exact same signals as forward evaluation on identical bars."""
    replayed = evaluate_strategy_signals(bars_input, indicator_signals, rules=rules, session=session)

    def _key(sig: Dict[str, Any]):
        return (
            _parse_iso(sig["confirmed_at"]).isoformat(),
            sig["direction"],
            sig["signal_kind"],
        )

    rep_map = {_key(s): s for s in replayed}
    fwd_map = {_key(s): s for s in forward_signals}
    matched = sorted(set(rep_map) & set(fwd_map))
    missing_in_replay = [fwd_map[k] for k in sorted(set(fwd_map) - set(rep_map))]
    extra_in_replay = [rep_map[k] for k in sorted(set(rep_map) - set(fwd_map))]

    return {
        "replay_count": len(replayed),
        "forward_count": len(forward_signals),
        "matched_count": len(matched),
        "missing_in_replay": missing_in_replay,
        "extra_in_replay": extra_in_replay,
        "parity_ok": not missing_in_replay and not extra_in_replay,
    }
