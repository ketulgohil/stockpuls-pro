"""Account-scoped paper trading journal read model and separate operator annotations.

Reads existing immutable order/decision/position records without creating a
duplicate order database. Legacy missing fields map to ``None`` (unavailable),
never fabricated zeros. Operator notes live in a separate store and cannot
modify fill prices, timestamps, or execution evidence.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MAX_NOTE_LENGTH = 2000
MAX_TAG_LENGTH = 40
MAX_TAGS = 12


def _sanitize_text(text: str, max_len: int) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text or "")).strip()
    return cleaned[:max_len]


def _stable_decision_id(row: Dict[str, Any], index: int) -> str:
    for key in ("decision_id", "id", "fill_id", "execution_key"):
        val = row.get(key)
        if val:
            return str(val)
    sym = str(row.get("symbol") or "UNKNOWN").upper()
    ts = str(row.get("timestamp") or row.get("created_at") or row.get("signal_bar") or index)
    return f"dec_{sym}_{ts}_{index}"


def build_journal_entries(
    decisions: Sequence[Dict[str, Any]],
    *,
    account_id: str,
    annotations: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Map existing decision/fill dicts into a uniform, account-scoped read model."""
    ann_map = annotations or {}
    out: List[Dict[str, Any]] = []
    for idx, row in enumerate(decisions):
        if not isinstance(row, dict):
            continue
        decision_id = _stable_decision_id(row, idx)
        rejection_reason = row.get("rejection_reason")
        approved_qty = row.get("approved_quantity")
        proposed_qty = row.get("proposed_quantity")
        if rejection_reason:
            status = "rejected"
        elif str(row.get("status") or "").upper() == "CLOSED" or row.get("exit_time") or row.get("action") == "EXIT":
            status = "closed"
        elif approved_qty and int(approved_qty) > 0:
            status = "filled"
        elif row.get("mode") == "shadow":
            status = "shadow"
        else:
            status = str(row.get("status") or "recorded").lower()

        ts = row.get("timestamp") or row.get("created_at") or row.get("entry_time") or row.get("signal_bar")
        session_day = str(row.get("session_day") or (str(ts)[:10] if ts else "")) or None
        gross_pnl = row.get("gross_pnl")
        fees = row.get("fees")
        net_pnl = row.get("net_pnl") if row.get("net_pnl") is not None else row.get("realized_pnl")

        ann = ann_map.get(decision_id)
        out.append({
            "decision_id": decision_id,
            "account_id": account_id,
            "symbol": str(row.get("symbol") or "").upper() or None,
            "strategy": row.get("strategy") or row.get("source") or None,
            "strategy_version": row.get("strategy_version"),
            "regime": row.get("market_regime") or row.get("regime"),
            "status": status,
            "rejection_reason": rejection_reason,
            "timestamp": ts,
            "session_day": session_day,
            "quote_timestamp": row.get("quote_timestamp"),
            "intended_qty": int(proposed_qty) if proposed_qty is not None else None,
            "filled_qty": int(approved_qty) if approved_qty is not None else (int(row["quantity"]) if row.get("quantity") is not None else None),
            "entry_price": float(row["entry_price"]) if row.get("entry_price") is not None else None,
            "exit_price": float(row["exit_price"]) if row.get("exit_price") is not None else None,
            "fees": float(fees) if fees is not None else None,
            "gross_pnl": float(gross_pnl) if gross_pnl is not None else None,
            "net_pnl": float(net_pnl) if net_pnl is not None else None,
            "explanation": row.get("result") or row.get("explanation") or row.get("entry_explanation"),
            "note": ann.get("note") if isinstance(ann, dict) else None,
            "tags": list(ann.get("tags", [])) if isinstance(ann, dict) else [],
        })
    return out


