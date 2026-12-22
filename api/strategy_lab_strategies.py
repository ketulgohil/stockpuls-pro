"""Authenticated Strategy Lab Phase 5 strategy composition and backtest replay routes."""

import json
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import verify_api_key
from core.strategy_lab import LabError, Store
from core.strategy_lab import strategies

router = APIRouter(
    prefix="/api/strategy-lab/strategies",
    tags=["Strategy Lab Strategies"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_slug": 422,
    "invalid_fidelity": 422,
    "invalid_rules": 422,
    "invalid_session": 422,
    "invalid_exits": 422,
    "invalid_sizing": 422,
    "invalid_costs": 422,
    "invalid_split": 422,
    "invalid_bars": 422,
    "invalid_input": 422,
    "not_found": 404,
    "duplicate_strategy": 409,
    "backtest_required": 409,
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


@router.get("", name="list_strategy_lab_strategies")
def list_strategies():
    return _call(strategies.list_strategies)


@router.post("", name="create_strategy_lab_strategy")
def create_strategy(payload: dict = Depends(_json_body)):
    allowed = {"slug", "name", "description", "symbol", "timeframe", "fidelity"}
    if not payload or not set(payload).issubset(allowed):
        raise HTTPException(422, detail="invalid_input")
    if "slug" not in payload or "name" not in payload:
        raise HTTPException(422, detail="invalid_input")
    return _call(strategies.create_strategy, **payload)


@router.get("/{slug_or_id}", name="get_strategy_lab_strategy")
def get_strategy(slug_or_id: str):
    return _call(strategies.get_strategy, slug_or_id)


@router.get("/{slug_or_id}/versions", name="list_strategy_versions")
def list_versions(slug_or_id: str):
    return _call(strategies.list_strategy_versions, slug_or_id)


@router.post("/{slug_or_id}/versions", name="create_strategy_version")
def create_version(slug_or_id: str, payload: dict = Depends(_json_body)):
    allowed = {"indicator_version_id", "rules", "session", "exits", "sizing", "costs"}
    if not set(payload).issubset(allowed):
        raise HTTPException(422, detail="invalid_input")
    return _call(strategies.create_strategy_version, slug_or_id, **payload)


@router.get("/versions/{version_id}", name="get_strategy_version")
def get_version(version_id: str):
    return _call(strategies.get_strategy_version, version_id)


@router.post("/versions/{version_id}/approve", name="approve_strategy_version")
def approve_version(version_id: str, payload: dict = Depends(_json_body)):
    approved_by = payload.get("approved_by")
    if not approved_by:
        raise HTTPException(422, detail="invalid_input")
    return _call(
        strategies.approve_strategy_version,
        version_id,
        approved_by=approved_by,
        approval_note=payload.get("approval_note"),
        confirm_approximate=bool(payload.get("confirm_approximate", False)),
    )


@router.post("/versions/{version_id}/backtest", name="run_strategy_backtest")
def run_backtest(version_id: str, payload: dict = Depends(_json_body)):
    symbol = payload.get("symbol")
    timeframe = payload.get("timeframe")
    bars = payload.get("bars")
    if not symbol or not timeframe or not isinstance(bars, list):
        raise HTTPException(422, detail="invalid_input")
    return _call(
        strategies.run_backtest,
        version_id,
        symbol,
        timeframe,
        bars,
        split=payload.get("split", "in_sample"),
        indicator_signals=payload.get("indicator_signals"),
        initial_capital=float(payload.get("initial_capital", 100_000.0)),
        same_bar_policy=payload.get("same_bar_policy", "stop_first"),
    )


@router.get("/versions/{version_id}/backtests", name="list_strategy_backtests")
def list_backtests(version_id: str, split: Optional[str] = None):
    return _call(strategies.list_backtests, version_id, split=split)
