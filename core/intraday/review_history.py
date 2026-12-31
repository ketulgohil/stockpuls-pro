"""Persistent per-session review history for the automated paper trial.

The trial state file holds the live ledger. This module keeps the audit trail:
every candidate decision, the proposed and approved quantity, the recorded
rejection reason, each fill, and each exit with its gross and after-cost P&L.

Records are idempotent. A candidate is keyed by symbol, strategy, and the
completed bar that produced it; a fill or exit is keyed by position id. Reruns
and restarts therefore append nothing twice. History is capped at 60 sessions.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from core.intraday.replay import trade_costs
from core.trader_core.calendar import IST

MAX_SESSIONS = 60


def _empty_bucket():
    return {
        "candidates": 0,
        "fills": 0,
        "skips": 0,
        "gross_pnl": 0.0,
        "estimated_costs": 0.0,
        "net_pnl": 0.0,
    }


def _round_bucket(bucket):
    for field in ("gross_pnl", "estimated_costs", "net_pnl"):
        bucket[field] = round(bucket[field], 2)
    return bucket


def summarize(candidates, fills, exits):
    """Roll candidate, fill, and exit rows up overall and by strategy."""
    by_strategy = {}
    for row in candidates:
        key = row.get("strategy") or "unknown"
        bucket = by_strategy.setdefault(key, _empty_bucket())
        bucket["candidates"] += 1
        if not row.get("approved_quantity"):
            bucket["skips"] += 1
    for row in fills:
        key = row.get("strategy") or "unknown"
        by_strategy.setdefault(key, _empty_bucket())["fills"] += 1
    for row in exits:
        key = row.get("strategy") or "unknown"
        bucket = by_strategy.setdefault(key, _empty_bucket())
        bucket["gross_pnl"] += float(row.get("gross_pnl") or 0)
        bucket["estimated_costs"] += float(row.get("estimated_costs") or 0)
        bucket["net_pnl"] += float(row.get("net_pnl") or 0)

    totals = _empty_bucket()
    for bucket in by_strategy.values():
        _round_bucket(bucket)
        for field in totals:
            totals[field] += bucket[field]
    _round_bucket(totals)
    totals["candidates"] = len(candidates)
    totals["fills"] = len(fills)
    totals["skips"] = sum(1 for row in candidates if not row.get("approved_quantity"))
    totals["exits"] = len(exits)
    totals["by_strategy"] = by_strategy
    return totals


class ReviewHistory:
    DB_NAMESPACE = "paper_trial_review"

    def __init__(self, storage_file, use_db: bool = False):
        self.storage_file = Path(storage_file)
        self._use_db = use_db
        self.state = self._load()
        if not self._use_db:
            self._save()

    def _load(self):
        data = None
        if self._use_db:
            try:
                from core.state_store import _db_enabled
                if _db_enabled(self.DB_NAMESPACE):
                    from db.database import sync_session_factory
                    from db.models import AppStateRecord

                    with sync_session_factory() as session:
                        rows = session.query(AppStateRecord).filter(
                            AppStateRecord.namespace == self.DB_NAMESPACE
                        ).all()
                        if rows:
                            data = {"sessions": {r.key: r.payload_json for r in rows if isinstance(r.payload_json, dict)}}
            except Exception:
                data = None
        if data is None:
            try:
                data = json.loads(self.storage_file.read_text())
            except (OSError, ValueError):
                data = {}
        sessions = data.get("sessions") if isinstance(data, dict) else None
        if not isinstance(sessions, dict):
            sessions = {}
        clean = {}
        for session_date, rows in sessions.items():
            if not isinstance(rows, dict):
                continue
            clean[session_date] = {
                "session_date": session_date,
                "candidates": rows.get("candidates") if isinstance(rows.get("candidates"), dict) else {},
                "fills": rows.get("fills") if isinstance(rows.get("fills"), dict) else {},
                "exits": rows.get("exits") if isinstance(rows.get("exits"), dict) else {},
            }
        return {"sessions": clean}

    def _save(self, session_date: str | None = None):
        sessions = self.state["sessions"]
        pruned = sorted(sessions)[:-MAX_SESSIONS]
        for old_date in pruned:
            sessions.pop(old_date, None)
        if self._use_db:
            from core.state_store import save_state, _db_enabled
            if session_date and session_date in sessions:
                save_state(session_date, sessions[session_date], namespace=self.DB_NAMESPACE)
            elif session_date is None:
                for sd, payload in sessions.items():
                    save_state(sd, payload, namespace=self.DB_NAMESPACE)
            if pruned and _db_enabled(self.DB_NAMESPACE):
                try:
                    from db.database import sync_session_factory
                    from db.models import AppStateRecord
                    with sync_session_factory() as db_session:
                        db_session.query(AppStateRecord).filter(
                            AppStateRecord.namespace == self.DB_NAMESPACE,
                            AppStateRecord.key.in_(pruned),
                        ).delete(synchronize_session=False)
                        db_session.commit()
                except Exception:
                    pass
            return
        self.storage_file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.storage_file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state, indent=2))
        temp.replace(self.storage_file)

    def _session(self, session_date):
        return self.state["sessions"].setdefault(session_date, {
            "session_date": session_date,
            "candidates": {},
            "fills": {},
            "exits": {},
        })

    @staticmethod
    def candidate_key(candidate):
        symbol = str(candidate.get("symbol") or "").upper()
        strategy = str(candidate.get("strategy") or candidate.get("source") or "").upper()
        if candidate.get("signal_bar"):
            return "%s|%s|%s" % (symbol, strategy, candidate["signal_bar"])
        return "%s|%s|%s" % (symbol, strategy, candidate.get("result") or "")

    def record_candidates(self, session_date, candidates, when=None):
        session = self._session(session_date)
        recorded = when or datetime.now(IST).isoformat()
        changed = False
        for candidate in candidates:
            key = self.candidate_key(candidate)
            previous = session["candidates"].get(key)
            if previous:
                if not candidate.get("approved_quantity"):
                    continue
                if previous.get("approved_quantity"):
                    if candidate.get("fill_id") and not previous.get("fill_id"):
                        previous["fill_id"] = candidate["fill_id"]
                        changed = True
                    continue
            session["candidates"][key] = {
                **candidate,
                "session_date": session_date,
                "recorded_at": recorded,
            }
            if previous:
                session["candidates"][key]["initial_rejection"] = {
                    "reason": previous.get("rejection_reason"),
                    "recorded_at": previous["recorded_at"],
                }
            changed = True
        if changed:
            self._save(session_date)
        return changed

    def record_position(self, position, session_date):
        """Record a fill once and its exit once, keyed by position id."""
        session = self._session(session_date)
        position_id = position.get("id")
        if not position_id:
            return False
        strategy = position.get("strategy") or position.get("signal_source") or "unknown"
        changed = False
        if position.get("strategy") and position.get("signal_bar"):
            changed = self.record_candidates(session_date, [{
                "symbol": position.get("symbol"), "strategy": strategy,
                "source": position.get("signal_source"), "mode": "live",
                "entry_price": position.get("entry_price"), "stop_loss": position.get("stop_loss"),
                "target": position.get("target"), "score": position.get("signal_score"),
                "proposed_quantity": position.get("proposed_quantity", position.get("quantity")),
                "approved_quantity": position.get("approved_quantity", position.get("quantity")),
                "signal_bar": position["signal_bar"], "strategy_version": position.get("strategy_version"),
                "signal_evidence": position.get("signal_evidence"),
                "result": "Opened", "rejection_reason": None, "fill_id": position_id,
            }], position.get("created_at"))
        if position_id not in session["fills"]:
            session["fills"][position_id] = {
                "id": position_id,
                "session_date": session_date,
                "symbol": position.get("symbol"),
                "strategy": strategy,
                "signal_source": position.get("signal_source"),
                "proposed_quantity": position.get("proposed_quantity", position.get("quantity")),
                "approved_quantity": position.get("approved_quantity", position.get("quantity")),
                "entry_time": position.get("created_at"),
                "entry_price": position.get("entry_price"),
                "stop_loss": position.get("stop_loss"),
                "target": position.get("target"),
                "signal_bar": position.get("signal_bar"),
                "strategy_version": position.get("strategy_version"),
                "signal_evidence": position.get("signal_evidence"),
            }
            changed = True
        if position.get("status") == "CLOSED" and position_id not in session["exits"]:
            entry = float(position.get("entry_price") or 0)
            exit_price = float(position.get("exit_price") or 0)
            quantity = int(position.get("quantity") or 0)
            gross = float(position.get("realized_pnl") or (exit_price - entry) * quantity)
            costs = 0.0
            if quantity > 0 and entry > 0 and exit_price > 0:
                costs = trade_costs(entry, exit_price, quantity, session_date)
            session["exits"][position_id] = {
                "id": position_id,
                "session_date": session_date,
                "symbol": position.get("symbol"),
                "strategy": strategy,
                "exit_time": position.get("closed_at"),
                "exit_price": exit_price,
                "exit_reason": position.get("exit_reason"),
                "gross_pnl": round(gross, 2),
                "estimated_costs": round(costs, 2),
                "net_pnl": round(gross - costs, 2),
            }
            changed = True
        if changed:
            self._save(session_date)
        return changed

    def available_sessions(self):
        return sorted(self.state["sessions"], reverse=True)

    def available_strategies(self):
        strategies = set()
        for rows in self.state["sessions"].values():
            for group in ("candidates", "fills", "exits"):
                for row in rows[group].values():
                    if row.get("strategy"):
                        strategies.add(row["strategy"])
        return sorted(strategies)

    def review(self, session=None, strategy=None):
        sessions = []
        for session_date in sorted(self.state["sessions"], reverse=True):
            if session and session_date != session:
                continue
            rows = self.state["sessions"][session_date]
            candidates = sorted(
                (row for row in rows["candidates"].values()
                 if not strategy or row.get("strategy") == strategy),
                key=lambda row: (row.get("recorded_at") or "", row.get("symbol") or ""),
            )
            fills = sorted(
                (row for row in rows["fills"].values()
                 if not strategy or row.get("strategy") == strategy),
                key=lambda row: row.get("entry_time") or "",
            )
            exits = sorted(
                (row for row in rows["exits"].values()
                 if not strategy or row.get("strategy") == strategy),
                key=lambda row: row.get("exit_time") or "",
            )
            sessions.append({
                "session_date": session_date,
                "candidates": candidates,
                "fills": fills,
                "exits": exits,
                "summary": summarize(candidates, fills, exits),
            })
        return {
            "available_sessions": self.available_sessions(),
            "available_strategies": self.available_strategies(),
            "sessions": sessions,
            "totals": summarize(
                [row for item in sessions for row in item["candidates"]],
                [row for item in sessions for row in item["fills"]],
                [row for item in sessions for row in item["exits"]],
            ),
        }
