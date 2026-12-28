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


NORMALIZER_VERSION = "upstox_candle_v1"


def _normalize_provider_bars(raw_bars: list) -> list[dict]:
    """Normalize and strictly validate Upstox-style candles (`timestamp` -> `time`).

    Rejects non-finite OHLCV, non-positive prices, negative volume, invalid OHLC
    bounds, and conflicting duplicate timestamps. Identical duplicates are
    deduplicated and output is sorted chronologically by parsed timestamp.
    """
    import math
    from datetime import datetime

    by_epoch: dict[float, dict] = {}
    for row in raw_bars:
        if not isinstance(row, dict):
            raise ValueError("invalid_provider_bar_row")
        ts = row.get("time") or row.get("timestamp")
        if not ts:
            raise ValueError("missing_bar_timestamp")
        time_str = str(ts).strip()
        try:
            dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("invalid_bar_timestamp") from exc

        try:
            o = float(row["open"])
            h = float(row["high"])
            l = float(row["low"])
            c = float(row["close"])
            v = float(row.get("volume", 0.0) or 0.0)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("invalid_bar_ohlcv") from exc

        if not all(math.isfinite(x) for x in (o, h, l, c, v)):
            raise ValueError("non_finite_bar_ohlcv")
        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            raise ValueError("non_positive_bar_price")
        if v < 0:
            raise ValueError("negative_bar_volume")
        if h < max(o, c, l) or l > min(o, c, h):
            raise ValueError("invalid_bar_ohlc_bounds")

        bar = {
            "time": time_str,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": v,
        }
        key = dt.timestamp() if dt.tzinfo is not None else dt.replace(tzinfo=None).timestamp()
        existing = by_epoch.get(key)
        if existing is not None:
            if any(
                not math.isclose(existing[k], bar[k], rel_tol=0.0, abs_tol=1e-9)
                for k in ("open", "high", "low", "close", "volume")
            ):
                raise ValueError("conflicting_duplicate_bar")
            continue
        by_epoch[key] = bar

    return [by_epoch[k] for k in sorted(by_epoch)]


