"""Authenticated Strategy Lab Phase 4 indicator registry, overlay, and parity routes."""

import json
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import verify_api_key
from core.strategy_lab import LabError, Store
from core.strategy_lab import indicators

router = APIRouter(
    prefix="/api/strategy-lab/indicators",
    tags=["Strategy Lab Indicators"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_slug": 422,
    "invalid_fidelity": 422,
    "invalid_status": 422,
    "invalid_input": 422,
    "invalid_bars": 422,
    "not_found": 404,
    "duplicate_indicator": 409,
    "open_questions_unresolved": 409,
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


async def _json_body(request: Request, limit: int = 256 * 1024) -> dict:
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


@router.get("", name="list_strategy_lab_indicators")
def list_indicators():
    return _call(indicators.list_indicators)


@router.post("", name="create_strategy_lab_indicator")
def create_indicator(payload: dict = Depends(_json_body)):
    allowed = {
        "slug", "name", "fidelity", "status", "source_url",
        "license_note", "market", "timeframe", "description",
    }
    if not payload or not set(payload).issubset(allowed):
        raise HTTPException(422, detail="invalid_input")
    if "slug" not in payload or "name" not in payload:
        raise HTTPException(422, detail="invalid_input")
    return _call(indicators.create_indicator, **payload)


@router.post("/seed/agp123r", name="seed_agp123r_indicator")
def seed_agp123r():
    return _call(indicators.seed_agp123r)


@router.get("/{slug_or_id}", name="get_strategy_lab_indicator")
def get_indicator(slug_or_id: str):
    return _call(indicators.get_indicator, slug_or_id)


@router.patch("/{slug_or_id}", name="update_strategy_lab_indicator")
def update_indicator(slug_or_id: str, payload: dict = Depends(_json_body)):
    allowed = {
        "name", "fidelity", "status", "source_url",
        "license_note", "market", "timeframe", "description",
    }
    if not payload or not set(payload).issubset(allowed):
        raise HTTPException(422, detail="invalid_input")
    return _call(indicators.update_indicator, slug_or_id, **payload)


@router.get("/{slug_or_id}/versions", name="list_indicator_versions")
def list_versions(slug_or_id: str):
    return _call(indicators.list_versions, slug_or_id)


@router.post("/{slug_or_id}/versions", name="create_indicator_version")
def create_version(slug_or_id: str, payload: dict = Depends(_json_body)):
    allowed = {
        "parameters", "formula_spec", "fidelity", "status",
        "open_questions", "evidence_refs", "overlay_schema", "notes",
    }
    if not payload or not set(payload).issubset(allowed):
        raise HTTPException(422, detail="invalid_input")
    if "parameters" not in payload or "formula_spec" not in payload:
        raise HTTPException(422, detail="invalid_input")
    return _call(indicators.create_version, slug_or_id, **payload)


@router.get("/versions/{version_id}", name="get_indicator_version")
def get_version(version_id: str):
    return _call(indicators.get_version, version_id)


@router.post("/versions/{version_id}/compute", name="compute_indicator_signals")
def compute_signals(version_id: str, payload: dict = Depends(_json_body)):
    symbol = payload.get("symbol")
    timeframe = payload.get("timeframe")
    bars = payload.get("bars")
    if not symbol or not timeframe or not isinstance(bars, list):
        raise HTTPException(422, detail="invalid_input")
    return _call(indicators.compute_and_store_signals, version_id, symbol, timeframe, bars)


@router.post("/versions/{version_id}/reference", name="record_indicator_reference_signals")
def record_reference_signals(version_id: str, payload: dict = Depends(_json_body)):
    symbol = payload.get("symbol")
    timeframe = payload.get("timeframe")
    signals = payload.get("signals")
    if not symbol or not timeframe or not isinstance(signals, list):
        raise HTTPException(422, detail="invalid_input")
    return _call(indicators.record_reference_signals, version_id, symbol, timeframe, signals)


@router.get("/versions/{version_id}/signals", name="list_indicator_signals")
def list_signals(
    version_id: str,
    origin: Optional[str] = None,
    symbol: Optional[str] = None,
    timeframe: Optional[str] = None,
):
    return _call(
        indicators.list_signals,
        version_id,
        origin=origin,
        symbol=symbol,
        timeframe=timeframe,
    )


@router.post("/versions/{version_id}/compare", name="compare_indicator_signals")
def compare_signals(version_id: str, payload: dict = Depends(_json_body)):
    symbol = payload.get("symbol")
    timeframe = payload.get("timeframe")
    tolerance = payload.get("time_tolerance_seconds", 0)
    if not symbol or not timeframe:
        raise HTTPException(422, detail="invalid_input")
    return _call(
        indicators.compare_signals,
        version_id,
        symbol,
        timeframe,
        time_tolerance_seconds=tolerance,
    )
