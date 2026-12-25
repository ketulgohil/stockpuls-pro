"""Authenticated Strategy Lab Phase 5 strategy composition and backtest replay routes."""

import json
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import rate_limiter, verify_api_key
from core.strategy_lab import LabError, Store
from core.strategy_lab import strategies
from core.strategy_lab.eligibility import parse_strict_bool, resolve_approver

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
    "version_immutable": 409,
    "version_deprecated": 409,
    "indicator_deprecated": 409,
    "indicator_not_verified": 409,
    "indicator_not_exact": 409,
    "indicator_not_found": 404,
    "shadow_only_strategy": 409,
    "config_hash_mismatch": 409,
    "validation_evidence_invalid": 409,
    "validation_version_mismatch": 409,
    "external_fixture_not_eligible": 409,
    "unverified_data": 409,
    "spoofed_signals_not_eligible": 409,
    "future_data_leakage": 409,
    "insufficient_coverage": 409,
    "insufficient_sample": 409,
    "split_overlap": 409,
    "unknown_indicator_engine": 422,
    "indicator_engine_required": 422,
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


@router.get("/versions/{from_version_id}/diff/{to_version_id}", name="diff_strategy_versions")
def diff_versions(from_version_id: str, to_version_id: str):
    return _call(strategies.diff_strategy_versions, from_version_id, to_version_id)


@router.post("/{slug_or_id}/draft-from-spec", name="create_draft_from_spec")
def create_draft_from_spec(slug_or_id: str, payload: dict = Depends(_json_body)):
    indicator_version_id = payload.get("indicator_version_id")
    spec = {k: v for k, v in payload.items() if k != "indicator_version_id"}
    try:
        validated = strategies.build_draft_from_spec(spec)
    except LabError as exc:
        raise HTTPException(_ERROR_STATUS.get(exc.code, 422), detail=exc.code) from None
    return _call(
        strategies.create_strategy_version,
        slug_or_id,
        indicator_version_id=indicator_version_id,
        **validated,
    )


@router.post("/versions/{version_id}/approve", name="approve_strategy_version")
def approve_version(
    version_id: str,
    request: Request,
    payload: dict = Depends(_json_body),
):
    auth_identity = getattr(request.state, "auth_identity", None)
    try:
        effective_approver = resolve_approver(auth_identity, payload.get("approved_by"))
        confirm_approximate = parse_strict_bool(
            payload.get("confirm_approximate"),
            default=False,
            field="invalid_input",
        )
    except LabError as exc:
        raise HTTPException(422, detail=exc.code) from None
    return _call(
        strategies.approve_strategy_version,
        version_id,
        approved_by=effective_approver,
        authenticated_identity=auth_identity,
        approval_note=payload.get("approval_note"),
        confirm_approximate=confirm_approximate,
    )


@router.post("/versions/{version_id}/backtest", name="run_strategy_backtest")
def run_backtest(version_id: str, request: Request, payload: dict = Depends(_json_body)):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"backtest:{client_ip}", limit=30, window_seconds=60)
    symbol = payload.get("symbol")
    timeframe = payload.get("timeframe")
    bars = payload.get("bars")
    if not symbol or not timeframe or not isinstance(bars, list):
        raise HTTPException(422, detail="invalid_input")
    try:
        # Still reject malformed boolean values (e.g. "false") rather than coercing.
        parse_strict_bool(
            payload.get("data_verified"),
            default=False,
            field="invalid_input",
        )
        req_min_trades = int(payload.get("min_trades", 1))
        req_min_coverage = float(payload.get("min_coverage_ratio", 0.80))
    except (LabError, TypeError, ValueError):
        raise HTTPException(422, detail="invalid_input") from None
    if req_min_trades < 1 or not (0.80 <= req_min_coverage <= 1.0):
        raise HTTPException(422, detail="invalid_input")

    # Caller-supplied HTTP bar payloads can NEVER self-attest data_verified=True
    # or run_kind='verified_validation'. Only server-side provider runs can.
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
        run_kind="external_fixture",
        data_source="external_fixture",
        data_verified=False,
        min_trades=req_min_trades,
        min_coverage_ratio=req_min_coverage,
    )


@router.get("/versions/{version_id}/validation-artifact", name="get_validation_artifact")
def get_validation_artifact(version_id: str, backtest_id: Optional[str] = None):
    return _call(strategies.get_validation_artifact, version_id, backtest_id=backtest_id)


@router.get("/versions/{version_id}/backtests", name="list_strategy_backtests")
def list_backtests(version_id: str, split: Optional[str] = None):
    return _call(strategies.list_backtests, version_id, split=split)
