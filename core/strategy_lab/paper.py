"""Isolated paper portfolios, call lifecycle, and manual account copy migration for Phase 6.

Pure Python (no numpy/pandas/network/broker imports) so it imports cleanly under
`python -S` and never touches production/live trading stores.

Safety guarantees:
- ``LIVE_EXECUTION_ENABLED = False`` (paper simulation only; no broker path).
- Positions are keyed by ``(account_id, symbol)`` so independent accounts can
  trade the same symbol without affecting each other or the manual account.
- Orders are deduplicated per account by ``execution_key`` across restarts.
- Execution is disabled by default until explicitly enabled, respects emergency
  pause, rejects stale quotes, enforces risk limits, and requires approved
  strategy versions for ``strategy_version`` orders.
- Direct calls record amendments, cancellations, and expiry chronologically
  without rewriting history or allowing retrospective fills after expiry or
  late discovery.
"""

import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from .eligibility import evaluate_strategy_execution_eligibility, parse_strict_bool
from .indicators import _parse_iso
from .media import LabError

LIVE_EXECUTION_ENABLED = False

ACCOUNT_KINDS = ("manual", "strategy", "direct_call")
ORDER_SIDES = ("buy", "sell")
SOURCE_KINDS = ("direct_call", "strategy_version", "manual_migration")
DIRECTIONS = ("bullish", "bearish")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

DEFAULT_RISK_LIMITS: Dict[str, Any] = {
    "risk_pct_per_trade": 1.0,
    "max_exposure_pct": 20.0,
    "max_open_positions": 5,
    "daily_loss_limit_pct": 3.0,
    "max_quote_age_seconds": 300,
    "fee_bps": 5.0,
    "slippage_bps": 5.0,
}


