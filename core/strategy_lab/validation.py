"""Trustworthy validation evidence artifacts and policy checks for Strategy Lab.

Pure Python (no numpy/pandas/network/api/trading imports) so it imports cleanly
under ``python -S`` and stays isolated from live broker stores.

Guarantees:
- Externally imported fixture runs (caller-supplied signals or unverified data)
  are explicitly separated from approval-eligible validation runs.
- Backtests dispatch through registered indicator implementations rather than
  indiscriminately invoking AGP123R.
- Approval checks verify version hash, data hash, data verification status,
  signal origin, split separation (no overlap or same-range train/holdout),
  future data leakage, bar coverage, and minimum sample sufficiency.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .indicators import _parse_iso, compute_agp123r_approx
from .media import LabError

DEFAULT_MIN_TRADES = 1
DEFAULT_MIN_COVERAGE_RATIO = 0.80

RUN_KINDS = ("verified_validation", "external_fixture")
SIGNAL_ORIGINS = ("registered_engine", "external_fixture")

TIMEFRAME_SECONDS: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "1d": 86400,
    "day": 86400,
}
IST = timezone(timedelta(hours=5, minutes=30))
SESSION_START_SECONDS = 9 * 60 * 60 + 15 * 60
SESSION_END_SECONDS = 15 * 60 * 60 + 30 * 60

IndicatorEngine = Callable[[List[Dict[str, Any]], Optional[Dict[str, Any]]], Dict[str, Any]]

INDICATOR_ENGINES: Dict[str, IndicatorEngine] = {
    "agp123r_approx": compute_agp123r_approx,
}

_CACHED_CODE_REVISION: Optional[str] = None


def register_indicator_engine(name: str, engine: IndicatorEngine) -> None:
    """Register a deterministic closed-bar indicator engine for backtest dispatch."""
    if not isinstance(name, str) or not name.strip() or not callable(engine):
        raise LabError("invalid_input")
    INDICATOR_ENGINES[name.strip()] = engine


def get_code_revision() -> str:
    """Return the current git commit SHA (short) or ``'unknown'`` if unavailable."""
    global _CACHED_CODE_REVISION
    if _CACHED_CODE_REVISION is not None:
        return _CACHED_CODE_REVISION
    repo_root = Path(__file__).resolve().parents[2]
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=2,
        )
        rev = proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "unknown"
    except (OSError, subprocess.SubprocessError):
        rev = "unknown"
    _CACHED_CODE_REVISION = rev
    return rev


def compute_data_hash(bars: List[Dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 hex digest over validated OHLCV bars."""
    canonical_rows = [
        [
            str(b.get("time", "")),
            float(b.get("open", 0.0)),
            float(b.get("high", 0.0)),
            float(b.get("low", 0.0)),
            float(b.get("close", 0.0)),
            float(b.get("volume", 0.0)),
        ]
        for b in bars
    ]
    payload = json.dumps(canonical_rows, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def resolve_indicator_signals(
    indicator_version: Optional[Dict[str, Any]],
    bars: List[Dict[str, Any]],
    supplied_signals: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], str, Optional[str]]:
    """Resolve indicator signals through the registered engine registry.

    Returns ``(signals, signal_origin, engine_name)``.
    Caller-supplied signals are always labelled ``'external_fixture'`` so they
    cannot masquerade as computed validation evidence.
    """
    if supplied_signals is not None:
        if not isinstance(supplied_signals, list):
            raise LabError("invalid_input")
        engine_name = None
        if indicator_version and isinstance(indicator_version.get("formula_spec"), dict):
            engine_name = indicator_version["formula_spec"].get("engine")
        return supplied_signals, "external_fixture", engine_name

    if indicator_version is None:
        raise LabError("indicator_engine_required")

    formula_spec = indicator_version.get("formula_spec") or {}
    if isinstance(formula_spec, str):
        try:
            formula_spec = json.loads(formula_spec)
        except ValueError:
            formula_spec = {}
    engine_name = formula_spec.get("engine")
    if not engine_name or engine_name not in INDICATOR_ENGINES:
        raise LabError("unknown_indicator_engine")

    params = indicator_version.get("parameters") or {}
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except ValueError:
            params = {}
    output = INDICATOR_ENGINES[engine_name](bars, params)
    signals = output.get("signals", []) if isinstance(output, dict) else []
    return signals, "registered_engine", engine_name


def _is_trading_day(d: date, holidays: Set[date]) -> bool:
    return d.weekday() < 5 and d not in holidays


def _parse_holidays(holidays: Optional[Set[Any]]) -> Set[date]:
    parsed: Set[date] = set()
    if not holidays:
        return parsed
    for item in holidays:
        if isinstance(item, date) and not isinstance(item, datetime):
            parsed.add(item)
        elif isinstance(item, datetime):
            parsed.add(item.date())
        elif isinstance(item, str):
            try:
                parsed.add(date.fromisoformat(item[:10]))
            except ValueError:
                continue
    return parsed


