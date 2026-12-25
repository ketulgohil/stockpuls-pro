"""NSE Market Breadth and Sector Rotation calculation engine (read-only evidence).

Guarantees:
- Stale or missing symbols are counted as ``unknown`` and excluded from
  advance/decline/unchanged and moving-average denominators.
- ``advance_decline_ratio`` is ``None`` when ``declines == 0`` (undefined).
- Sector relative strength compares benchmark-aligned returns, suppressing
  rankings when comparable coverage is insufficient.
- Generates NO trading orders and NEVER bypasses strategy approval.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence


def compute_market_breadth(
    snapshots: Sequence[Dict[str, Any]],
    *,
    universe_version: str = "current_snapshot",
    point_in_time_membership: bool = False,
    expected_as_of: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute Advance/Decline counts, A/D ratio, and % above MA from aligned snapshots."""
    advances = 0
    declines = 0
    unchanged = 0
    unknown = 0
    above_ma_count = 0
    ma_valid_count = 0
    latest_ts: Optional[str] = None

    for row in snapshots:
        if not isinstance(row, dict):
            unknown += 1
            continue
        ts = row.get("as_of")
        if expected_as_of and ts and str(ts) != str(expected_as_of):
            unknown += 1
            continue
        if ts and (latest_ts is None or str(ts) > latest_ts):
            latest_ts = str(ts)

        ret = row.get("return_pct")
        if ret is None or not math.isfinite(float(ret)):
            unknown += 1
            continue
        r = float(ret)
        if r > 0:
            advances += 1
        elif r < 0:
            declines += 1
        else:
            unchanged += 1

        close = row.get("close")
        ma = row.get("ma")
        if close is not None and ma is not None:
            c_f, m_f = float(close), float(ma)
            if math.isfinite(c_f) and math.isfinite(m_f) and m_f > 0:
                ma_valid_count += 1
                if c_f > m_f:
                    above_ma_count += 1

    valid_count = advances + declines + unchanged
    total_universe = valid_count + unknown
    coverage_ratio = round(valid_count / total_universe, 4) if total_universe > 0 else 0.0
    ad_ratio = round(advances / declines, 4) if declines > 0 else None
    pct_above_ma = round((above_ma_count / ma_valid_count) * 100.0, 2) if ma_valid_count > 0 else None

    return {
        "universe_version": universe_version,
        "point_in_time_membership": bool(point_in_time_membership),
        "survivorship_bias_warning": (
            None
            if point_in_time_membership
            else "Uses current universe membership; historical comparisons may exhibit survivorship bias."
        ),
        "as_of": expected_as_of or latest_ts,
        "total_universe": total_universe,
        "valid_count": valid_count,
        "unknown_count": unknown,
        "coverage_ratio": coverage_ratio,
        "advances": advances,
        "declines": declines,
        "unchanged": unchanged,
        "advance_decline_ratio": ad_ratio,
        "pct_above_ma": pct_above_ma,
        "ma_sample_count": ma_valid_count,
    }


def compute_sector_rotation(
    sector_returns: Mapping[str, Optional[float]],
    *,
    benchmark_return_pct: Optional[float],
    min_comparable_sectors: int = 2,
) -> Dict[str, Any]:
    """Rank sectors by benchmark-relative strength; suppresses rank when data is missing."""
    if benchmark_return_pct is None or not math.isfinite(float(benchmark_return_pct)):
        return {
            "benchmark_return_pct": None,
            "ranking_available": False,
            "reason": "benchmark_missing",
            "sectors": [],
        }
    bench = float(benchmark_return_pct)
    rows: List[Dict[str, Any]] = []
    missing_sectors: List[str] = []

    for sector, ret in sorted(sector_returns.items()):
        if ret is None or not math.isfinite(float(ret)):
            missing_sectors.append(sector)
            continue
        r = float(ret)
        rows.append({
            "sector": sector,
            "return_pct": round(r, 4),
            "relative_strength_pct": round(r - bench, 4),
        })

    if len(rows) < min_comparable_sectors:
        return {
            "benchmark_return_pct": round(bench, 4),
            "ranking_available": False,
            "reason": "insufficient_sector_coverage",
            "missing_sectors": missing_sectors,
            "sectors": rows,
        }

    # Deterministic sort: highest relative strength first, alphabetical tie-breaker.
    rows.sort(key=lambda item: (-item["relative_strength_pct"], item["sector"]))
    for idx, item in enumerate(rows, start=1):
        item["rank"] = idx

    return {
        "benchmark_return_pct": round(bench, 4),
        "ranking_available": True,
        "missing_sectors": missing_sectors,
        "sectors": rows,
    }
