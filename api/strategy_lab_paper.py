"""Authenticated Strategy Lab Phase 6 isolated paper portfolio routes."""

import json
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import verify_api_key
from core.strategy_lab import LabError, Store
from core.strategy_lab import paper
from core.strategy_lab.eligibility import parse_strict_bool

router = APIRouter(
    prefix="/api/strategy-lab/paper",
    tags=["Strategy Lab Paper Portfolios"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_slug": 422,
    "invalid_account_kind": 422,
    "invalid_snapshot": 422,
    "invalid_input": 422,
    "not_found": 404,
    "duplicate_account": 409,
    "call_closed": 409,
    "reconciliation_failed": 409,
    "approval_required": 409,
    "approval_deprecated": 409,
    "open_questions_unresolved": 409,
    "indicator_deprecated": 409,
    "indicator_not_verified": 409,
    "indicator_not_exact": 409,
    "indicator_not_found": 404,
    "shadow_only_strategy": 409,
    "config_hash_mismatch": 409,
    "unsafe_storage": 503,
    "storage_error": 503,
    "unsupported_schema": 503,
}


def _call(operation, *args, **kwargs):
    try:
        return operation(Store(), *args, **kwargs)
    except LabError as exc:
        code = exc.code if exc.code in _ERROR_STATUS else "storage_error"
        raise HTTPException(_ERROR_STATUS[code], detail=code) from None


async def _json_body(request: Request, limit: int = 128 * 1024) -> dict:
    body = BytesIO()
    async for chunk in request.stream():
        if body.tell() + len(chunk) > limit:
            raise HTTPException(413, detail="too_large")
        body.write(chunk)
    try:
        payload = json.loads(body.getvalue().decode("utf-8"))
    except (ValueError, RecursionError):
        raise HTTPException(422, detail="invalid_input") from None
    if not isinstance(payload, dict):
        raise HTTPException(422, detail="invalid_input")
    return payload


@router.get("/accounts", name="list_strategy_lab_paper_accounts")
def list_accounts():
    return _call(paper.list_accounts)


@router.post("/accounts", name="create_strategy_lab_paper_account")
def create_account(payload: dict = Depends(_json_body)):
    allowed = {"slug", "name", "kind", "currency", "initial_capital", "execution_enabled", "risk_limits"}
    if not payload or not set(payload).issubset(allowed) or "slug" not in payload or "name" not in payload:
        raise HTTPException(422, detail="invalid_input")
    return _call(paper.create_account, **payload)


@router.post("/accounts/migrate-copy", name="migrate_manual_account_copy")
def migrate_copy(payload: dict = Depends(_json_body)):
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        raise HTTPException(422, detail="invalid_snapshot")
    return _call(
        paper.migrate_manual_account_copy,
        snapshot,
        slug=payload.get("slug", "manual-copy"),
        name=payload.get("name", "Manual Account (Migrated Copy)"),
    )


@router.get("/accounts/{slug_or_id}", name="get_strategy_lab_paper_account")
def get_account(slug_or_id: str):
    return _call(paper.get_account, slug_or_id)


@router.post("/accounts/{slug_or_id}/pause", name="pause_strategy_lab_paper_account")
def pause_account(slug_or_id: str, payload: dict = Depends(_json_body)):
    try:
        paused = parse_strict_bool(payload.get("paused"), default=True, field="invalid_input")
    except LabError as exc:
        raise HTTPException(422, detail=exc.code) from None
    return _call(paper.set_paused, slug_or_id, paused)


@router.post("/accounts/{slug_or_id}/execution", name="set_strategy_lab_execution")
def set_execution(slug_or_id: str, payload: dict = Depends(_json_body)):
    try:
        enabled = parse_strict_bool(payload.get("enabled"), default=False, field="invalid_input")
    except LabError as exc:
        raise HTTPException(422, detail=exc.code) from None
    return _call(paper.set_execution_enabled, slug_or_id, enabled)


@router.post("/accounts/{slug_or_id}/orders", name="execute_strategy_lab_paper_order")
def execute_order(slug_or_id: str, payload: dict = Depends(_json_body)):
    required = {"execution_key", "symbol", "side", "qty", "price", "quote_time", "source_kind", "source_ref"}
    if not required.issubset(payload):
        raise HTTPException(422, detail="invalid_input")
    return _call(
        paper.execute_paper_order,
        slug_or_id,
        execution_key=payload["execution_key"],
        symbol=payload["symbol"],
        side=payload["side"],
        qty=payload["qty"],
        price=payload["price"],
        quote_time=payload["quote_time"],
        source_kind=payload["source_kind"],
        source_ref=payload["source_ref"],
        strategy_version_id=payload.get("strategy_version_id"),
        expected_config_hash=payload.get("expected_config_hash"),
        signal_time=payload.get("signal_time"),
    )


@router.get("/accounts/{slug_or_id}/reconcile", name="reconcile_strategy_lab_paper_account")
def reconcile_account(slug_or_id: str):
    return _call(paper.reconcile_account, slug_or_id)


@router.post("/calls", name="create_strategy_lab_call")
def create_call(payload: dict = Depends(_json_body)):
    required = {"symbol", "direction", "published_at", "discovered_at", "expires_at"}
    if not required.issubset(payload):
        raise HTTPException(422, detail="invalid_input")
    return _call(paper.create_call, **payload)


@router.get("/calls/{call_id}", name="get_strategy_lab_call")
def get_call(call_id: str):
    return _call(paper.get_call, call_id)


@router.post("/calls/{call_id}/amend", name="amend_strategy_lab_call")
def amend_call(call_id: str, payload: dict = Depends(_json_body)):
    if "event_time" not in payload:
        raise HTTPException(422, detail="invalid_input")
    return _call(paper.amend_call, call_id, **payload)


@router.post("/calls/{call_id}/cancel", name="cancel_strategy_lab_call")
def cancel_call(call_id: str, payload: dict = Depends(_json_body)):
    if "event_time" not in payload:
        raise HTTPException(422, detail="invalid_input")
    return _call(paper.cancel_call, call_id, **payload)