def analyze_bar_coverage(
    bars: List[Dict[str, Any]],
    timeframe: str,
    *,
    min_coverage_ratio: float = DEFAULT_MIN_COVERAGE_RATIO,
    holidays: Optional[Set[Any]] = None,
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
) -> Dict[str, Any]:
    """Check bar continuity, gaps, and coverage ratio excluding weekends, holidays, and overnight gaps."""
    if not (0.0 < float(min_coverage_ratio) <= 1.0):
        raise LabError("invalid_input")
    bar_count = len(bars)
    if bar_count == 0:
        return {
            "bar_count": 0,
            "expected_bars": 0,
            "coverage_ratio": 0.0,
            "gap_count": 0,
            "min_required_ratio": float(min_coverage_ratio),
            "sufficient": False,
        }

    step_seconds = TIMEFRAME_SECONDS.get(str(timeframe).strip().lower())
    if step_seconds is None:
        return {
            "bar_count": bar_count,
            "expected_bars": None,
            "coverage_ratio": 0.0,
            "gap_count": 0,
            "min_required_ratio": float(min_coverage_ratio),
            "sufficient": False,
            "reason": "unknown_timeframe",
        }
    if bar_count == 1:
        return {
            "bar_count": 1,
            "expected_bars": 1,
            "coverage_ratio": 1.0,
            "gap_count": 0,
            "min_required_ratio": float(min_coverage_ratio),
            "sufficient": False,
            "reason": "insufficient_bars",
        }

    holiday_dates = _parse_holidays(holidays)
    dts = [b["dt"] if isinstance(b.get("dt"), datetime) else _parse_iso(b["time"]) for b in bars]

    if step_seconds >= 86400:
        # Daily (or multi-day) bars: count only Mon-Fri non-holiday trading dates in range.
        start_d = date.fromisoformat(str(range_start)[:10]) if range_start else dts[0].date()
        end_d = date.fromisoformat(str(range_end)[:10]) if range_end else dts[-1].date()
        trading_days: List[date] = []
        cur = start_d
        while cur <= end_d:
            if _is_trading_day(cur, holiday_dates):
                trading_days.append(cur)
            cur += timedelta(days=1)
        expected_bars = max(1, len(trading_days))
        seen_days = {dt.date() for dt in dts if _is_trading_day(dt.date(), holiday_dates)}
        gap_count = max(0, len(trading_days) - len(seen_days))
    else:
        # Intraday coverage is measured against the exchange session, not the
        # observed first/last candle. This prevents a truncated provider
        # response from redefining the expected range as complete.
        has_requested_range = bool(range_start and range_end)
        if has_requested_range:
            session_dts: List[datetime] = []
            for dt in dts:
                local_dt = dt.astimezone(IST) if dt.tzinfo else dt.replace(tzinfo=IST)
                seconds = (
                    local_dt.hour * 60 * 60
                    + local_dt.minute * 60
                    + local_dt.second
                )
                if (
                    _is_trading_day(local_dt.date(), holiday_dates)
                    and SESSION_START_SECONDS <= seconds < SESSION_END_SECONDS
                ):
                    session_dts.append(local_dt)
            bar_count = len(session_dts)
        else:
            session_dts = dts
        if has_requested_range:
            start_d = date.fromisoformat(str(range_start)[:10])
            end_d = date.fromisoformat(str(range_end)[:10])
        elif session_dts:
            start_d = session_dts[0].date()
            end_d = session_dts[-1].date()
        else:
            start_d = dts[0].date()
            end_d = dts[-1].date()

        trading_days = []
        cur = start_d
        while cur <= end_d:
            if _is_trading_day(cur, holiday_dates):
                trading_days.append(cur)
            cur += timedelta(days=1)

        if has_requested_range:
            expected_per_day = max(
                1, (SESSION_END_SECONDS - SESSION_START_SECONDS) // step_seconds
            )
            expected_bars = max(1, len(trading_days) * expected_per_day)
            gap_count = max(0, expected_bars - bar_count)
        else:
            # Preserve observed-window behavior for local fixture/backtest
            # callers that did not provide an authoritative requested range.
            by_day: Dict[date, List[datetime]] = {}
            for dt in dts:
                by_day.setdefault(dt.date(), []).append(dt)
            expected_bars = 0
            gap_count = 0
            for day_dts in by_day.values():
                day_dts_sorted = sorted(day_dts)
                span = (day_dts_sorted[-1] - day_dts_sorted[0]).total_seconds()
                day_expected = max(1, int(round(span / step_seconds)) + 1)
                expected_bars += day_expected
                for prev_dt, cur_dt in zip(day_dts_sorted, day_dts_sorted[1:]):
                    delta = (cur_dt - prev_dt).total_seconds()
                    if delta > step_seconds * 1.5:
                        gap_count += max(1, int(round(delta / step_seconds)) - 1)
            expected_bars = max(1, expected_bars)

    coverage_ratio = min(1.0, bar_count / expected_bars)
    sufficient = coverage_ratio >= float(min_coverage_ratio)
    return {
        "bar_count": bar_count,
        "expected_bars": expected_bars,
        "coverage_ratio": round(coverage_ratio, 4),
        "gap_count": gap_count,
        "min_required_ratio": float(min_coverage_ratio),
        "sufficient": sufficient,
    }


