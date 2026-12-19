"""Reconcile worker-completed bars against provider history.

The plan requires detecting gaps, backfilling later, and recording corrections
without rewriting original decisions. This module compares our completed bars
for one session date with provider candles and returns a report that is
persisted by ``ExperimentStore``; it never mutates prior decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as date_type
from typing import Any, Dict, List, Optional

from .bars import BarAggregator
from .upstox_adapter import clean_symbol, parse_candle_timestamp

PRICE_FIELDS = ("open", "high", "low", "close")


@dataclass
class BarFieldDiff:
    symbol: str
    bar_start: str
    field: str
    ours: float
    provider: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "bar_start": self.bar_start,
            "field": self.field,
            "ours": self.ours,
            "provider": self.provider,
        }


@dataclass
class ReconcileReport:
    session_date: str
    checked_bars: int = 0
    mismatches: List[BarFieldDiff] = field(default_factory=list)
    missing_from_ours: List[str] = field(default_factory=list)
    extra_in_ours: List[str] = field(default_factory=list)
    symbols: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.mismatches or self.missing_from_ours or self.extra_in_ours)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_date": self.session_date,
            "ok": self.ok,
            "checked_bars": self.checked_bars,
            "mismatches": [m.to_dict() for m in self.mismatches],
            "missing_from_ours": list(self.missing_from_ours),
            "extra_in_ours": list(self.extra_in_ours),
            "symbols": list(self.symbols),
        }


def _parse_provider_candle(candle: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(candle, dict):
        return None
    start = parse_candle_timestamp(candle.get("timestamp"))
    if start is None:
        return None
    try:
        return {
            "start": start.replace(second=0, microsecond=0),
            "open": float(candle["open"]),
            "high": float(candle["high"]),
            "low": float(candle["low"]),
            "close": float(candle["close"]),
            "volume": float(candle.get("volume", 0) or 0),
        }
    except (KeyError, TypeError, ValueError):
        return None


def reconcile_session(
    aggregator: BarAggregator,
    provider_candles: Dict[str, List[Dict[str, Any]]],
    session_date: Optional[date_type] = None,
    *,
    price_tolerance: float = 0.0,
    volume_tolerance: float = 0.0,
) -> ReconcileReport:
    """Compare one session's completed bars with provider candles."""
    report = ReconcileReport(
        session_date=session_date.isoformat() if session_date else "",
        symbols=sorted({clean_symbol(s) for s in provider_candles}),
    )
    for raw_symbol, candles in provider_candles.items():
        symbol = clean_symbol(raw_symbol)
        provider: Dict[str, Dict[str, Any]] = {}
        for candle in candles or []:
            parsed = _parse_provider_candle(candle)
            if parsed is None:
                continue
            if session_date is not None and parsed["start"].date() != session_date:
                continue
            provider[parsed["start"].isoformat()] = parsed

        ours = {
            bar.start.isoformat(): bar
            for bar in aggregator.completed_bars(symbol)
            if bar.is_complete and (session_date is None or bar.start.date() == session_date)
        }
        if session_date is not None and not report.session_date:
            report.session_date = session_date.isoformat()

        for start_key in sorted(set(provider) - set(ours)):
            report.missing_from_ours.append("%s %s" % (symbol, start_key))
        for start_key in sorted(set(ours) - set(provider)):
            report.extra_in_ours.append("%s %s" % (symbol, start_key))

        for start_key in sorted(set(provider) & set(ours)):
            report.checked_bars += 1
            p = provider[start_key]
            bar = ours[start_key]
            for field_name in PRICE_FIELDS:
                ours_val = float(getattr(bar, field_name))
                provider_val = float(p[field_name])
                if abs(ours_val - provider_val) > price_tolerance:
                    report.mismatches.append(
                        BarFieldDiff(symbol, start_key, field_name, ours_val, provider_val)
                    )
            if abs(float(bar.volume) - p["volume"]) > volume_tolerance:
                report.mismatches.append(
                    BarFieldDiff(symbol, start_key, "volume", float(bar.volume), p["volume"])
                )
    return report
