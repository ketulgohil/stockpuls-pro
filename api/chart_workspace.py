"""Authenticated server-side chart workspace persistence and unified audit history."""

from __future__ import annotations

import json
import os
from datetime import datetime
from threading import RLock
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core.auth import verify_api_key
from core.trader_core import IST

router = APIRouter(prefix="/api/chart", tags=["chart-workspace"])

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
WORKSPACE_FILE = os.path.join(DATA_DIR, "chart_workspace.json")
ALERTS_FILE = os.path.join(DATA_DIR, "alerts.json")
_LOCK = RLock()
MAX_AUDIT_ENTRIES = 500
VALID_AUDIT_CATEGORIES = ("alert", "drawing", "layout", "trading")


class ChartWorkspacePayload(BaseModel):
    workspace: dict[str, Any] = Field(..., description="Full sanitized chart workspace JSON")


class ChartAuditEvent(BaseModel):
    category: str = Field(..., description="One of: alert, drawing, layout, trading")
    event: str = Field(..., min_length=1, max_length=100)
    symbol: Optional[str] = None
    details: Optional[dict[str, Any]] = None


from core.state_store import load_state, save_state


def _workspace_db_key(path: str) -> Optional[str]:
    base = os.path.splitext(os.path.basename(path))[0]
    if os.path.normpath(os.path.dirname(path)) == os.path.normpath(DATA_DIR) and base in {
        "chart_workspace", "alerts"
    }:
        return base
    return None


def _load_json(path: str, default: Any) -> Any:
    return load_state(
        _workspace_db_key(path),
        fallback_path=path,
        default=lambda: default,
        expect_list=isinstance(default, list),
    )


def _save_json(path: str, doc: Any) -> None:
    save_state(_workspace_db_key(path), doc, cache_path=path)


def _append_audit(doc: dict[str, Any], category: str, event: str, symbol: Optional[str] = None, details: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    entry = {
        "time": datetime.now(IST).isoformat(),
        "category": category,
        "event": event,
        "symbol": symbol,
        "details": details or {},
    }
    history = doc.setdefault("audit", [])
    history.append(entry)
    doc["audit"] = history[-MAX_AUDIT_ENTRIES:]
    return entry


def _diff_workspace_audit(doc: dict[str, Any], prev: dict[str, Any], curr: dict[str, Any]) -> list[dict[str, Any]]:
    created = []
    symbol = curr.get("symbol")

    # Drawings diff
    prev_drawings = {d.get("id"): d for d in (prev.get("drawings") or []) if isinstance(d, dict) and d.get("id")}
    curr_drawings = {d.get("id"): d for d in (curr.get("drawings") or []) if isinstance(d, dict) and d.get("id")}
    for did in curr_drawings.keys() - prev_drawings.keys():
        d = curr_drawings[did]
        created.append(_append_audit(doc, "drawing", "drawing_added", d.get("symbol") or symbol, {"id": did, "kind": d.get("kind")}))
    for did in prev_drawings.keys() - curr_drawings.keys():
        d = prev_drawings[did]
        created.append(_append_audit(doc, "drawing", "drawing_removed", d.get("symbol") or symbol, {"id": did, "kind": d.get("kind")}))

    # Layout / indicator changes
    layout_keys = ("pricePaneLayout", "chartType", "resolution", "theme", "priceScale")
    changed_layout = {k: curr.get(k) for k in layout_keys if prev.get(k) != curr.get(k)}
    if changed_layout:
        created.append(_append_audit(doc, "layout", "layout_updated", symbol, changed_layout))

    prev_inds = [i.get("kind") for i in (prev.get("indicators") or []) if isinstance(i, dict)]
    curr_inds = [i.get("kind") for i in (curr.get("indicators") or []) if isinstance(i, dict)]
    if prev_inds != curr_inds:
        created.append(_append_audit(doc, "layout", "indicators_updated", symbol, {"count": len(curr_inds), "kinds": curr_inds}))

    return created


@router.get("/workspace")
def get_chart_workspace(auth: bool = Depends(verify_api_key)):
    """Return the authenticated server-side chart workspace."""
    with _LOCK:
        doc = _load_json(WORKSPACE_FILE, {"workspace": None, "updated_at": None, "audit": []})
        return {
            "status": "success",
            "workspace": doc.get("workspace"),
            "updated_at": doc.get("updated_at"),
            "audit_count": len(doc.get("audit") or []),
        }


@router.put("/workspace")
def save_chart_workspace(req: ChartWorkspacePayload, auth: bool = Depends(verify_api_key)):
    """Persist the chart workspace atomically and append audit entries for changes."""
    if not isinstance(req.workspace, dict) or req.workspace.get("version") != 1:
        raise HTTPException(422, "Workspace must be a version 1 object")
    with _LOCK:
        doc = _load_json(WORKSPACE_FILE, {"workspace": None, "updated_at": None, "audit": []})
        prev = doc.get("workspace") or {}
        now = datetime.now(IST).isoformat()
        audit_added = _diff_workspace_audit(doc, prev, req.workspace)
        doc["workspace"] = req.workspace
        doc["updated_at"] = now
        _save_json(WORKSPACE_FILE, doc)
        return {
            "status": "success",
            "updated_at": now,
            "audit_added": len(audit_added),
        }


@router.post("/audit")
def record_chart_audit(req: ChartAuditEvent, auth: bool = Depends(verify_api_key)):
    """Record an explicit audit event for alerts, drawings, layouts, or trading actions."""
    category = req.category.lower().strip()
    if category not in VALID_AUDIT_CATEGORIES:
        raise HTTPException(422, f"category must be one of {VALID_AUDIT_CATEGORIES}")
    with _LOCK:
        doc = _load_json(WORKSPACE_FILE, {"workspace": None, "updated_at": None, "audit": []})
        entry = _append_audit(doc, category, req.event, req.symbol, req.details)
        _save_json(WORKSPACE_FILE, doc)
        return {"status": "success", "entry": entry}


@router.get("/audit")
def get_chart_audit(
    category: Optional[str] = Query(None, description="Filter by alert, drawing, layout, or trading"),
    symbol: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    auth: bool = Depends(verify_api_key),
):
    """Return unified audit history merging chart workspace actions and alert audit records."""
    if category and category.lower() not in VALID_AUDIT_CATEGORIES:
        raise HTTPException(422, f"category must be one of {VALID_AUDIT_CATEGORIES}")
    with _LOCK:
        ws_doc = _load_json(WORKSPACE_FILE, {"audit": []})
        entries: list[dict[str, Any]] = list(ws_doc.get("audit") or [])

        # Merge existing alert audit entries
        alerts_doc = _load_json(ALERTS_FILE, {"audit": []})
        for row in alerts_doc.get("audit") or []:
            if isinstance(row, dict):
                entries.append({
                    "time": row.get("time"),
                    "category": "alert",
                    "event": row.get("event"),
                    "symbol": row.get("symbol"),
                    "details": {"id": row.get("id")},
                })

    if category:
        cat = category.lower()
        entries = [e for e in entries if e.get("category") == cat]
    if symbol:
        sym = symbol.upper().removesuffix(".NS")
        entries = [e for e in entries if str(e.get("symbol") or "").upper().removesuffix(".NS") == sym]

    entries.sort(key=lambda e: str(e.get("time") or ""), reverse=True)
    trimmed = entries[:limit]
    return {"status": "success", "count": len(trimmed), "entries": trimmed}