def check_signal_leakage(
    bars: List[Dict[str, Any]],
    indicator_signals: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Detect lookahead or future-timestamp leakage in indicator signals."""
    reasons: List[str] = []
    future_signal_count = 0
    if not bars:
        return {"leakage_detected": False, "future_signal_count": 0, "reasons": []}

    window_end = bars[-1]["dt"] if isinstance(bars[-1].get("dt"), datetime) else _parse_iso(bars[-1]["time"])
    for sig in indicator_signals:
        if not isinstance(sig, dict) or "confirmed_at" not in sig:
            reasons.append("missing_confirmed_at")
            continue
        conf_dt = _parse_iso(sig["confirmed_at"])
        if sig.get("bar_time"):
            bar_dt = _parse_iso(sig["bar_time"])
            if conf_dt < bar_dt:
                reasons.append("confirmed_before_bar_time")
        if conf_dt > window_end:
            future_signal_count += 1
            reasons.append("signal_after_window_end")

    deduped = sorted(set(reasons))
    return {
        "leakage_detected": len(deduped) > 0,
        "future_signal_count": future_signal_count,
        "reasons": deduped,
    }


def check_split_separation(
    in_sample_ranges: List[Tuple[str, str]],
    out_of_sample_range: Tuple[str, str],
) -> Dict[str, Any]:
    """Ensure out-of-sample holdout window is strictly after and disjoint from training."""
    oos_start = _parse_iso(out_of_sample_range[0])
    oos_end = _parse_iso(out_of_sample_range[1])
    if oos_end < oos_start:
        return {"disjoint": False, "reason": "invalid_split_range", "embargo_seconds": None}

    min_embargo: Optional[float] = None
    for is_start_s, is_end_s in in_sample_ranges:
        is_start = _parse_iso(is_start_s)
        is_end = _parse_iso(is_end_s)
        # Same range, overlapping range, or holdout before training are all rejected.
        if oos_start <= is_end:
            return {"disjoint": False, "reason": "split_overlap", "embargo_seconds": (oos_start - is_end).total_seconds()}
        embargo = (oos_start - is_end).total_seconds()
        if min_embargo is None or embargo < min_embargo:
            min_embargo = embargo

    return {"disjoint": True, "reason": None, "embargo_seconds": min_embargo}


def build_validation_artifact(
    *,
    version_id: str,
    version_config_hash: str,
    bars: List[Dict[str, Any]],
    timeframe: str,
    split: str,
    costs: Dict[str, Any],
    trade_count: int,
    signal_origin: str,
    indicator_engine: Optional[str],
    indicator_signals: List[Dict[str, Any]],
    run_kind: str,
    data_source: str,
    data_verified: bool,
    min_trades: int = DEFAULT_MIN_TRADES,
    min_coverage_ratio: float = DEFAULT_MIN_COVERAGE_RATIO,
    holidays: Optional[Set[Any]] = None,
    calendar_revision: Optional[str] = None,
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
    dataset_ref: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Construct an immutable, reproducible validation evidence artifact."""
    if run_kind not in RUN_KINDS:
        raise LabError("invalid_input")
    if signal_origin not in SIGNAL_ORIGINS:
        raise LabError("invalid_input")
    if isinstance(min_trades, bool) or int(min_trades) < 1:
        raise LabError("invalid_input")
    if not (0.50 <= float(min_coverage_ratio) <= 1.0):
        raise LabError("invalid_input")

    data_hash = compute_data_hash(bars)
    coverage = analyze_bar_coverage(
        bars,
        timeframe,
        min_coverage_ratio=min_coverage_ratio,
        holidays=holidays,
        range_start=range_start,
        range_end=range_end,
    )
    leakage = check_signal_leakage(bars, indicator_signals)
    sample_sufficient = int(trade_count) >= int(min_trades)

    reasons: List[str] = []
    if split != "out_of_sample":
        reasons.append("not_out_of_sample")
    if run_kind == "external_fixture":
        reasons.append("external_fixture_not_eligible")
    if not data_verified:
        reasons.append("unverified_data")
    if signal_origin != "registered_engine":
        reasons.append("spoofed_signals_not_eligible")
    if leakage["leakage_detected"]:
        reasons.append("future_data_leakage")
    if not coverage["sufficient"]:
        reasons.append("insufficient_coverage")
    if not sample_sufficient:
        reasons.append("insufficient_sample")

    return {
        "schema_version": 1,
        "run_kind": run_kind,
        "data_source": data_source,
        "data_verified": bool(data_verified),
        "version_id": version_id,
        "version_config_hash": version_config_hash,
        "data_hash": data_hash,
        "signal_origin": signal_origin,
        "indicator_engine": indicator_engine,
        "split": split,
        "split_range": {
            "start_time": bars[0]["time"],
            "end_time": bars[-1]["time"],
        },
        "coverage": coverage,
        "costs": {
            "fee_bps": float(costs.get("fee_bps", 0.0)),
            "slippage_bps": float(costs.get("slippage_bps", 0.0)),
        },
        "code_revision": get_code_revision(),
        "calendar_revision": calendar_revision,
        "dataset_ref": dict(dataset_ref) if isinstance(dataset_ref, dict) else None,
        "sample_sufficiency": {
            "trade_count": int(trade_count),
            "min_trades": int(min_trades),
            "sufficient": sample_sufficient,
        },
        "leakage_check": leakage,
        "policy_outcome": {
            "approval_eligible": len(reasons) == 0,
            "reasons": reasons,
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def evaluate_validation_evidence(db, version_row: Any, expected_config_hash: str) -> Dict[str, Any]:
    """Validate persisted backtest artifacts before allowing strategy approval."""
    ver = dict(version_row)
    rows = db.execute(
        """SELECT id, split, start_time, end_time, config, metrics
           FROM strategy_backtests
           WHERE strategy_version_id=?
           ORDER BY created_at DESC""",
        (ver["id"],),
    ).fetchall()

    in_sample_ranges: List[Tuple[str, str]] = []
    oos_rows: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        if item["split"] == "in_sample":
            in_sample_ranges.append((item["start_time"], item["end_time"]))
        elif item["split"] == "out_of_sample":
            oos_rows.append(item)

    if not oos_rows:
        raise LabError("backtest_required")

    rejection_reasons: List[str] = []
    for row in oos_rows:
        cfg = json.loads(row["config"]) if isinstance(row["config"], str) else (row["config"] or {})
        artifact = cfg.get("validation_artifact")
        if not isinstance(artifact, dict):
            rejection_reasons.append("validation_evidence_invalid")
            continue

        row_reasons: List[str] = []
        if artifact.get("version_config_hash") != expected_config_hash:
            row_reasons.append("validation_version_mismatch")
        if artifact.get("run_kind") != "verified_validation":
            row_reasons.append("external_fixture_not_eligible")
        if artifact.get("data_verified") is not True:
            row_reasons.append("unverified_data")
        if artifact.get("signal_origin") != "registered_engine":
            row_reasons.append("spoofed_signals_not_eligible")
        leakage = artifact.get("leakage_check") or {}
        if leakage.get("leakage_detected"):
            row_reasons.append("future_data_leakage")
        coverage = artifact.get("coverage") or {}
        if not coverage.get("sufficient"):
            row_reasons.append("insufficient_coverage")
        sample = artifact.get("sample_sufficiency") or {}
        if not sample.get("sufficient"):
            row_reasons.append("insufficient_sample")
        if not (artifact.get("policy_outcome") or {}).get("approval_eligible"):
            row_reasons.extend((artifact.get("policy_outcome") or {}).get("reasons") or ["validation_evidence_invalid"])

        if not row_reasons and in_sample_ranges:
            sep = check_split_separation(in_sample_ranges, (row["start_time"], row["end_time"]))
            if not sep["disjoint"]:
                row_reasons.append(sep["reason"] or "split_overlap")

        if not row_reasons:
            return {
                "eligible": True,
                "backtest_id": row["id"],
                "data_hash": artifact.get("data_hash"),
                "version_config_hash": artifact.get("version_config_hash"),
                "code_revision": artifact.get("code_revision"),
                "validation_artifact": artifact,
            }

        rejection_reasons.extend(row_reasons)

    # Raise the most informative deterministic reason.
    priority = (
        "validation_version_mismatch",
        "split_overlap",
        "future_data_leakage",
        "spoofed_signals_not_eligible",
        "external_fixture_not_eligible",
        "unverified_data",
        "insufficient_coverage",
        "insufficient_sample",
        "validation_evidence_invalid",
    )
    for code in priority:
        if code in rejection_reasons:
            raise LabError(code)
    raise LabError("validation_evidence_invalid")
