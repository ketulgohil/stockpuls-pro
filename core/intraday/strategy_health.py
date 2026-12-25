"""Operational Strategy Health Monitor (research/status layer, never auto-optimizes).

Tracks each ``(strategy_id, strategy_version)`` independently with explicit
insufficient-sample detection, stale-data separation from trading losses,
deterministic alert deduplication, and optional operator-configured safety pause
of NEW entries (never blocking risk-reducing exits).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

HEALTH_STATUSES = ("OBSERVING", "HEALTHY", "WARNING", "PAUSED", "INSUFFICIENT_DATA")


@dataclass(frozen=True)
class HealthThresholds:
    """Versioned operator-approved alert thresholds (illustrative defaults)."""

    version: str = "health_v1"
    min_sample_size: int = 10
    max_drawdown_pct: float = 8.0
    max_fee_drag_ratio: float = 0.35
    min_net_expectancy: float = 0.0
    max_stale_data_incidents: int = 3
    auto_pause_new_entries: bool = False


def evaluate_strategy_health(
    *,
    strategy_id: str,
    strategy_version: Any,
    trades: Sequence[Dict[str, Any]],
    decisions: Optional[Sequence[Dict[str, Any]]] = None,
    thresholds: Optional[HealthThresholds] = None,
    initial_capital: float = 50_000.0,
    manually_paused: bool = False,
    seen_alert_keys: Optional[Set[Tuple[str, str, str, str]]] = None,
    window_label: str = "rolling",
) -> Dict[str, Any]:
    """Evaluate operational health for a single ``(strategy_id, strategy_version)``."""
    cfg = thresholds or HealthThresholds()
    ver_str = str(strategy_version) if strategy_version is not None else "unknown"
    scoped_trades = [
        t for t in trades
        if str(t.get("strategy") or "") == strategy_id
        and (strategy_version is None or str(t.get("strategy_version") or "unknown") == ver_str)
    ]
    scoped_decisions = [
        d for d in (decisions or [])
        if str(d.get("strategy") or "") == strategy_id
        and (strategy_version is None or str(d.get("strategy_version") or "unknown") == ver_str)
    ]

    sample_size = len(scoped_trades)
    net_pnls = [float(t.get("net_pnl") if t.get("net_pnl") is not None else (t.get("realized_pnl") or 0.0)) for t in scoped_trades]
    gross_pnls = [float(t.get("gross_pnl") if t.get("gross_pnl") is not None else p) for t, p in zip(scoped_trades, net_pnls)]
    fees_list = [float(t.get("fees") or 0.0) for t in scoped_trades]

    total_net_pnl = sum(net_pnls)
    total_gross_pnl = sum(gross_pnls)
    total_fees = sum(fees_list)
    net_expectancy = (total_net_pnl / sample_size) if sample_size > 0 else None
    fee_drag_ratio = (total_fees / abs(total_gross_pnl)) if total_gross_pnl > 0 else None

    # Compute drawdown over trade sequence relative to starting capital
    equity = float(initial_capital)
    peak = equity
    max_dd_pct = 0.0
    for pnl in net_pnls:
        equity += pnl
        if equity > peak:
            peak = equity
        if peak > 0:
            dd_pct = ((peak - equity) / peak) * 100.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct

    # Decision telemetry (separate stale-data incidents from trading losses)
    rejection_mix: Dict[str, int] = {}
    fills_count = 0
    stale_incidents = 0
    for d in scoped_decisions:
        reason = d.get("rejection_reason")
        if reason:
            r_str = str(reason)
            rejection_mix[r_str] = rejection_mix.get(r_str, 0) + 1
            if "stale" in r_str.lower() or "no_fresh_quotes" in r_str.lower():
                stale_incidents += 1
        elif d.get("approved_quantity") and int(d["approved_quantity"]) > 0:
            fills_count += 1
    total_signals = len(scoped_decisions)
    conversion_rate = round(fills_count / total_signals, 4) if total_signals > 0 else None

    reasons: List[str] = []
    if stale_incidents >= cfg.max_stale_data_incidents:
        reasons.append("stale_data_incidents")

    if manually_paused:
        status = "PAUSED"
        reasons.append("operator_paused")
    elif sample_size < cfg.min_sample_size:
        status = "INSUFFICIENT_DATA" if sample_size == 0 else "OBSERVING"
        reasons.append("insufficient_sample")
    else:
        if max_dd_pct >= cfg.max_drawdown_pct:
            reasons.append("drawdown_breach")
        if net_expectancy is not None and net_expectancy < cfg.min_net_expectancy:
            reasons.append("negative_net_expectancy")
        if fee_drag_ratio is not None and fee_drag_ratio >= cfg.max_fee_drag_ratio:
            reasons.append("high_fee_drag")
        status = "WARNING" if reasons else "HEALTHY"

    pause_new_entries = manually_paused or (cfg.auto_pause_new_entries and status == "WARNING" and any(
        r in {"drawdown_breach", "negative_net_expectancy"} for r in reasons
    ))
    if pause_new_entries and status != "PAUSED":
        status = "PAUSED"

    # Deduplicate alerts per (strategy_id, version, reason, window)
    seen = seen_alert_keys if seen_alert_keys is not None else set()
    new_alerts: List[Dict[str, Any]] = []
    for reason in reasons:
        if reason in {"insufficient_sample"}:
            continue
        key = (strategy_id, ver_str, reason, window_label)
        if key not in seen:
            seen.add(key)
            new_alerts.append({
                "strategy_id": strategy_id,
                "strategy_version": ver_str,
                "reason": reason,
                "window": window_label,
                "severity": "warning" if status == "WARNING" else "critical" if pause_new_entries else "info",
            })

    return {
        "strategy_id": strategy_id,
        "strategy_version": ver_str,
        "status": status,
        "label_note": "Operational research status, not an investment rating",
        "threshold_version": cfg.version,
        "sample_size": sample_size,
        "min_sample_size": cfg.min_sample_size,
        "total_net_pnl": round(total_net_pnl, 2),
        "total_fees": round(total_fees, 2),
        "net_expectancy": round(net_expectancy, 2) if net_expectancy is not None else None,
        "max_drawdown_pct": round(max_dd_pct, 2),
        "fee_drag_ratio": round(fee_drag_ratio, 4) if fee_drag_ratio is not None else None,
        "signal_to_fill_conversion": conversion_rate,
        "rejection_mix": rejection_mix,
        "stale_data_incidents": stale_incidents,
        "pause_new_entries": pause_new_entries,
        "exits_allowed": True,  # Safety pauses NEVER block valid risk-reducing exits.
        "auto_approved": False,
        "reasons": reasons,
        "new_alerts": new_alerts,
    }
