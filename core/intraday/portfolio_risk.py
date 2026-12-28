"""Read-only Portfolio Risk Intelligence snapshot per paper account.

Does not replace ``core.intraday.risk_engine`` enforcement or merge independent
accounts. Explicitly flags missing marks, unknown sectors, and insufficient
correlation observations. Planned stop risk is explicitly labelled as NOT a
guaranteed maximum loss (gaps/slippage may exceed planned stop distance).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence


def compute_portfolio_risk_summary(
    *,
    account_id: str,
    cash: float,
    initial_capital: float,
    positions: Sequence[Dict[str, Any]],
    risk_config: Optional[Dict[str, Any]] = None,
    sector_map: Optional[Mapping[str, str]] = None,
    high_water_equity: Optional[float] = None,
    high_water_equity_persisted: Optional[bool] = None,
    high_water_equity_legacy_initialized: Optional[bool] = None,
    equity_high_water_mark_at: Optional[str] = None,
    as_of: Optional[str] = None,
    mark_freshness_seconds: Optional[float] = None,
    correlation_returns: Optional[Mapping[str, Sequence[Any]]] = None,
    correlation_min_observations: int = 10,
    now: Optional[Any] = None,
) -> Dict[str, Any]:
    """Compute a reconciled read-only risk snapshot for a single paper account."""
    cfg = risk_config or {}
    sectors = sector_map or {}
    open_positions = [p for p in positions if str(p.get("status") or "OPEN").upper() == "OPEN"]

    instrument_exposure: Dict[str, float] = {}
    sector_exposure: Dict[str, float] = {}
    gross_exposure = 0.0
    net_exposure = 0.0
    planned_stop_risk = 0.0
    missing_marks: List[str] = []
    missing_stops: List[str] = []
    unknown_sector_symbols: List[str] = []
    stale_marks: List[str] = []
    invalid_mark_symbols: List[str] = []
    missing_timestamp_symbols: List[str] = []
    future_mark_symbols: List[str] = []
    mark_quality_reasons: List[str] = []
    mark_timestamp_keys = (
        "mark_timestamp",
        "current_price_timestamp",
        "quote_timestamp",
        "timestamp",
    )
    reference_now = _coerce_datetime(now)
    freshness_valid = (
        mark_freshness_seconds is None or _finite_positive(mark_freshness_seconds)
    )
    now_valid = mark_freshness_seconds is None or reference_now is not None
    if not freshness_valid:
        mark_quality_reasons.append("invalid_mark_freshness_seconds")
    if not now_valid:
        mark_quality_reasons.append("invalid_now")

    for pos in open_positions:
        sym = str(pos.get("symbol") or "UNKNOWN").upper()
        qty = float(pos.get("quantity") or 0.0)
        mark = pos.get("current_price")
        entry = float(pos.get("entry_price") or 0.0)
        mark_available = mark is not None and _finite_positive(mark)
        if mark is not None and not mark_available:
            invalid_mark_symbols.append(sym)
        mark_timestamp = next((pos.get(key) for key in mark_timestamp_keys if pos.get(key) is not None), None)
        if mark_available and mark_freshness_seconds is not None and (
            not freshness_valid or not now_valid
        ):
            mark_available = False
        elif mark_available and mark_freshness_seconds is not None:
            mark_time = _coerce_datetime(mark_timestamp)
            if mark_time is None:
                missing_timestamp_symbols.append(sym)
                mark_available = False
            elif mark_time > reference_now:
                future_mark_symbols.append(sym)
                mark_available = False
            elif (
                (reference_now - mark_time).total_seconds()
                > float(mark_freshness_seconds)
            ):
                stale_marks.append(sym)
                mark_available = False
        if not mark_available:
            missing_marks.append(sym)
            mark_price = entry
        else:
            mark_price = float(mark)

        direction = str(pos.get("direction") or "LONG").upper()
        notional = abs(qty * mark_price)
        signed = notional if direction != "SHORT" else -notional
        gross_exposure += notional
        net_exposure += signed
        instrument_exposure[sym] = round(instrument_exposure.get(sym, 0.0) + notional, 2)

        sec = sectors.get(sym)
        if not sec:
            sec = "UNKNOWN"
            if sym not in unknown_sector_symbols:
                unknown_sector_symbols.append(sym)
        sector_exposure[sec] = round(sector_exposure.get(sec, 0.0) + notional, 2)

        stop = pos.get("stop_loss")
        if stop is not None and math.isfinite(float(stop)) and float(stop) > 0:
            dist = abs(entry - float(stop))
            planned_stop_risk += dist * abs(qty)
        else:
            missing_stops.append(sym)

    free_cash = float(cash)
    total_equity = free_cash + net_exposure
    hwm = float(high_water_equity) if high_water_equity is not None else max(float(initial_capital), total_equity)
    drawdown_amt = max(0.0, hwm - total_equity)
    drawdown_pct = (drawdown_amt / hwm * 100.0) if hwm > 0 else 0.0

    utilization_pct = (gross_exposure / total_equity * 100.0) if total_equity > 0 else 0.0
    max_util_pct = float(cfg.get("max_capital_utilization_pct", 80.0))
    max_inst_pct = float(cfg.get("max_exposure_per_instrument_pct", 15.0))
    max_dd_pct = float(cfg.get("max_total_drawdown_pct", 10.0))

    breaches: List[str] = []
    if utilization_pct > max_util_pct:
        breaches.append("max_capital_utilization_exceeded")
    if drawdown_pct > max_dd_pct:
        breaches.append("max_total_drawdown_exceeded")
    for sym, exp_val in instrument_exposure.items():
        if total_equity > 0 and (exp_val / total_equity * 100.0) > max_inst_pct:
            breaches.append(f"instrument_exposure_exceeded:{sym}")

    mark_quality = _mark_data_quality(
        missing_marks,
        stale_marks,
        missing_timestamp_symbols,
        future_mark_symbols,
        mark_quality_reasons,
        invalid_mark_symbols,
    )
    sector_quality = {
        "status": "available" if not unknown_sector_symbols else "unavailable",
        "unknown_symbols": sorted(set(unknown_sector_symbols)),
    }
    correlation = _correlation_summary(correlation_returns, correlation_min_observations)

    return {
        "account_id": account_id,
        "as_of": as_of,
        "free_cash": round(free_cash, 2),
        "total_equity": round(total_equity, 2),
        "gross_exposure": round(gross_exposure, 2),
        "net_exposure": round(net_exposure, 2),
        "utilization_pct": round(utilization_pct, 2),
        "open_positions_count": len(open_positions),
        "planned_stop_risk": round(planned_stop_risk, 2),
        "planned_stop_note": "Planned stop distance is NOT guaranteed maximum loss; gaps/slippage can exceed it.",
        "high_water_equity": round(hwm, 2),
        "high_water_equity_persisted": bool(high_water_equity_persisted),
        "high_water_equity_legacy_initialized": bool(high_water_equity_legacy_initialized),
        "equity_high_water_mark_at": equity_high_water_mark_at,
        "drawdown_amount": round(drawdown_amt, 2),
        "drawdown_pct": round(drawdown_pct, 2),
        "instrument_exposure": instrument_exposure,
        "sector_exposure": sector_exposure,
        "missing_marks": sorted(set(missing_marks)),
        "missing_stops": sorted(set(missing_stops)),
        "unknown_sector_symbols": sorted(set(unknown_sector_symbols)),
        "stale_marks": sorted(set(stale_marks)),
        "mark_data_quality": mark_quality,
        "sector_data_quality": sector_quality,
        "correlation": correlation,
        "portfolio_data_quality": _quality_status(
            mark_quality, sector_quality, correlation
        ),
        "limits": {
            "max_capital_utilization_pct": max_util_pct,
            "max_exposure_per_instrument_pct": max_inst_pct,
            "max_total_drawdown_pct": max_dd_pct,
        },
        "limit_breaches": breaches,
    }


def _finite_positive(value: Any) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and number > 0


def _coerce_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def normalize_quote_timestamp(value: Any) -> Optional[str]:
    """Normalize provider epoch/ISO timestamps for all risk calculation paths."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numeric = float(value)
            if not math.isfinite(numeric):
                return None
            seconds = numeric / 1000.0 if abs(numeric) >= 100_000_000_000 else numeric
            parsed = datetime.fromtimestamp(seconds, timezone.utc)
        else:
            raw = str(value).strip()
            if not raw:
                return None
            try:
                numeric = float(raw)
            except ValueError:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            else:
                if not math.isfinite(numeric):
                    return None
                seconds = numeric / 1000.0 if abs(numeric) >= 100_000_000_000 else numeric
                parsed = datetime.fromtimestamp(seconds, timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def _mark_data_quality(
    missing_marks: Sequence[str],
    stale_marks: Sequence[str],
    missing_timestamp_symbols: Sequence[str],
    future_mark_symbols: Sequence[str],
    reasons: Sequence[str],
    invalid_symbols: Sequence[str],
) -> Dict[str, Any]:
    unavailable = sorted(set(missing_marks))
    invalid = sorted(set(invalid_symbols))
    quality_reasons = set(reasons)
    if invalid:
        quality_reasons.add("invalid_current_price")
    return {
        "status": "available" if not unavailable and not reasons else "unavailable",
        "missing_symbols": unavailable,
        "invalid_symbols": invalid,
        "stale_symbols": sorted(set(stale_marks)),
        "missing_timestamp_symbols": sorted(set(missing_timestamp_symbols)),
        "future_symbols": sorted(set(future_mark_symbols)),
        "reasons": sorted(quality_reasons),
    }


def _correlation_summary(
    returns_by_symbol: Optional[Mapping[str, Sequence[Any]]],
    min_observations: int,
) -> Dict[str, Any]:
    if min_observations <= 0:
        return {
            "status": "unavailable",
            "reason": "invalid_min_observations",
            "pairs": [],
            "min_observations": min_observations,
        }
    if not returns_by_symbol:
        return {
            "status": "unavailable",
            "reason": "no_returns",
            "pairs": [],
            "min_observations": min_observations,
        }
    raw_counts = {
        str(symbol): len(series) for symbol, series in returns_by_symbol.items()
    }
    input_issue = _correlation_input_issue(returns_by_symbol)
    pairs = (
        []
        if input_issue
        else compute_pairwise_correlations(returns_by_symbol, min_observations)
    )
    return {
        "status": "available" if pairs else "unavailable",
        "reason": (
            None
            if pairs
            else input_issue or "insufficient_or_unsynchronized_observations"
        ),
        "pairs": pairs,
        "observation_count": sum(
            pair["observation_count"] for pair in pairs
        ),
        "raw_observation_counts": raw_counts,
        "min_observations": min_observations,
    }


def _quality_status(
    mark_quality: Mapping[str, Any],
    sector_quality: Mapping[str, Any],
    correlation: Mapping[str, Any],
) -> Dict[str, Any]:
    degraded = any(
        section.get("status") != "available"
        for section in (mark_quality, sector_quality, correlation)
    )
    return {"status": "degraded" if degraded else "available"}


def compute_pairwise_correlations(
    returns_by_symbol: Mapping[str, Sequence[Any]],
    min_observations: int = 10,
) -> List[Dict[str, Any]]:
    """Return deterministic pairwise correlations for synchronized observations."""
    if min_observations <= 0:
        raise ValueError("min_observations must be positive")
    if any(not isinstance(symbol, str) for symbol in returns_by_symbol):
        return []
    symbols = sorted(returns_by_symbol)
    records: List[Dict[str, Any]] = []
    for index, symbol_a in enumerate(symbols):
        for symbol_b in symbols[index + 1:]:
            series_a = returns_by_symbol[symbol_a]
            series_b = returns_by_symbol[symbol_b]
            synchronized = _synchronize_returns(series_a, series_b)
            if synchronized is None:
                continue
            values_a, values_b = synchronized
            if len(values_a) < min_observations:
                continue
            correlation = compute_pairwise_correlation(
                values_a, values_b, min_observations=min_observations
            )
            if correlation is None:
                continue
            records.append(
                {
                    "symbols": [symbol_a, symbol_b],
                    "correlation": correlation,
                    "observation_count": len(values_a),
                }
            )
    return records


def _synchronize_returns(
    series_a: Sequence[Any], series_b: Sequence[Any]
) -> Optional[tuple[List[float], List[float]]]:
    """Normalize raw equal-length series or intersect timestamped observations."""
    if not series_a or not series_b:
        return None
    timestamped = all(isinstance(item, Mapping) for item in series_a) and all(
        isinstance(item, Mapping) for item in series_b
    )
    if timestamped:
        for series in (series_a, series_b):
            timestamps = [
                item.get("timestamp") or item.get("at") or item.get("time")
                for item in series
            ]
            if len(set(map(str, timestamps))) != len(timestamps):
                return None

        def indexed(series: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
            result: Dict[str, Any] = {}
            for item in series:
                timestamp = item.get("timestamp") or item.get("at") or item.get("time")
                value = item.get("return", item.get("value"))
                if timestamp is not None and value is not None:
                    result[str(timestamp)] = value
            return result

        left, right = indexed(series_a), indexed(series_b)
        keys = sorted(set(left) & set(right))
        if len(keys) != len(left) or len(keys) != len(right):
            return None
        try:
            values = (
                [float(left[key]) for key in keys],
                [float(right[key]) for key in keys],
            )
        except (TypeError, ValueError):
            return None
        if any(not math.isfinite(value) for series in values for value in series):
            return None
        return values
    if len(series_a) != len(series_b):
        return None
    try:
        values = (
            [float(value) for value in series_a],
            [float(value) for value in series_b],
        )
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(value) for series in values for value in series):
        return None
    return values


def _correlation_input_issue(
    returns_by_symbol: Mapping[str, Sequence[Any]],
) -> Optional[str]:
    if any(not isinstance(symbol, str) for symbol in returns_by_symbol):
        return "invalid_symbol_keys"
    timestamp_sets: Dict[str, set[str]] = {}
    for series in returns_by_symbol.values():
        has_mappings = any(isinstance(item, Mapping) for item in series)
        if not has_mappings:
            values = series
        elif not all(isinstance(item, Mapping) for item in series):
            return "invalid_timestamped_observations"
        else:
            timestamps = [
                item.get("timestamp") or item.get("at") or item.get("time")
                for item in series
            ]
            if any(
                timestamp is None
                or item.get("return", item.get("value")) is None
                for item, timestamp in zip(series, timestamps)
            ):
                return "invalid_timestamped_observations"
            if len(set(map(str, timestamps))) != len(timestamps):
                return "duplicate_timestamps"
            timestamp_sets[str(len(timestamp_sets))] = set(map(str, timestamps))
            values = [
                item.get("return", item.get("value")) for item in series
            ]
        try:
            if any(not math.isfinite(float(value)) for value in values):
                return "invalid_return_values"
        except (TypeError, ValueError):
            return "invalid_return_values"
    if timestamp_sets and len(timestamp_sets) != len(returns_by_symbol):
        return "invalid_timestamped_observations"
    if timestamp_sets and len({frozenset(values) for values in timestamp_sets.values()}) > 1:
        return "unsynchronized_observations"
    raw_lengths = [
        len(series)
        for series in returns_by_symbol.values()
        if not any(isinstance(item, Mapping) for item in series)
    ]
    if raw_lengths and len(set(raw_lengths)) > 1:
        return "unsynchronized_observations"
    return None


def compute_pairwise_correlation(
    series_a: Sequence[float],
    series_b: Sequence[float],
    *,
    min_observations: int = 10,
) -> Optional[float]:
    """Pearson correlation over synchronized return series; ``None`` if undefined."""
    if min_observations <= 0:
        raise ValueError("min_observations must be positive")
    if len(series_a) != len(series_b) or len(series_a) < min_observations:
        return None
    try:
        if any(
            not math.isfinite(float(value))
            for series in (series_a, series_b)
            for value in series
        ):
            return None
    except (TypeError, ValueError):
        return None
    pairs = [
        (float(a), float(b))
        for a, b in zip(series_a, series_b)
    ]
    if len(pairs) < min_observations:
        return None
    n = len(pairs)
    mean_a = sum(a for a, _ in pairs) / n
    mean_b = sum(b for _, b in pairs) / n
    cov = sum((a - mean_a) * (b - mean_b) for a, b in pairs)
    var_a = sum((a - mean_a) ** 2 for a, _ in pairs)
    var_b = sum((b - mean_b) ** 2 for _, b in pairs)
    denom = math.sqrt(var_a * var_b)
    if denom <= 0:
        return None
    return round(cov / denom, 4)