def filter_and_paginate_journal(
    entries: Sequence[Dict[str, Any]],
    *,
    account_id: Optional[str] = None,
    symbol: Optional[str] = None,
    strategy: Optional[str] = None,
    regime: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    offset: int = 0,
    limit: int = 50,
) -> Dict[str, Any]:
    """Filter, deterministically sort (newest first), and paginate journal entries."""
    filtered: List[Dict[str, Any]] = []
    sym_u = symbol.upper().removesuffix(".NS") if symbol else None
    stat_l = status.lower() if status else None

    for e in entries:
        if account_id and e.get("account_id") != account_id:
            continue
        if sym_u and str(e.get("symbol") or "").upper() != sym_u:
            continue
        if strategy and e.get("strategy") != strategy:
            continue
        if regime and e.get("regime") != regime:
            continue
        if stat_l and str(e.get("status") or "").lower() != stat_l:
            continue
        day = e.get("session_day") or ""
        if date_from and day < date_from:
            continue
        if date_to and day > date_to:
            continue
        filtered.append(e)

    filtered.sort(key=lambda item: (str(item.get("timestamp") or ""), str(item.get("decision_id") or "")), reverse=True)
    safe_offset = max(0, int(offset))
    safe_limit = max(1, min(500, int(limit)))
    page = filtered[safe_offset : safe_offset + safe_limit]
    return {
        "total": len(filtered),
        "offset": safe_offset,
        "limit": safe_limit,
        "entries": page,
    }


def summarize_journal_day(
    entries: Sequence[Dict[str, Any]],
    *,
    account_id: str,
    session_day: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute a deterministic summary for an account (optionally scoped to one session day)."""
    scoped = [
        e for e in entries
        if e.get("account_id") == account_id and (session_day is None or e.get("session_day") == session_day)
    ]
    rejections_by_reason: Dict[str, int] = {}
    fills = 0
    exits = 0
    shadows = 0
    total_fees = 0.0
    total_net_pnl = 0.0
    has_fees = False
    has_pnl = False

    for e in scoped:
        st = e.get("status")
        if st == "rejected":
            reason = str(e.get("rejection_reason") or "unknown")
            rejections_by_reason[reason] = rejections_by_reason.get(reason, 0) + 1
        elif st == "filled":
            fills += 1
        elif st == "closed":
            exits += 1
        elif st == "shadow":
            shadows += 1
        if e.get("fees") is not None:
            total_fees += float(e["fees"])
            has_fees = True
        if e.get("net_pnl") is not None:
            total_net_pnl += float(e["net_pnl"])
            has_pnl = True

    return {
        "account_id": account_id,
        "session_day": session_day,
        "total_events": len(scoped),
        "entries": fills,
        "exits": exits,
        "shadows": shadows,
        "rejections": sum(rejections_by_reason.values()),
        "rejections_by_reason": rejections_by_reason,
        "total_fees": round(total_fees, 2) if has_fees else None,
        "total_net_pnl": round(total_net_pnl, 2) if has_pnl else None,
    }


class JournalAnnotationStore:
    """Separate operator notes/tags store keyed by ``(account_id, decision_id)``."""

    def __init__(self, path: str | Path = "data/journal_annotations.json") -> None:
        self.path = Path(path)

    def _load(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: Dict[str, Dict[str, Dict[str, Any]]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.path)

    def get_for_account(self, account_id: str) -> Dict[str, Dict[str, Any]]:
        return dict(self._load().get(account_id, {}))

    def set_note(
        self,
        *,
        account_id: str,
        decision_id: str,
        note: str,
        tags: Optional[Sequence[str]] = None,
        updated_by: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not account_id or not decision_id:
            raise ValueError("account_id and decision_id are required")
        clean_note = _sanitize_text(note, MAX_NOTE_LENGTH)
        clean_tags = [
            _sanitize_text(t, MAX_TAG_LENGTH)
            for t in (tags or [])
            if _sanitize_text(t, MAX_TAG_LENGTH)
        ][:MAX_TAGS]
        record = {
            "account_id": account_id,
            "decision_id": decision_id,
            "note": clean_note,
            "tags": clean_tags,
            "updated_by": updated_by,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        data = self._load()
        data.setdefault(account_id, {})[decision_id] = record
        self._save(data)
        return record