def _now_dt(now: Optional[datetime] = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _validate_slug(slug: Any) -> str:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise LabError("invalid_slug")
    return slug


def _validate_non_empty(value: Any, code: str = "invalid_input") -> str:
    if not isinstance(value, str) or not value.strip():
        raise LabError(code)
    return value.strip()


def _decode_account(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    item["paused"] = bool(item["paused"])
    item["execution_enabled"] = bool(item["execution_enabled"])
    item["risk_limits"] = json.loads(item["risk_limits"]) if isinstance(item["risk_limits"], str) else item["risk_limits"]
    return item


def _decode_call(db, row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    updates = db.execute(
        "SELECT * FROM stock_call_updates WHERE call_id=? ORDER BY event_time ASC, created_at ASC",
        (item["id"],),
    ).fetchall()
    item["updates"] = [
        {**dict(u), "payload": json.loads(u["payload"]) if isinstance(u["payload"], str) else u["payload"]}
        for u in updates
    ]
    return item


def _resolve_account(db, slug_or_id: str):
    row = db.execute(
        "SELECT * FROM paper_accounts WHERE slug=? OR id=?",
        (slug_or_id, slug_or_id),
    ).fetchone()
    if row is None:
        raise LabError("not_found")
    return row


def create_account(
    store,
    *,
    slug: str,
    name: str,
    kind: str = "strategy",
    currency: str = "INR",
    initial_capital: float = 100_000.0,
    execution_enabled: bool = False,
    risk_limits: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    execution_enabled = parse_strict_bool(execution_enabled, field="invalid_input")
    slug = _validate_slug(slug)
    name = _validate_non_empty(name)
    if kind not in ACCOUNT_KINDS:
        raise LabError("invalid_account_kind")
    if float(initial_capital) <= 0:
        raise LabError("invalid_input")
    limits = {**DEFAULT_RISK_LIMITS, **(risk_limits or {})}
    now = _now_dt().isoformat()
    account_id = uuid4().hex
    with store._transaction() as db:
        if db.execute("SELECT 1 FROM paper_accounts WHERE slug=?", (slug,)).fetchone():
            raise LabError("duplicate_account")
        db.execute(
            """INSERT INTO paper_accounts
               (id, slug, name, kind, currency, initial_capital, cash, paused,
                execution_enabled, risk_limits, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,0,?,?,?,?)""",
            (
                account_id, slug, name, kind, currency.upper(),
                float(initial_capital), float(initial_capital),
                1 if execution_enabled else 0,
                json.dumps(limits, sort_keys=True), now, now,
            ),
        )
        row = db.execute("SELECT * FROM paper_accounts WHERE id=?", (account_id,)).fetchone()
        return _decode_account(row)


def list_accounts(store) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        rows = db.execute("SELECT * FROM paper_accounts ORDER BY created_at DESC, slug ASC").fetchall()
        return [_decode_account(r) for r in rows]


def get_account(store, slug_or_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = _resolve_account(db, slug_or_id)
        acct = _decode_account(row)
        positions = db.execute(
            "SELECT * FROM paper_positions WHERE account_id=? ORDER BY symbol ASC",
            (acct["id"],),
        ).fetchall()
        orders = db.execute(
            "SELECT * FROM paper_orders WHERE account_id=? ORDER BY created_at DESC",
            (acct["id"],),
        ).fetchall()
        acct["positions"] = [dict(p) for p in positions]
        acct["orders"] = [dict(o) for o in orders]
        return acct


def set_paused(store, slug_or_id: str, paused: bool) -> Dict[str, Any]:
    paused = parse_strict_bool(paused, field="invalid_input")
    now = _now_dt().isoformat()
    with store._transaction() as db:
        row = _resolve_account(db, slug_or_id)
        db.execute(
            "UPDATE paper_accounts SET paused=?, updated_at=? WHERE id=?",
            (1 if paused else 0, now, row["id"]),
        )
        return _decode_account(db.execute("SELECT * FROM paper_accounts WHERE id=?", (row["id"],)).fetchone())


def set_execution_enabled(store, slug_or_id: str, enabled: bool) -> Dict[str, Any]:
    enabled = parse_strict_bool(enabled, field="invalid_input")
    now = _now_dt().isoformat()
    with store._transaction() as db:
        row = _resolve_account(db, slug_or_id)
        db.execute(
            "UPDATE paper_accounts SET execution_enabled=?, updated_at=? WHERE id=?",
            (1 if enabled else 0, now, row["id"]),
        )
        return _decode_account(db.execute("SELECT * FROM paper_accounts WHERE id=?", (row["id"],)).fetchone())


def migrate_manual_account_copy(
    store,
    snapshot: Dict[str, Any],
    *,
    slug: str = "manual-copy",
    name: str = "Manual Account (Migrated Copy)",
) -> Dict[str, Any]:
    """Import a read-only copy of a manual account snapshot into Strategy Lab.

    Reconciles cash, position quantities, and total cost basis before committing.
    Never modifies any external/live trading store.
    """
    slug = _validate_slug(slug)
    if not isinstance(snapshot, dict) or "cash" not in snapshot:
        raise LabError("invalid_snapshot")
    cash = float(snapshot["cash"])
    if cash < 0:
        raise LabError("invalid_snapshot")
    positions = snapshot.get("positions", [])
    if not isinstance(positions, list):
        raise LabError("invalid_snapshot")

    expected_cost_basis = 0.0
    normalized_positions = []
    seen_symbols = set()
    for pos in positions:
        sym = _validate_non_empty(pos.get("symbol"), "invalid_snapshot").upper()
        if sym in seen_symbols:
            raise LabError("invalid_snapshot")
        seen_symbols.add(sym)
        qty = float(pos["qty"])
        avg_price = float(pos["avg_price"])
        cost_basis = float(pos.get("cost_basis", qty * avg_price))
        if qty <= 0 or avg_price <= 0:
            raise LabError("invalid_snapshot")
        expected_cost_basis += cost_basis
        normalized_positions.append({
            "symbol": sym,
            "direction": pos.get("direction", "bullish"),
            "qty": qty,
            "avg_price": avg_price,
            "cost_basis": cost_basis,
        })

    initial_capital = float(snapshot.get("initial_capital", cash + expected_cost_basis))
    now = _now_dt().isoformat()
    with store._transaction() as db:
        existing = db.execute("SELECT * FROM paper_accounts WHERE slug=?", (slug,)).fetchone()
        if existing:
            acct = _decode_account(existing)
            pos_rows = db.execute(
                "SELECT * FROM paper_positions WHERE account_id=?", (acct["id"],)
            ).fetchall()
            actual_cost = sum(p["cost_basis"] for p in pos_rows)
            return {
                "account": acct,
                "migrated": False,
                "reconciled": abs(acct["cash"] - cash) < 1e-6 and abs(actual_cost - expected_cost_basis) < 1e-6,
                "expected_cash": cash,
                "actual_cash": acct["cash"],
                "expected_cost_basis": round(expected_cost_basis, 4),
                "actual_cost_basis": round(actual_cost, 4),
            }

        account_id = uuid4().hex
        db.execute(
            """INSERT INTO paper_accounts
               (id, slug, name, kind, currency, initial_capital, cash, paused,
                execution_enabled, risk_limits, created_at, updated_at)
               VALUES (?,?,?,'manual',?,?,?,0,0,?,?,?)""",
            (
                account_id, slug, name, snapshot.get("currency", "INR").upper(),
                initial_capital, cash, json.dumps(DEFAULT_RISK_LIMITS, sort_keys=True), now, now,
            ),
        )
        for pos in normalized_positions:
            db.execute(
                """INSERT INTO paper_positions
                   (account_id, symbol, direction, qty, avg_price, cost_basis,
                    stop_price, target_price, source_ref, strategy_version_id, opened_at, updated_at)
                   VALUES (?,?,?,?,?,?,NULL,NULL,'manual_migration',NULL,?,?)""",
                (
                    account_id, pos["symbol"], pos["direction"],
                    pos["qty"], pos["avg_price"], pos["cost_basis"], now, now,
                ),
            )
            db.execute(
                """INSERT INTO paper_orders
                   (id, account_id, execution_key, symbol, side, qty, price,
                    fees, slippage, realized_pnl, status, reject_reason,
                    source_kind, source_ref, strategy_version_id, signal_time, quote_time, created_at)
                   VALUES (?,?,?,?,'buy',?,?,0,0,0,'filled',NULL,'manual_migration','snapshot',NULL,NULL,?,?)""",
                (
                    uuid4().hex, account_id, f"migration:{pos['symbol']}",
                    pos["symbol"], pos["qty"], pos["avg_price"], now, now,
                ),
            )

        pos_rows = db.execute("SELECT * FROM paper_positions WHERE account_id=?", (account_id,)).fetchall()
        actual_cost = sum(p["cost_basis"] for p in pos_rows)
        acct = _decode_account(db.execute("SELECT * FROM paper_accounts WHERE id=?", (account_id,)).fetchone())
        reconciled = abs(acct["cash"] - cash) < 1e-6 and abs(actual_cost - expected_cost_basis) < 1e-6
        if not reconciled:
            raise LabError("reconciliation_failed")
        return {
            "account": acct,
            "migrated": True,
            "reconciled": True,
            "expected_cash": cash,
            "actual_cash": acct["cash"],
            "expected_cost_basis": round(expected_cost_basis, 4),
            "actual_cost_basis": round(actual_cost, 4),
            "position_count": len(pos_rows),
        }


# ---------------------------------------------------------------------------
# Direct stock calls lifecycle (immutable history + chronological updates)
# ---------------------------------------------------------------------------

def create_call(
    store,
    *,
    symbol: str,
    direction: str,
    published_at: str,
    discovered_at: str,
    expires_at: str,
    entry_price: Optional[float] = None,
    stop_price: Optional[float] = None,
    target_price: Optional[float] = None,
    creator: Optional[str] = None,
    source_id: Optional[str] = None,
) -> Dict[str, Any]:
    symbol = _validate_non_empty(symbol).upper()
    if direction not in DIRECTIONS:
        raise LabError("invalid_input")
    pub = _parse_iso(published_at).isoformat()
    disc = _parse_iso(discovered_at).isoformat()
    exp = _parse_iso(expires_at).isoformat()
    now = _now_dt().isoformat()
    call_id = uuid4().hex
    with store._transaction() as db:
        db.execute(
            """INSERT INTO stock_calls
               (id, source_id, creator, symbol, direction, entry_price, stop_price,
                target_price, status, published_at, discovered_at, expires_at, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,'active',?,?,?,?,?)""",
            (
                call_id, source_id, creator, symbol, direction,
                entry_price, stop_price, target_price, pub, disc, exp, now, now,
            ),
        )
        return _decode_call(db, db.execute("SELECT * FROM stock_calls WHERE id=?", (call_id,)).fetchone())


def get_call(store, call_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        return _decode_call(db, db.execute("SELECT * FROM stock_calls WHERE id=?", (call_id,)).fetchone())


def amend_call(
    store,
    call_id: str,
    *,
    event_time: str,
    stop_price: Optional[float] = None,
    target_price: Optional[float] = None,
    expires_at: Optional[str] = None,
    note: Optional[str] = None,
) -> Dict[str, Any]:
    evt = _parse_iso(event_time).isoformat()
    now = _now_dt().isoformat()
    payload: Dict[str, Any] = {}
    if stop_price is not None:
        payload["stop_price"] = float(stop_price)
    if target_price is not None:
        payload["target_price"] = float(target_price)
    if expires_at is not None:
        payload["expires_at"] = _parse_iso(expires_at).isoformat()
    if not payload:
        raise LabError("invalid_input")
    with store._transaction() as db:
        row = db.execute("SELECT * FROM stock_calls WHERE id=?", (call_id,)).fetchone()
        if row is None:
            raise LabError("not_found")
        if row["status"] in ("cancelled", "expired"):
            raise LabError("call_closed")
        db.execute(
            """INSERT INTO stock_call_updates (id, call_id, kind, payload, note, event_time, created_at)
               VALUES (?,?,'amend',?,?,?,?)""",
            (uuid4().hex, call_id, json.dumps(payload, sort_keys=True), note, evt, now),
        )
        db.execute(
            "UPDATE stock_calls SET status='amended', updated_at=? WHERE id=?",
            (now, call_id),
        )
        return _decode_call(db, db.execute("SELECT * FROM stock_calls WHERE id=?", (call_id,)).fetchone())


def cancel_call(store, call_id: str, *, event_time: str, note: Optional[str] = None) -> Dict[str, Any]:
    evt = _parse_iso(event_time).isoformat()
    now = _now_dt().isoformat()
    with store._transaction() as db:
        row = db.execute("SELECT * FROM stock_calls WHERE id=?", (call_id,)).fetchone()
        if row is None:
            raise LabError("not_found")
        db.execute(
            """INSERT INTO stock_call_updates (id, call_id, kind, payload, note, event_time, created_at)
               VALUES (?,?,'cancel','{}',?,?,?)""",
            (uuid4().hex, call_id, note, evt, now),
        )
        db.execute("UPDATE stock_calls SET status='cancelled', updated_at=? WHERE id=?", (now, call_id))
        return _decode_call(db, db.execute("SELECT * FROM stock_calls WHERE id=?", (call_id,)).fetchone())


def expire_calls(store, *, now: Optional[datetime] = None) -> int:
    cur = _now_dt(now)
    cur_iso = cur.isoformat()
    count = 0
    with store._transaction() as db:
        rows = db.execute(
            "SELECT * FROM stock_calls WHERE status IN ('active', 'amended')"
        ).fetchall()
        for row in rows:
            if _parse_iso(row["expires_at"]) <= cur:
                db.execute(
                    """INSERT INTO stock_call_updates (id, call_id, kind, payload, note, event_time, created_at)
                       VALUES (?,?,'expire','{}','expired without fill',?,?)""",
                    (uuid4().hex, row["id"], cur_iso, cur_iso),
                )
                db.execute(
                    "UPDATE stock_calls SET status='expired', updated_at=? WHERE id=?",
                    (cur_iso, row["id"]),
                )
                count += 1
    return count


# ---------------------------------------------------------------------------
# Guarded paper order execution & reconciliation
# ---------------------------------------------------------------------------

def execute_paper_order(
    store,
    slug_or_id: str,
    *,
    execution_key: str,
    symbol: str,
    side: str,
    qty: float,
    price: float,
    quote_time: str,
    source_kind: str,
    source_ref: str,
    strategy_version_id: Optional[str] = None,
    expected_config_hash: Optional[str] = None,
    signal_time: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Execute or reject a paper order with full risk, approval, stale-data, and idempotency guards."""
    execution_key = _validate_non_empty(execution_key)
    symbol = _validate_non_empty(symbol).upper()
    source_ref = _validate_non_empty(source_ref)
    if side not in ORDER_SIDES or source_kind not in SOURCE_KINDS:
        raise LabError("invalid_input")
    qty = float(qty)
    price = float(price)
    if not (math.isfinite(qty) and math.isfinite(price)) or qty <= 0 or price <= 0:
        raise LabError("invalid_input")
    qt = _parse_iso(quote_time)
    cur = _now_dt(now)
    cur_iso = cur.isoformat()

    with store._transaction() as db:
        acct_row = _resolve_account(db, slug_or_id)
        acct = _decode_account(acct_row)
        limits = acct["risk_limits"]

        # 1. Duplicate order prevention (restart-safe idempotency)
        existing = db.execute(
            "SELECT * FROM paper_orders WHERE account_id=? AND execution_key=?",
            (acct["id"], execution_key),
        ).fetchone()
        if existing:
            return {**dict(existing), "duplicate": True}

        # 2. Execution gate & pause checks
        reject_reason: Optional[str] = None
        if not acct["execution_enabled"]:
            reject_reason = "execution_disabled"
        elif acct["paused"] and side == "buy":
            reject_reason = "account_paused"
        elif qt > cur:
            reject_reason = "future_quote"
        elif (cur - qt).total_seconds() > float(limits["max_quote_age_seconds"]):
            reject_reason = "stale_quote"

        # 3. Centralized eligibility & approval gate for strategy orders
        if reject_reason is None and source_kind == "strategy_version":
            elig = evaluate_strategy_execution_eligibility(
                db,
                strategy_version_id,
                expected_config_hash=expected_config_hash,
            )
            if not elig["paper_execution_allowed"]:
                reject_reason = elig["reject_reason"] or "approval_required"

        # 4. Direct call expiry, cancellation & late-discovery checks (no retrospective fills)
        if reject_reason is None and source_kind == "direct_call":
            call = db.execute("SELECT * FROM stock_calls WHERE id=?", (source_ref,)).fetchone()
            if call is None:
                reject_reason = "call_not_found"
            elif call["status"] in ("cancelled", "expired"):
                reject_reason = f"call_{call['status']}"
            elif _parse_iso(call["discovered_at"]) > _parse_iso(call["expires_at"]):
                reject_reason = "late_discovery"
            elif cur > _parse_iso(call["expires_at"]):
                reject_reason = "call_expired"

        fee_rate = float(limits.get("fee_bps", 5.0)) / 10_000.0
        slip_rate = float(limits.get("slippage_bps", 5.0)) / 10_000.0
        fill_price = price * (1.0 + slip_rate) if side == "buy" else price * (1.0 - slip_rate)
        slippage_cost = abs(fill_price - price) * qty
        notional = qty * fill_price
        fees = notional * fee_rate
        realized_pnl = 0.0

        # 5. Risk limits on entries (buys)
        if reject_reason is None and side == "buy":
            pos_count = db.execute(
                "SELECT COUNT(*) FROM paper_positions WHERE account_id=?",
                (acct["id"],),
            ).fetchone()[0]
            existing_pos_row = db.execute(
                "SELECT cost_basis FROM paper_positions WHERE account_id=? AND symbol=?",
                (acct["id"], symbol),
            ).fetchone()
            has_pos = existing_pos_row is not None
            existing_symbol_exposure = float(existing_pos_row["cost_basis"]) if existing_pos_row else 0.0
            aggregate_exposure = existing_symbol_exposure + notional
            total_open_exposure = float(
                db.execute(
                    "SELECT COALESCE(SUM(cost_basis), 0.0) FROM paper_positions WHERE account_id=?",
                    (acct["id"],),
                ).fetchone()[0]
            )
            max_total_pct = float(limits.get("max_total_exposure_pct", 100.0))
            if not has_pos and pos_count >= int(limits["max_open_positions"]):
                reject_reason = "max_open_positions"
            elif aggregate_exposure > acct["initial_capital"] * (float(limits["max_exposure_pct"]) / 100.0):
                reject_reason = "max_exposure_exceeded"
            elif total_open_exposure + notional > acct["initial_capital"] * (max_total_pct / 100.0):
                reject_reason = "max_total_exposure_exceeded"
            elif notional + fees > acct["cash"]:
                reject_reason = "insufficient_cash"
            else:
                today_prefix = cur.date().isoformat()
                day_pnl = db.execute(
                    "SELECT COALESCE(SUM(realized_pnl), 0) FROM paper_orders "
                    "WHERE account_id=? AND status='filled' AND created_at LIKE ?",
                    (acct["id"], f"{today_prefix}%"),
                ).fetchone()[0]
                if day_pnl <= -(acct["initial_capital"] * (float(limits["daily_loss_limit_pct"]) / 100.0)):
                    reject_reason = "daily_loss_limit"

        if reject_reason is None and side == "sell":
            pos = db.execute(
                "SELECT * FROM paper_positions WHERE account_id=? AND symbol=?",
                (acct["id"], symbol),
            ).fetchone()
            if pos is None or pos["qty"] < qty:
                reject_reason = "insufficient_position"

        order_id = uuid4().hex
        if reject_reason is not None:
            fk_sv_id = strategy_version_id
            if fk_sv_id is not None:
                if db.execute("SELECT 1 FROM strategy_versions WHERE id=?", (fk_sv_id,)).fetchone() is None:
                    fk_sv_id = None
            db.execute(
                """INSERT INTO paper_orders
                   (id, account_id, execution_key, symbol, side, qty, price,
                    fees, slippage, realized_pnl, status, reject_reason,
                    source_kind, source_ref, strategy_version_id, signal_time, quote_time, created_at)
                   VALUES (?,?,?,?,?,?,?,0,0,0,'rejected',?,?,?,?,?,?,?)""",
                (
                    order_id, acct["id"], execution_key, symbol, side, qty, price,
                    reject_reason, source_kind, source_ref, fk_sv_id,
                    signal_time, qt.isoformat(), cur_iso,
                ),
            )
            row = db.execute("SELECT * FROM paper_orders WHERE id=?", (order_id,)).fetchone()
            return {**dict(row), "duplicate": False}

        # Execute fill atomically
        new_cash = acct["cash"]
        if side == "buy":
            new_cash -= notional + fees
            existing_pos = db.execute(
                "SELECT * FROM paper_positions WHERE account_id=? AND symbol=?",
                (acct["id"], symbol),
            ).fetchone()
            if existing_pos:
                total_qty = existing_pos["qty"] + qty
                total_cost = existing_pos["cost_basis"] + notional
                db.execute(
                    """UPDATE paper_positions
                       SET qty=?, avg_price=?, cost_basis=?, updated_at=?
                       WHERE account_id=? AND symbol=?""",
                    (total_qty, total_cost / total_qty, total_cost, cur_iso, acct["id"], symbol),
                )
            else:
                db.execute(
                    """INSERT INTO paper_positions
                       (account_id, symbol, direction, qty, avg_price, cost_basis,
                        stop_price, target_price, source_ref, strategy_version_id, opened_at, updated_at)
                       VALUES (?,?,'bullish',?,?,?,NULL,NULL,?,?,?,?)""",
                    (
                        acct["id"], symbol, qty, fill_price, notional,
                        source_ref, strategy_version_id, cur_iso, cur_iso,
                    ),
                )
            if source_kind == "direct_call":
                db.execute("UPDATE stock_calls SET status='filled', updated_at=? WHERE id=?", (cur_iso, source_ref))
        else:
            pos = db.execute(
                "SELECT * FROM paper_positions WHERE account_id=? AND symbol=?",
                (acct["id"], symbol),
            ).fetchone()
            cost_removed = pos["avg_price"] * qty
            realized_pnl = (notional - cost_removed) - fees
            new_cash += notional - fees
            rem_qty = pos["qty"] - qty
            if rem_qty <= 1e-9:
                db.execute(
                    "DELETE FROM paper_positions WHERE account_id=? AND symbol=?",
                    (acct["id"], symbol),
                )
            else:
                db.execute(
                    """UPDATE paper_positions
                       SET qty=?, cost_basis=?, updated_at=?
                       WHERE account_id=? AND symbol=?""",
                    (rem_qty, pos["avg_price"] * rem_qty, cur_iso, acct["id"], symbol),
                )

        db.execute(
            "UPDATE paper_accounts SET cash=?, updated_at=? WHERE id=?",
            (new_cash, cur_iso, acct["id"]),
        )
        db.execute(
            """INSERT INTO paper_orders
               (id, account_id, execution_key, symbol, side, qty, price,
                fees, slippage, realized_pnl, status, reject_reason,
                source_kind, source_ref, strategy_version_id, signal_time, quote_time, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,'filled',NULL,?,?,?,?,?,?)""",
            (
                order_id, acct["id"], execution_key, symbol, side, qty, fill_price,
                fees, slippage_cost, realized_pnl, source_kind, source_ref,
                strategy_version_id, signal_time, qt.isoformat(), cur_iso,
            ),
        )
        row = db.execute("SELECT * FROM paper_orders WHERE id=?", (order_id,)).fetchone()
        return {**dict(row), "duplicate": False}


def reconcile_account(store, slug_or_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        acct = _decode_account(_resolve_account(db, slug_or_id))
        positions = db.execute(
            "SELECT * FROM paper_positions WHERE account_id=?", (acct["id"],)
        ).fetchall()
        orders = db.execute(
            "SELECT * FROM paper_orders WHERE account_id=?", (acct["id"],)
        ).fetchall()
        total_cost = sum(p["cost_basis"] for p in positions)
        filled = [o for o in orders if o["status"] == "filled"]
        rejected = [o for o in orders if o["status"] == "rejected"]
        total_fees = sum(o["fees"] for o in filled)
        total_realized = sum(o["realized_pnl"] for o in filled)
        return {
            "account_id": acct["id"],
            "slug": acct["slug"],
            "kind": acct["kind"],
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "initial_capital": round(acct["initial_capital"], 4),
            "cash": round(acct["cash"], 4),
            "cost_basis": round(total_cost, 4),
            "book_equity": round(acct["cash"] + total_cost, 4),
            "realized_pnl": round(total_realized, 4),
            "total_fees": round(total_fees, 4),
            "position_count": len(positions),
            "filled_order_count": len(filled),
            "rejected_order_count": len(rejected),
            "reconciled": True,
        }