@router.post("/versions/{version_id}/validate", name="run_trusted_validation")
async def run_trusted_validation(version_id: str, request: Request, payload: dict = Depends(_json_body)):
    """Server-owned provider-backed validation workflow.

    Fetches authoritative historical bars from the server's configured provider
    over an explicit historical date range (never caller-supplied bars/signals),
    normalizes and validates provider candles (`timestamp` -> `time`), checks
    the exchange calendar for holidays/expiry, splits chronologically into
    disjoint in-sample (70%) and out-of-sample (30%) windows, and records
    verified validation artifacts eligible for human approval.
    """
    from datetime import date, timedelta
    from core.trader_core.calendar import CalendarError, get_default_calendar

    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"backtest:{client_ip}", limit=15, window_seconds=60)

    symbol = str(payload.get("symbol") or "").strip().upper()
    timeframe = str(payload.get("timeframe") or "5m").strip().lower()
    if not symbol:
        raise HTTPException(422, detail="invalid_input")
    if "bars" in payload or "data_verified" in payload or "indicator_signals" in payload:
        raise HTTPException(422, detail="caller_supplied_validation_data_not_allowed")

    interval_map = {"1m": "1minute", "5m": "5minute", "15m": "15minute", "30m": "30minute", "1h": "60minute", "1d": "day"}
    provider_interval = interval_map.get(timeframe)
    if not provider_interval:
        raise HTTPException(422, detail="unknown_timeframe")

    default_lookback_days = 90 if timeframe == "1d" else 25
    today = date.today()
    to_date = str(payload.get("to_date") or today.isoformat()).strip()
    from_date = str(payload.get("from_date") or (today - timedelta(days=default_lookback_days)).isoformat()).strip()
    try:
        fd = date.fromisoformat(from_date)
        td = date.fromisoformat(to_date)
    except ValueError:
        raise HTTPException(422, detail="invalid_date_range") from None
    if fd >= td:
        raise HTTPException(422, detail="invalid_date_range")

    try:
        cal = get_default_calendar()
        cal.check_valid_for_date(fd)
        cal.check_valid_for_date(td)
    except CalendarError as exc:
        raise HTTPException(503, detail=f"calendar_unavailable: {type(exc).__name__}") from None
    holidays = set(cal.holidays.keys())
    calendar_revision = f"{cal.exchange}:{cal.segment}:{cal.metadata.version}:{str(cal.metadata.checksum)[:12]}"

    provider_fn = getattr(request.app.state, "validation_bar_provider", None)
    if provider_fn is not None:
        raw_bars = await provider_fn(symbol, provider_interval, from_date=from_date, to_date=to_date)
    else:
        try:
            from core.upstox.client import UpstoxClient
            client = UpstoxClient()
            raw_bars = await client.get_candles(
                symbol,
                interval=provider_interval,
                from_date=from_date,
                to_date=to_date,
            )
        except Exception as exc:
            raise HTTPException(503, detail=f"provider_unavailable: {type(exc).__name__}") from None

    if not isinstance(raw_bars, list):
        raise HTTPException(503, detail="insufficient_provider_bars")

    try:
        bars = _normalize_provider_bars(raw_bars)
    except ValueError as exc:
        raise HTTPException(503, detail=f"invalid_provider_bars: {exc}") from None
    if len(bars) < 20:
        raise HTTPException(503, detail="insufficient_provider_bars")

    split_idx = int(len(bars) * 0.70)
    in_sample_bars = bars[:split_idx]
    out_of_sample_bars = bars[split_idx:]
    if not in_sample_bars or not out_of_sample_bars:
        raise HTTPException(503, detail="insufficient_provider_bars")

    same_bar_policy = str(payload.get("same_bar_policy") or "stop_first")
    initial_capital = float(payload.get("initial_capital", 100_000.0))
    dataset_ref = {
        "provider": "upstox_historical",
        "symbol": symbol,
        "interval": provider_interval,
        "requested_from": from_date,
        "requested_to": to_date,
        "returned_bar_count": len(bars),
        "normalizer_version": NORMALIZER_VERSION,
    }

    in_sample_bt = _call(
        strategies.run_backtest,
        version_id,
        symbol,
        timeframe,
        in_sample_bars,
        split="in_sample",
        indicator_signals=None,
        initial_capital=initial_capital,
        same_bar_policy=same_bar_policy,
        run_kind="verified_validation",
        data_source="upstox_historical",
        data_verified=True,
        min_trades=1,
        min_coverage_ratio=0.80,
        holidays=holidays,
        calendar_revision=calendar_revision,
        range_start=from_date,
        range_end=to_date,
        dataset_ref=dataset_ref,
    )
    out_of_sample_bt = _call(
        strategies.run_backtest,
        version_id,
        symbol,
        timeframe,
        out_of_sample_bars,
        split="out_of_sample",
        indicator_signals=None,
        initial_capital=initial_capital,
        same_bar_policy=same_bar_policy,
        run_kind="verified_validation",
        data_source="upstox_historical",
        data_verified=True,
        min_trades=1,
        min_coverage_ratio=0.80,
        holidays=holidays,
        calendar_revision=calendar_revision,
        range_start=from_date,
        range_end=to_date,
        dataset_ref=dataset_ref,
    )
    artifact = _call(
        strategies.get_validation_artifact,
        version_id,
        backtest_id=out_of_sample_bt["id"],
    )
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "from_date": from_date,
        "to_date": to_date,
        "data_source": "upstox_historical",
        "data_verified": True,
        "calendar_revision": calendar_revision,
        "holidays_excluded_count": len(holidays),
        "in_sample_backtest_id": in_sample_bt["id"],
        "out_of_sample_backtest_id": out_of_sample_bt["id"],
        "validation_artifact": artifact["validation_artifact"],
    }


@router.get("/versions/{version_id}/validation-artifact", name="get_validation_artifact")
def get_validation_artifact(version_id: str, backtest_id: Optional[str] = None):
    return _call(strategies.get_validation_artifact, version_id, backtest_id=backtest_id)


@router.get("/versions/{version_id}/backtests", name="list_strategy_backtests")
def list_backtests(version_id: str, split: Optional[str] = None):
    return _call(strategies.list_backtests, version_id, split=split)
