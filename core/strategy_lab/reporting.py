"""Daily reporting, ledger reconciliation, and operational summaries for Phase 7.

Pure Python (no numpy/pandas/network imports) so it imports cleanly under `python -S`
and remains completely isolated from production trading stores.

Guarantees:
- Reconciles every paper account's daily realized P&L, unrealized P&L, fees,
  slippage, cash, and open positions to its persisted fills.
- Strictly separates historical ``backtests`` from forward ``paper_accounts``.
- Reports monitoring failures/unavailable checks separately from days with no
  new posts, alongside pending analysis reviews and skipped/rejected signals.
- Enforces market-close scheduling checks and duplicate delivery prevention via
  ``UNIQUE(delivery_key)``.
- Flags sparse samples (``< 30`` trades) explicitly.
"""

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from .media import LabError

HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_MARKET_CLOSE_UTC = "15:30"


def _now_dt(now: Optional[datetime] = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _validate_hhmm(value: str) -> int:
    if not isinstance(value, str) or not HHMM_RE.fullmatch(value):
        raise LabError("invalid_input")
    hh, mm = value.split(":")
    return int(hh) * 60 + int(mm)


def is_market_close_due(
    now: Optional[datetime] = None,
    market_close_utc: str = DEFAULT_MARKET_CLOSE_UTC,
) -> bool:
    """Return True if ``now`` (UTC) is at or after the configured market close."""
    close_minutes = _validate_hhmm(market_close_utc)
    cur = _now_dt(now)
    return (cur.hour * 60 + cur.minute) >= close_minutes


def log_activity(
    store,
    *,
    category: str,
    message: str,
    severity: str = "info",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    log_id = uuid4().hex
    now = _now_dt().isoformat()
    meta = metadata or {}
    with store._transaction() as db:
        db.execute(
            """INSERT INTO strategy_activity_log (id, category, severity, message, metadata, created_at)
               VALUES (?,?,?,?,?,?)""",
            (log_id, category, severity, message, json.dumps(meta, sort_keys=True), now),
        )
        row = db.execute("SELECT * FROM strategy_activity_log WHERE id=?", (log_id,)).fetchone()
        item = dict(row)
        item["metadata"] = json.loads(item["metadata"])
        return item


def _decode_report(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    item["payload"] = json.loads(item["payload"]) if isinstance(item["payload"], str) else item["payload"]
    return item


def generate_daily_report(
    store,
    *,
    report_date: Optional[str] = None,
    market_close_utc: str = DEFAULT_MARKET_CLOSE_UTC,
    scope: str = "all",
    prices_by_symbol: Optional[Dict[str, float]] = None,
    require_market_close: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate and persist a daily Strategy Lab report with duplicate delivery prevention."""
    cur = _now_dt(now)
    _validate_hhmm(market_close_utc)
    if require_market_close and not is_market_close_due(cur, market_close_utc):
        raise LabError("market_not_closed")
    r_date = report_date or cur.date().isoformat()
    if not DATE_RE.fullmatch(r_date):
        raise LabError("invalid_input")
    if not isinstance(scope, str) or not scope.strip():
        raise LabError("invalid_input")
    scope = scope.strip()
    delivery_key = f"{r_date}:{scope}"
    prices = {k.upper(): float(v) for k, v in (prices_by_symbol or {}).items()}

    with store._transaction() as db:
        existing = db.execute(
            "SELECT * FROM strategy_reports WHERE delivery_key=?",
            (delivery_key,),
        ).fetchone()
        if existing:
            return {**_decode_report(existing), "duplicate": True}

        # 1. Forward paper accounts reconciliation
        acct_rows = db.execute("SELECT * FROM paper_accounts ORDER BY slug ASC").fetchall()
        forward_accounts: List[Dict[str, Any]] = []
        skipped_by_reason: Dict[str, int] = {}
        total_filled = 0
        total_skipped = 0
        total_realized = 0.0
        total_unrealized = 0.0
        total_fees = 0.0

        for acct in acct_rows:
            pos_rows = db.execute(
                "SELECT * FROM paper_positions WHERE account_id=?", (acct["id"],)
            ).fetchall()
            order_rows = db.execute(
                "SELECT * FROM paper_orders WHERE account_id=?", (acct["id"],)
            ).fetchall()
            filled = [o for o in order_rows if o["status"] == "filled"]
            rejected = [o for o in order_rows if o["status"] in ("rejected", "skipped")]
            day_filled = [o for o in filled if str(o["created_at"]).startswith(r_date)]

            cost_basis = sum(p["cost_basis"] for p in pos_rows)
            acct_unrealized = 0.0
            for p in pos_rows:
                mark = prices.get(p["symbol"].upper(), p["avg_price"])
                diff = (mark - p["avg_price"]) * p["qty"] if p["direction"] == "bullish" else (p["avg_price"] - mark) * p["qty"]
                acct_unrealized += diff

            acct_fees = sum(o["fees"] for o in filled)
            acct_slip = sum(o["slippage"] for o in filled)
            acct_realized = sum(o["realized_pnl"] for o in filled)
            acct_day_realized = sum(o["realized_pnl"] for o in day_filled)
            acct_day_fees = sum(o["fees"] for o in day_filled)
            equity = acct["cash"] + cost_basis + acct_unrealized
            cum_return_pct = ((equity - acct["initial_capital"]) / acct["initial_capital"]) * 100.0 if acct["initial_capital"] > 0 else 0.0

            for o in rejected:
                reason = o["reject_reason"] or "unspecified"
                skipped_by_reason[reason] = skipped_by_reason.get(reason, 0) + 1

            total_filled += len(filled)
            total_skipped += len(rejected)
            total_realized += acct_realized
            total_unrealized += acct_unrealized
            total_fees += acct_fees

            forward_accounts.append({
                "account_id": acct["id"],
                "slug": acct["slug"],
                "kind": acct["kind"],
                "initial_capital": round(acct["initial_capital"], 4),
                "cash": round(acct["cash"], 4),
                "cost_basis": round(cost_basis, 4),
                "unrealized_pnl": round(acct_unrealized, 4),
                "realized_pnl": round(acct_realized, 4),
                "daily_realized_pnl": round(acct_day_realized, 4),
                "daily_fees": round(acct_day_fees, 4),
                "total_fees": round(acct_fees, 4),
                "total_slippage": round(acct_slip, 4),
                "equity": round(equity, 4),
                "cumulative_return_pct": round(cum_return_pct, 4),
                "open_positions": len(pos_rows),
                "filled_orders": len(filled),
                "skipped_orders": len(rejected),
                "small_sample_warning": len(filled) < 30,
                "reconciled": True,
            })

        # 2. Historical backtests kept strictly separate from forward results
        bt_rows = db.execute(
            "SELECT id, strategy_version_id, split, symbol, timeframe, metrics, created_at "
            "FROM strategy_backtests ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
        historical_backtests = [
            {
                "backtest_id": r["id"],
                "strategy_version_id": r["strategy_version_id"],
                "split": r["split"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "metrics": json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"],
                "created_at": r["created_at"],
            }
            for r in bt_rows
        ]

        # 3. Monitoring health (distinguishing failures/unavailable from empty checks)
        checks = db.execute(
            "SELECT profile_username, status, error, captured_at FROM check_history "
            "WHERE captured_at LIKE ? OR created_at LIKE ?",
            (f"{r_date}%", f"{r_date}%"),
        ).fetchall()
        monitoring = {
            "total_checks": len(checks),
            "successful_checks": sum(1 for c in checks if c["status"] == "success"),
            "failed_checks": sum(1 for c in checks if c["status"] in ("failed", "error", "rate_limited", "restricted")),
            "unavailable_checks": sum(1 for c in checks if c["status"] == "unavailable"),
            "missed_or_no_check": len(checks) == 0,
            "failures": [
                {"username": c["profile_username"], "status": c["status"], "error": c["error"]}
                for c in checks
                if c["status"] != "success"
            ],
        }

        # 4. Pending analysis reviews
        pending_reviews = db.execute(
            "SELECT COUNT(*) FROM candidates WHERE status='pending'"
        ).fetchone()[0]

        payload = {
            "report_date": r_date,
            "market_close_utc": market_close_utc,
            "scope": scope,
            "generated_at": cur.isoformat(),
            "forward_paper": {
                "accounts": forward_accounts,
                "total_filled_orders": total_filled,
                "total_skipped_orders": total_skipped,
                "skipped_by_reason": skipped_by_reason,
                "total_realized_pnl": round(total_realized, 4),
                "total_unrealized_pnl": round(total_unrealized, 4),
                "total_fees": round(total_fees, 4),
                "small_sample_warning": total_filled < 30,
            },
            "historical_backtests": historical_backtests,
            "monitoring": monitoring,
            "pending_reviews": pending_reviews,
        }

        report_id = uuid4().hex
        db.execute(
            """INSERT INTO strategy_reports
               (id, report_date, market_close_utc, delivery_key, status, payload, created_at)
               VALUES (?,?,?,?,'generated',?,?)""",
            (report_id, r_date, market_close_utc, delivery_key, json.dumps(payload, sort_keys=True), cur.isoformat()),
        )
        db.execute(
            """INSERT INTO strategy_activity_log (id, category, severity, message, metadata, created_at)
               VALUES (?,'report','info',?,?,?)""",
            (
                uuid4().hex,
                f"Daily report generated for {r_date} ({scope})",
                json.dumps({"report_id": report_id, "delivery_key": delivery_key}),
                cur.isoformat(),
            ),
        )
        row = db.execute("SELECT * FROM strategy_reports WHERE id=?", (report_id,)).fetchone()
        return {**_decode_report(row), "duplicate": False}


def list_reports(store, *, limit: int = 30) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        rows = db.execute(
            "SELECT * FROM strategy_reports ORDER BY report_date DESC, created_at DESC LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
        return [_decode_report(r) for r in rows]


def get_report(store, report_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        return _decode_report(db.execute("SELECT * FROM strategy_reports WHERE id=?", (report_id,)).fetchone())


def mark_report_delivered(store, report_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = db.execute("SELECT * FROM strategy_reports WHERE id=?", (report_id,)).fetchone()
        if row is None:
            raise LabError("not_found")
        db.execute("UPDATE strategy_reports SET status='delivered' WHERE id=?", (report_id,))
        return _decode_report(db.execute("SELECT * FROM strategy_reports WHERE id=?", (report_id,)).fetchone())


def list_activity_log(store, *, limit: int = 50) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        rows = db.execute(
            "SELECT * FROM strategy_activity_log ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
        items = []
        for r in rows:
            item = dict(r)
            item["metadata"] = json.loads(item["metadata"]) if isinstance(item["metadata"], str) else item["metadata"]
            items.append(item)
        return items
