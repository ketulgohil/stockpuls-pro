"""Authenticated Strategy Lab Phase 7 daily reporting and reconciliation routes."""

import json
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import verify_api_key
from core.strategy_lab import LabError, Store
from core.strategy_lab import reporting

router = APIRouter(
    prefix="/api/strategy-lab/reports",
    tags=["Strategy Lab Reports"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_input": 422,
    "not_found": 404,
    "market_not_closed": 409,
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


async def _json_body(request: Request, limit: int = 64 * 1024) -> dict:
    body = BytesIO()
    async for chunk in request.stream():
        if body.tell() + len(chunk) > limit:
            raise HTTPException(413, detail="too_large")
        body.write(chunk)
    raw = body.getvalue()
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise HTTPException(422, detail="invalid_input") from None
    if not isinstance(payload, dict):
        raise HTTPException(422, detail="invalid_input")
    return payload


@router.post("/daily", name="generate_strategy_lab_daily_report")
def generate_daily(payload: dict = Depends(_json_body)):
    return _call(
        reporting.generate_daily_report,
        report_date=payload.get("report_date"),
        market_close_utc=payload.get("market_close_utc", reporting.DEFAULT_MARKET_CLOSE_UTC),
        scope=payload.get("scope", "all"),
        prices_by_symbol=payload.get("prices_by_symbol"),
        require_market_close=bool(payload.get("require_market_close", False)),
    )


@router.get("", name="list_strategy_lab_reports")
def list_reports(limit: int = 30):
    return _call(reporting.list_reports, limit=limit)


@router.get("/activity", name="list_strategy_lab_activity")
def list_activity(limit: int = 50):
    return _call(reporting.list_activity_log, limit=limit)


@router.get("/{report_id}", name="get_strategy_lab_report")
def get_report(report_id: str):
    return _call(reporting.get_report, report_id)


@router.post("/{report_id}/delivered", name="mark_strategy_lab_report_delivered")
def mark_delivered(report_id: str):
    return _call(reporting.mark_report_delivered, report_id)
