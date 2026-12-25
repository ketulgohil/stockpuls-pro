"""Authenticated, offline Strategy Lab imports."""

import json
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import rate_limiter, verify_api_key
from core.strategy_lab import LabError, Store, media
from core.strategy_lab.desktop_extract import (
    approve_extraction,
    get_extraction_status,
    reject_extraction,
    trigger_desktop_extraction,
)

router = APIRouter(
    prefix="/api/strategy-lab",
    tags=["Strategy Lab"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_url": 422,
    "invalid_filename": 422,
    "unsupported_type": 415,
    "empty_upload": 422,
    "too_large": 413,
    "invalid_video": 422,
    "not_found": 404,
    "not_retryable": 409,
    "unsafe_storage": 503,
    "storage_error": 503,
    "unsupported_schema": 503,
}


def _call(operation, *args):
    try:
        return operation(Store(), *args)
    except LabError as exc:
        code = exc.code if exc.code in _ERROR_STATUS else "storage_error"
        raise HTTPException(_ERROR_STATUS[code], detail=code) from None


async def _bounded_body(request: Request, limit: int) -> bytes:
    body = BytesIO()
    async for chunk in request.stream():
        if body.tell() + len(chunk) > limit:
            raise HTTPException(413, detail="too_large")
        body.write(chunk)
    return body.getvalue()


async def _reference(request: Request) -> str:
    raw = await _bounded_body(request, 16 * 1024)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise HTTPException(422, detail="invalid_url") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("url"), str):
        raise HTTPException(422, detail="invalid_url")
    return payload["url"]


async def _upload(request: Request) -> bytes:
    return await _bounded_body(request, media.MAX_BYTES)


# Only stream reads are async; FastAPI runs the synchronous Store work in workers.
@router.get("/sources")
def sources():
    return _call(Store.list)


@router.get("/sources/{id}")
def source(id: str):
    return _call(Store.get, id)


@router.post("/references")
def add_reference(request: Request, url: str = Depends(_reference)):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"media_ref:{client_ip}", limit=60, window_seconds=60)
    return _call(Store.add_reference, url)


@router.post("/uploads")
def add_upload(request: Request, filename: str = "", data: bytes = Depends(_upload)):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"media_upload:{client_ip}", limit=30, window_seconds=60)
    result = _call(Store.add_upload, filename, data)
    if result.get("status") == "ready" and not result.get("duplicate"):
        extraction = trigger_desktop_extraction(result["id"], filename, data, Store().path.parent)
        if extraction:
            result = {**result, "extraction": extraction}
    return result


@router.get("/sources/{id}/extraction")
def source_extraction(id: str):
    _call(Store.get, id)
    try:
        return get_extraction_status(id, Store().path.parent)
    except ValueError:
        raise HTTPException(400, "invalid_id") from None


@router.post("/sources/{id}/extract")
def trigger_source_extraction(id: str):
    record = _call(Store.get, id)
    if record.get("kind") != "upload" or record.get("status") != "ready":
        raise HTTPException(400, "not_extractable")
    store = Store()
    with store._transaction() as db:
        row = db.execute("SELECT original FROM evidence WHERE source_id=?", (id,)).fetchone()
    if not row:
        raise HTTPException(404, "not_found")
    extraction = trigger_desktop_extraction(id, record["label"], row[0], store.path.parent)
    if not extraction:
        raise HTTPException(503, "desktop_extractor_unavailable")
    return extraction


async def _optional_reason(request: Request) -> Optional[str]:
    try:
        raw = await request.body()
    except Exception:
        return None
    if not raw:
        return None
    try:
        body = json.loads(raw)
    except Exception:
        raise HTTPException(400, "invalid_json") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "invalid_json")
    reason = body.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise HTTPException(422, "invalid_reason")
    return reason


@router.post("/sources/{id}/approve")
async def approve_source_extraction(id: str, request: Request):
    _call(Store.get, id)
    reason = await _optional_reason(request)
    auth_identity = getattr(request.state, "auth_identity", None)
    decided_by = getattr(auth_identity, "username", None) or getattr(auth_identity, "actor", None) or "operator"
    try:
        return approve_extraction(id, Store().path.parent, reason=reason, decided_by=decided_by)
    except FileNotFoundError:
        raise HTTPException(404, "extraction_summary_not_found") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc) or "invalid_id") from None


@router.post("/sources/{id}/reject")
async def reject_source_extraction(id: str, request: Request):
    _call(Store.get, id)
    reason = await _optional_reason(request)
    auth_identity = getattr(request.state, "auth_identity", None)
    decided_by = getattr(auth_identity, "username", None) or getattr(auth_identity, "actor", None) or "operator"
    try:
        return reject_extraction(id, Store().path.parent, reason=reason, decided_by=decided_by)
    except FileNotFoundError:
        raise HTTPException(404, "extraction_summary_not_found") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc) or "invalid_id") from None


@router.post("/sources/{id}/retry")
def retry(id: str):
    return _call(Store.retry, id)


@router.post("/cleanup")
def cleanup():
    return {"count": _call(Store.cleanup)}
