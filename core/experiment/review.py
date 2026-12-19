"""Summarize recorded evidence without starting a session or changing the ledger."""
import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from .costs import CostModel
from core.trader_core.calendar import IST


def compare_notes(path, model=None):
    """Compare redacted, per-executed-order costs. Never store account identifiers."""
    model = model or CostModel()
    fields = ("brokerage", "exchange", "sebi", "gst", "stt", "stamp_duty", "total")
    sides = set()
    differences = []
    count = 0
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for count, row in enumerate(csv.DictReader(handle), 1):
            day = date.fromisoformat(row["date"])
            side = row["side"].strip().upper()
            quantity, price = int(row["quantity"]), Decimal(row["price"])
            if quantity <= 0 or not price.is_finite() or price <= 0:
                raise ValueError(f"Invalid price or quantity in order {count}")
            expected = model.charges(side, float(price), quantity, day).to_dict()
            sides.add(side)
            for name in fields:
                actual = Decimal(row[name])
                if not actual.is_finite() or actual < 0:
                    raise ValueError(f"Invalid {name} in order {count}")
                if actual != Decimal(str(expected[name])):
                    differences.append(dict(order=count, field=name, note=str(actual),
                                            model=expected[name], schedule=expected["version"]))
    return {"orders": count, "both_sides": sides == {"BUY", "SELL"},
            "differences": differences, "matched": len(sides) == 2 and not differences}


def session_review(conn, account_id, mode):
    """Count only completed dates. A restarted worker cannot add an extra day."""
    if mode not in ("validation", "forward"):
        return None
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"experiment_coverage", "bar_reconciliations", "experiment_benchmark"} <= tables:
        return None
    depths = dict(conn.execute("""
        SELECT session_date, COUNT(*) FROM experiment_coverage
        WHERE account_id=? AND samples>0 GROUP BY session_date
    """, (account_id,)))
    scans = dict(conn.execute("""
        SELECT session_date, COUNT(*) FROM experiment_decisions
        WHERE account_id=? AND action='ENTRY' GROUP BY session_date
    """, (account_id,)))
    benchmarks = {r[0] for r in conn.execute(
        "SELECT session_date FROM experiment_benchmark WHERE account_id=?", (account_id,))}
    closed = conn.execute(
        "SELECT COUNT(*) FROM experiment_positions WHERE account_id=? AND status='CLOSED'",
        (account_id,)).fetchone()[0]
    days = []
    for row in conn.execute("""
        SELECT session_date, ok, json_extract(report_json, '$.checked_bars') AS checked
        FROM bar_reconciliations WHERE id IN
            (SELECT MAX(id) FROM bar_reconciliations GROUP BY session_date)
        ORDER BY session_date DESC
    """):
        day = row["session_date"]
        if day not in scans and day not in depths:
            continue
        start = datetime.combine(date.fromisoformat(day), time(9, 15), tzinfo=IST)
        end = start + timedelta(minutes=375)
        previous, longest = start.timestamp(), 0
        for beat, in conn.execute(
            "SELECT at FROM worker_heartbeat WHERE at BETWEEN ? AND ? ORDER BY at",
            (previous, end.timestamp()),
        ):
            longest = max(longest, beat - previous)
            previous = beat
        longest = max(longest, end.timestamp() - previous)
        # 66 five-minute entry decisions and 75 regular-session bars per symbol.
        checks = {
            "full_depth": depths.get(day, 0) == 3750,
            "all_scans": scans.get(day, 0) == 3300,
            "heartbeat": longest <= 20,
            "reconciled": bool(row["ok"]) and row["checked"] == 3750,
            "benchmark": day in benchmarks,
        }
        days.append(dict(date=day, depth=depths.get(day, 0), scans=scans.get(day, 0),
                         longest_gap_seconds=round(longest, 1),
                         issues=[key for key, ok in checks.items() if not ok]))
    return dict(mode=mode, sessions=len(days), clean_sessions=sum(not d["issues"] for d in days),
                required_sessions=5 if mode == "validation" else 60,
                closed_trades=closed, required_trades=0 if mode == "validation" else 100,
                recent=days[:10])
