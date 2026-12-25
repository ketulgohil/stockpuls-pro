"""Indicator registry, immutable versions, chart overlays, and signal comparison for Phase 4.

Pure Python (no numpy/pandas/network imports) so it imports cleanly under `python -S`
and remains completely isolated from production trading stores.

All AGP123R logic in this module is explicitly labelled ``approximate`` and keeps
paper execution disabled until source revision, market/timeframe, creator rules,
and market data coverage open questions are resolved.
"""

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from .eligibility import evaluate_indicator_eligibility
from .media import LabError

FIDELITIES = ("exact", "approximate", "modified")
STATUSES = ("draft", "verified", "deprecated")
DIRECTIONS = ("bullish", "bearish")
SIGNAL_ORIGINS = ("computed", "reference")
ATR_SMOOTHINGS = ("wilder", "sma")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

AGP123R_SLUG = "agp123r"
AGP123R_SOURCE_URL = "https://www.tradingview.com/script/W9OHw6fk-1-2-3-Reversal-Map-AGPro-Series/"
AGP123R_LICENSE_NOTE = (
    "TradingView open-source publication (MPL 2.0 default); July reel v2.0 vs "
    "August v2.1 revision unverified. Independent approximate reconstruction only."
)

# Eight reviewed final inputs from docs/strategy-lab/INDICATOR_RESEARCH.md plus
# additional visual/v2.1 observations from research/indicator-replication.md.
AGP123R_OBSERVED_PARAMS: Dict[str, Any] = {
    "pivot_left_bars": 2,
    "pivot_right_bars": 2,
    "atr_length": 14,
    "min_p1_p2_leg_atr": 0.65,
    "min_p3_hold_atr": 0.20,
    "min_p3_retracement": 0.10,
    "max_p3_retracement": 0.90,
    "max_structure_age": 160,
    "break_buffer_atr": 0.05,
    "retest_pocket_width_atr": 0.30,
    "invalidation_buffer_atr": 0.15,
    "retest_window_bars": 40,
    "projection_bars": 55,
    "atr_smoothing": "wilder",
}

AGP123R_OPEN_QUESTIONS: List[Dict[str, str]] = [
    {
        "id": "source_revision_unverified",
        "summary": (
            "July 25 reel shows Break Proof consistent with v2.0; public August 10 v2.1 "
            "changed pivot/break/retest/invalidation updates to confirmed bars. Pin July "
            "revision and confirm license obligations before claiming exact parity."
        ),
    },
    {
        "id": "market_timeframe_unresolved",
        "summary": (
            "Overlay says 'Gold indicator' while chart shows Bitstamp BTC/USD. Active "
            "chart interval, venue, and session remain unconfirmed."
        ),
    },
    {
        "id": "creator_rules_unverified",
        "summary": (
            "Human listening review pending. Caption defers target to comments; break vs "
            "held-retest entry, stop, target, expiry, and allowed directions are unverified."
        ),
    },
    {
        "id": "data_coverage_blocked",
        "summary": (
            "No Bitstamp BTC/USD feed or verified spot gold candles are available in the "
            "repository. Confirm market and obtain authorized closed OHLCV bars."
        ),
    },
]

AGP123R_OVERLAY_SCHEMA: Dict[str, Any] = {
    "layers": [
        {"id": "pivots", "kind": "markers", "label": "Confirmed Pivots (P1/P2/P3)"},
        {"id": "structure_levels", "kind": "levels", "label": "P1 Invalidation / P2 Break Levels"},
        {"id": "retest_pocket", "kind": "zones", "label": "Retest Pocket Zone"},
        {"id": "signals", "kind": "markers", "label": "Break & Retest Signals"},
        {"id": "invalidations", "kind": "markers", "label": "Invalidated Structures"},
    ],
    "distinguishes_plot_vs_confirm_time": True,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise LabError("invalid_input")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LabError("invalid_input") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_slug(slug: Any) -> str:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise LabError("invalid_slug")
    return slug


def _validate_fidelity(fidelity: Any) -> str:
    if fidelity not in FIDELITIES:
        raise LabError("invalid_fidelity")
    return fidelity


def _validate_status(status: Any) -> str:
    if status not in STATUSES:
        raise LabError("invalid_status")
    return status


def _validate_non_empty_str(value: Any, field: str = "invalid_input") -> str:
    if not isinstance(value, str) or not value.strip():
        raise LabError(field)
    return value.strip()


def _validate_bars(bars: Any) -> List[Dict[str, Any]]:
    if not isinstance(bars, list) or not bars:
        raise LabError("invalid_bars")
    cleaned: List[Dict[str, Any]] = []
    prev_dt: Optional[datetime] = None
    for bar in bars:
        if not isinstance(bar, dict):
            raise LabError("invalid_bars")
        try:
            bar_time = bar["time"]
            dt = _parse_iso(bar_time)
            o = float(bar["open"])
            h = float(bar["high"])
            low = float(bar["low"])
            c = float(bar["close"])
            v = float(bar.get("volume", 0.0))
        except (KeyError, TypeError, ValueError, LabError) as exc:
            raise LabError("invalid_bars") from exc
        if h < low or h < o or h < c or low > o or low > c:
            raise LabError("invalid_bars")
        if prev_dt is not None and dt <= prev_dt:
            raise LabError("invalid_bars")
        prev_dt = dt
        cleaned.append({
            "time": dt.isoformat(),
            "dt": dt,
            "open": o,
            "high": h,
            "low": low,
            "close": c,
            "volume": v,
        })
    return cleaned


def _decode_indicator(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    return dict(row)


def _decode_version(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    for key in ("parameters", "formula_spec", "open_questions", "evidence_refs", "overlay_schema"):
        item[key] = json.loads(item[key]) if isinstance(item[key], str) else item[key]
    elig = evaluate_indicator_eligibility(item)
    item["paper_execution_allowed"] = elig["paper_execution_allowed"]
    item["shadow_eligible"] = elig["shadow_eligible"]
    item["research_verified"] = elig["research_verified"]
    item["eligibility_reasons"] = elig["reasons"]
    return item


def _decode_signal(row) -> Dict[str, Any]:
    if row is None:
        raise LabError("not_found")
    item = dict(row)
    item["metadata"] = json.loads(item["metadata"]) if isinstance(item["metadata"], str) else item["metadata"]
    return item


def _resolve_indicator_row(db, slug_or_id: str):
    row = db.execute(
        "SELECT * FROM custom_indicators WHERE slug=? OR id=?",
        (slug_or_id, slug_or_id),
    ).fetchone()
    if row is None:
        raise LabError("not_found")
    return row


def create_indicator(
    store,
    *,
    slug: str,
    name: str,
    fidelity: str = "approximate",
    status: str = "draft",
    source_url: Optional[str] = None,
    license_note: Optional[str] = None,
    market: Optional[str] = None,
    timeframe: Optional[str] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    slug = _validate_slug(slug)
    name = _validate_non_empty_str(name)
    fidelity = _validate_fidelity(fidelity)
    status = _validate_status(status)
    now = _now()
    indicator_id = uuid4().hex
    with store._transaction() as db:
        existing = db.execute(
            "SELECT id FROM custom_indicators WHERE slug=?",
            (slug,),
        ).fetchone()
        if existing:
            raise LabError("duplicate_indicator")
        db.execute(
            """INSERT INTO custom_indicators
               (id, slug, name, fidelity, status, source_url, license_note,
                market, timeframe, description, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                indicator_id, slug, name, fidelity, status, source_url,
                license_note, market, timeframe, description, now, now,
            ),
        )
        row = db.execute("SELECT * FROM custom_indicators WHERE id=?", (indicator_id,)).fetchone()
        return _decode_indicator(row)


def list_indicators(store) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        rows = db.execute(
            "SELECT * FROM custom_indicators ORDER BY created_at DESC, slug ASC"
        ).fetchall()
        return [_decode_indicator(row) for row in rows]


def get_indicator(store, slug_or_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = _resolve_indicator_row(db, slug_or_id)
        indicator = _decode_indicator(row)
        versions = db.execute(
            "SELECT * FROM indicator_versions WHERE indicator_id=? ORDER BY version ASC",
            (indicator["id"],),
        ).fetchall()
        indicator["versions"] = [_decode_version(v) for v in versions]
        return indicator


def update_indicator(
    store,
    slug_or_id: str,
    *,
    name: Optional[str] = None,
    fidelity: Optional[str] = None,
    status: Optional[str] = None,
    source_url: Optional[str] = None,
    license_note: Optional[str] = None,
    market: Optional[str] = None,
    timeframe: Optional[str] = None,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    updates: Dict[str, Any] = {}
    if name is not None:
        updates["name"] = _validate_non_empty_str(name)
    if fidelity is not None:
        updates["fidelity"] = _validate_fidelity(fidelity)
    if status is not None:
        updates["status"] = _validate_status(status)
    for key, val in (
        ("source_url", source_url),
        ("license_note", license_note),
        ("market", market),
        ("timeframe", timeframe),
        ("description", description),
    ):
        if val is not None:
            updates[key] = val
    if not updates:
        raise LabError("invalid_input")
    updates["updated_at"] = _now()
    with store._transaction() as db:
        row = _resolve_indicator_row(db, slug_or_id)
        if updates.get("status") == "verified" or updates.get("fidelity") == "exact":
            latest = db.execute(
                "SELECT open_questions FROM indicator_versions "
                "WHERE indicator_id=? ORDER BY version DESC LIMIT 1",
                (row["id"],),
            ).fetchone()
            if latest and json.loads(latest["open_questions"]):
                raise LabError("open_questions_unresolved")
        set_clause = ", ".join(f"{col}=?" for col in updates)
        db.execute(
            f"UPDATE custom_indicators SET {set_clause} WHERE id=?",
            (*updates.values(), row["id"]),
        )
        updated = db.execute("SELECT * FROM custom_indicators WHERE id=?", (row["id"],)).fetchone()
        return _decode_indicator(updated)


def create_version(
    store,
    slug_or_id: str,
    *,
    parameters: Dict[str, Any],
    formula_spec: Dict[str, Any],
    fidelity: str = "approximate",
    status: str = "draft",
    open_questions: Optional[List[Dict[str, str]]] = None,
    evidence_refs: Optional[List[str]] = None,
    overlay_schema: Optional[Dict[str, Any]] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    fidelity = _validate_fidelity(fidelity)
    status = _validate_status(status)
    if not isinstance(parameters, dict) or not isinstance(formula_spec, dict):
        raise LabError("invalid_input")
    questions = open_questions if open_questions is not None else []
    refs = evidence_refs if evidence_refs is not None else []
    schema = overlay_schema if overlay_schema is not None else AGP123R_OVERLAY_SCHEMA
    if not isinstance(questions, list) or not isinstance(refs, list) or not isinstance(schema, dict):
        raise LabError("invalid_input")
    if (status == "verified" or fidelity == "exact") and len(questions) > 0:
        raise LabError("open_questions_unresolved")

    now = _now()
    version_id = uuid4().hex
    with store._transaction() as db:
        indicator = _resolve_indicator_row(db, slug_or_id)
        next_ver = db.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM indicator_versions WHERE indicator_id=?",
            (indicator["id"],),
        ).fetchone()[0]
        db.execute(
            """INSERT INTO indicator_versions
               (id, indicator_id, version, fidelity, status, parameters, formula_spec,
                open_questions, evidence_refs, overlay_schema, notes, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                version_id, indicator["id"], next_ver, fidelity, status,
                json.dumps(parameters, sort_keys=True),
                json.dumps(formula_spec, sort_keys=True),
                json.dumps(questions),
                json.dumps(refs),
                json.dumps(schema, sort_keys=True),
                notes,
                now,
            ),
        )
        row = db.execute("SELECT * FROM indicator_versions WHERE id=?", (version_id,)).fetchone()
        return _decode_version(row)


def list_versions(store, slug_or_id: str) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        indicator = _resolve_indicator_row(db, slug_or_id)
        rows = db.execute(
            "SELECT * FROM indicator_versions WHERE indicator_id=? ORDER BY version ASC",
            (indicator["id"],),
        ).fetchall()
        return [_decode_version(row) for row in rows]


def get_version(store, version_id: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = db.execute("SELECT * FROM indicator_versions WHERE id=?", (version_id,)).fetchone()
        return _decode_version(row)


def seed_agp123r(store) -> Dict[str, Any]:
    """Idempotently register the AGP123R approximate research candidate."""
    with store._transaction() as db:
        existing = db.execute(
            "SELECT * FROM custom_indicators WHERE slug=?",
            (AGP123R_SLUG,),
        ).fetchone()
        if existing:
            version = db.execute(
                "SELECT * FROM indicator_versions WHERE indicator_id=? ORDER BY version ASC LIMIT 1",
                (existing["id"],),
            ).fetchone()
            return {
                "indicator": _decode_indicator(existing),
                "version": _decode_version(version) if version else None,
                "created": False,
            }

    indicator = create_indicator(
        store,
        slug=AGP123R_SLUG,
        name="AG Pro 1-2-3 Reversal Map (Approximate)",
        fidelity="approximate",
        status="draft",
        source_url=AGP123R_SOURCE_URL,
        license_note=AGP123R_LICENSE_NOTE,
        market=None,
        timeframe=None,
        description=(
            "Independent approximate reconstruction of the observed 1-2-3 Reversal Map "
            "structure. Paper execution remains disabled while open questions persist."
        ),
    )
    version = create_version(
        store,
        indicator["id"],
        fidelity="approximate",
        status="draft",
        parameters=AGP123R_OBSERVED_PARAMS,
        formula_spec={
            "engine": "agp123r_approx",
            "atr_note": (
                "Supports 'wilder' (RMA) and 'sma' (rolling mean TR as in "
                "core/indicators.py:41-46). Default is 'wilder'."
            ),
            "pivot_confirmation": "closed_bar_only_at_t_plus_right",
            "break_rule": "close beyond P2 +/- break_buffer_atr * ATR",
            "retest_rule": "wick touches P2 pocket and close holds beyond P2 within retest_window_bars",
            "invalidation_rule": "max_structure_age, P1 wick buffer before break, or P3 close buffer during retest",
        },
        open_questions=AGP123R_OPEN_QUESTIONS,
        evidence_refs=[
            "docs/strategy-lab/INDICATOR_RESEARCH.md",
            "docs/strategy-lab/research/indicator-replication.md",
        ],
        overlay_schema=AGP123R_OVERLAY_SCHEMA,
        notes="Seeded from @tradingtalkss reel DbN2nBrKd9H visual observations. Not verified for trading.",
    )
    return {"indicator": indicator, "version": version, "created": True}


# ---------------------------------------------------------------------------
# Pure-Python closed-bar indicator engine (approximate AGP123R)
# ---------------------------------------------------------------------------

def compute_atr(
    bars: List[Dict[str, Any]],
    length: int = 14,
    smoothing: str = "wilder",
) -> List[Optional[float]]:
    """Compute ATR from validated OHLCV bars.

    ``smoothing='wilder'`` uses Wilder's RMA (seeded by the SMA of the first
    ``length`` true ranges). ``smoothing='sma'`` uses a simple rolling mean of
    true range, matching ``core/indicators.py:41-46``.
    """
    if length < 1 or smoothing not in ATR_SMOOTHINGS:
        raise LabError("invalid_input")
    if not bars:
        return []
    trs: List[float] = []
    for i, bar in enumerate(bars):
        if i == 0:
            tr = bar["high"] - bar["low"]
        else:
            prev_close = bars[i - 1]["close"]
            tr = max(
                bar["high"] - bar["low"],
                abs(bar["high"] - prev_close),
                abs(bar["low"] - prev_close),
            )
        trs.append(tr)

    result: List[Optional[float]] = [None] * len(bars)
    if len(bars) < length:
        return result

    if smoothing == "sma":
        for i in range(length - 1, len(bars)):
            window = trs[i - length + 1 : i + 1]
            result[i] = sum(window) / length
    else:
        first = sum(trs[:length]) / length
        result[length - 1] = first
        prev = first
        for i in range(length, len(bars)):
            prev = (prev * (length - 1) + trs[i]) / length
            result[i] = prev
    return result


def find_confirmed_pivots(
    bars: List[Dict[str, Any]],
    left: int = 2,
    right: int = 2,
) -> List[Dict[str, Any]]:
    """Detect pivot highs and lows with explicit confirmation delay.

    A pivot at bar index ``t`` is strictly confirmed only at ``t + right`` close.
    Both ``bar_time`` (plotted pivot time) and ``confirmed_at`` are returned so
    backtests and replays never use future information.
    """
    if left < 1 or right < 1:
        raise LabError("invalid_input")
    pivots: List[Dict[str, Any]] = []
    n = len(bars)
    for t in range(left, n - right):
        high_t = bars[t]["high"]
        low_t = bars[t]["low"]
        left_slice = bars[t - left : t]
        right_slice = bars[t + 1 : t + right + 1]

        is_high = all(b["high"] <= high_t for b in left_slice) and all(b["high"] < high_t for b in right_slice)
        is_low = all(b["low"] >= low_t for b in left_slice) and all(b["low"] > low_t for b in right_slice)
        confirm_idx = t + right
        if is_high:
            pivots.append({
                "pivot_index": t,
                "confirmed_index": confirm_idx,
                "bar_time": bars[t]["time"],
                "confirmed_at": bars[confirm_idx]["time"],
                "kind": "pivot_high",
                "price": high_t,
            })
        if is_low:
            pivots.append({
                "pivot_index": t,
                "confirmed_index": confirm_idx,
                "bar_time": bars[t]["time"],
                "confirmed_at": bars[confirm_idx]["time"],
                "kind": "pivot_low",
                "price": low_t,
            })
    pivots.sort(key=lambda p: (p["confirmed_index"], p["pivot_index"], p["kind"]))
    return pivots


def compute_agp123r_approx(
    bars_input: List[Dict[str, Any]],
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run the explicitly approximate AGP123R 1-2-3 Reversal Map state machine.

    Returns signals, structure summaries, and chart overlay payloads.
    All timestamps distinguish plotted pivot time (``bar_time``) from the
    earliest closed bar where the event is knowable (``confirmed_at``).
    """
    bars = _validate_bars(bars_input)
    p = {**AGP123R_OBSERVED_PARAMS, **(params or {})}

    left = int(p["pivot_left_bars"])
    right = int(p["pivot_right_bars"])
    atr_length = int(p["atr_length"])
    atr_smoothing = str(p.get("atr_smoothing", "wilder"))
    min_leg_atr = float(p["min_p1_p2_leg_atr"])
    min_hold_atr = float(p["min_p3_hold_atr"])
    min_ret = float(p["min_p3_retracement"])
    max_ret = float(p["max_p3_retracement"])
    max_age = int(p["max_structure_age"])
    break_buf_atr = float(p["break_buffer_atr"])
    pocket_width_atr = float(p["retest_pocket_width_atr"])
    inv_buf_atr = float(p["invalidation_buffer_atr"])
    retest_window = int(p["retest_window_bars"])

    atrs = compute_atr(bars, length=atr_length, smoothing=atr_smoothing)
    pivots = find_confirmed_pivots(bars, left=left, right=right)

    pivots_by_confirm: Dict[int, List[Dict[str, Any]]] = {}
    for piv in pivots:
        pivots_by_confirm.setdefault(piv["confirmed_index"], []).append(piv)

    seen_pivots: List[Dict[str, Any]] = []
    armed: List[Dict[str, Any]] = []
    structures: List[Dict[str, Any]] = []
    signals: List[Dict[str, Any]] = []
    overlay_markers: List[Dict[str, Any]] = []
    overlay_levels: List[Dict[str, Any]] = []
    overlay_zones: List[Dict[str, Any]] = []

    for i, bar in enumerate(bars):
        bar_atr = atrs[i]
        # 1. Register newly confirmed pivots at this bar close.
        for piv in pivots_by_confirm.get(i, []):
            seen_pivots.append(piv)
            overlay_markers.append({
                "layer": "pivots",
                "bar_time": piv["bar_time"],
                "confirmed_at": piv["confirmed_at"],
                "kind": piv["kind"],
                "price": piv["price"],
            })
            if len(seen_pivots) >= 3 and bar_atr and bar_atr > 0:
                p1, p2, p3 = seen_pivots[-3], seen_pivots[-2], seen_pivots[-1]
                candidate = _try_arm_structure(
                    p1, p2, p3, bar_atr, min_leg_atr, min_hold_atr, min_ret, max_ret
                )
                if candidate is not None:
                    armed.append(candidate)
                    structures.append(candidate)
                    overlay_levels.append({
                        "layer": "structure_levels",
                        "structure_id": candidate["id"],
                        "direction": candidate["direction"],
                        "p1": candidate["p1"]["price"],
                        "p2": candidate["p2"]["price"],
                        "p3": candidate["p3"]["price"],
                        "confirmed_at": bar["time"],
                    })

        # 2. Advance active structures on this closed bar.
        still_active: List[Dict[str, Any]] = []
        for st in armed:
            atr_ref = st["atr_at_arm"]
            direction = st["direction"]
            p1_price = st["p1"]["price"]
            p2_price = st["p2"]["price"]
            p3_price = st["p3"]["price"]
            p3_idx = st["p3"]["pivot_index"]
            inv_buf = inv_buf_atr * atr_ref
            break_buf = break_buf_atr * atr_ref
            pocket_w = pocket_width_atr * atr_ref

            if st["state"] == "waiting_break":
                if i - p3_idx > max_age:
                    st["state"] = "invalidated"
                    st["invalidated_at"] = bar["time"]
                    st["invalidation_reason"] = "max_age_exceeded"
                    _record_invalidation(signals, overlay_markers, st, bar)
                    continue
                if direction == "bullish" and bar["low"] < p1_price - inv_buf:
                    st["state"] = "invalidated"
                    st["invalidated_at"] = bar["time"]
                    st["invalidation_reason"] = "p1_invalidated"
                    _record_invalidation(signals, overlay_markers, st, bar)
                    continue
                if direction == "bearish" and bar["high"] > p1_price + inv_buf:
                    st["state"] = "invalidated"
                    st["invalidated_at"] = bar["time"]
                    st["invalidation_reason"] = "p1_invalidated"
                    _record_invalidation(signals, overlay_markers, st, bar)
                    continue

                broke = (
                    (direction == "bullish" and bar["close"] > p2_price + break_buf)
                    or (direction == "bearish" and bar["close"] < p2_price - break_buf)
                )
                if broke:
                    st["state"] = "waiting_retest"
                    st["break_index"] = i
                    st["break_time"] = bar["time"]
                    sig = {
                        "bar_time": bar["time"],
                        "confirmed_at": bar["time"],
                        "direction": direction,
                        "signal_kind": "break",
                        "price": bar["close"],
                        "invalidated_at": None,
                        "invalidation_reason": None,
                        "metadata": {
                            "structure_id": st["id"],
                            "p1_time": st["p1"]["bar_time"],
                            "p2_time": st["p2"]["bar_time"],
                            "p3_time": st["p3"]["bar_time"],
                            "p3_confirmed_at": st["p3"]["confirmed_at"],
                            "fidelity": "approximate",
                        },
                    }
                    signals.append(sig)
                    overlay_markers.append({
                        "layer": "signals",
                        "bar_time": bar["time"],
                        "confirmed_at": bar["time"],
                        "direction": direction,
                        "kind": "break",
                        "price": bar["close"],
                    })
                    low_zone = p2_price if direction == "bullish" else p2_price - pocket_w
                    high_zone = p2_price + pocket_w if direction == "bullish" else p2_price
                    overlay_zones.append({
                        "layer": "retest_pocket",
                        "structure_id": st["id"],
                        "direction": direction,
                        "start_time": bar["time"],
                        "low": low_zone,
                        "high": high_zone,
                    })
                    # Break bar itself can qualify for retest per v2.1 formula notes.
                    if _retest_triggered(direction, bar, p2_price, p3_price, pocket_w, inv_buf) == "invalidated":
                        st["state"] = "invalidated"
                        st["invalidated_at"] = bar["time"]
                        st["invalidation_reason"] = "p3_invalidated"
                        _record_invalidation(signals, overlay_markers, st, bar)
                        continue
                    elif _retest_triggered(direction, bar, p2_price, p3_price, pocket_w, inv_buf) == "retest":
                        st["state"] = "retest_confirmed"
                        _record_retest(signals, overlay_markers, st, bar)
                        continue
                still_active.append(st)
            elif st["state"] == "waiting_retest":
                if i - st["break_index"] > retest_window:
                    st["state"] = "invalidated"
                    st["invalidated_at"] = bar["time"]
                    st["invalidation_reason"] = "retest_window_expired"
                    _record_invalidation(signals, overlay_markers, st, bar)
                    continue
                outcome = _retest_triggered(direction, bar, p2_price, p3_price, pocket_w, inv_buf)
                if outcome == "invalidated":
                    st["state"] = "invalidated"
                    st["invalidated_at"] = bar["time"]
                    st["invalidation_reason"] = "p3_invalidated"
                    _record_invalidation(signals, overlay_markers, st, bar)
                    continue
                if outcome == "retest":
                    st["state"] = "retest_confirmed"
                    _record_retest(signals, overlay_markers, st, bar)
                    continue
                still_active.append(st)
        armed = still_active

    return {
        "fidelity": "approximate",
        "paper_execution_allowed": False,
        "parameters": p,
        "pivots": pivots,
        "structures": structures,
        "signals": signals,
        "overlays": {
            "markers": overlay_markers,
            "levels": overlay_levels,
            "zones": overlay_zones,
        },
    }


def _try_arm_structure(
    p1: Dict[str, Any],
    p2: Dict[str, Any],
    p3: Dict[str, Any],
    atr_val: float,
    min_leg_atr: float,
    min_hold_atr: float,
    min_ret: float,
    max_ret: float,
) -> Optional[Dict[str, Any]]:
    kinds = (p1["kind"], p2["kind"], p3["kind"])
    if kinds == ("pivot_low", "pivot_high", "pivot_low"):
        leg = p2["price"] - p1["price"]
        hold = p3["price"] - p1["price"]
        if leg <= 0 or hold < min_hold_atr * atr_val or leg < min_leg_atr * atr_val:
            return None
        ret = (p2["price"] - p3["price"]) / leg
        if not (min_ret <= ret <= max_ret):
            return None
        direction = "bullish"
    elif kinds == ("pivot_high", "pivot_low", "pivot_high"):
        leg = p1["price"] - p2["price"]
        hold = p1["price"] - p3["price"]
        if leg <= 0 or hold < min_hold_atr * atr_val or leg < min_leg_atr * atr_val:
            return None
        ret = (p3["price"] - p2["price"]) / leg
        if not (min_ret <= ret <= max_ret):
            return None
        direction = "bearish"
    else:
        return None

    return {
        "id": uuid4().hex[:12],
        "direction": direction,
        "state": "waiting_break",
        "p1": p1,
        "p2": p2,
        "p3": p3,
        "atr_at_arm": atr_val,
        "retracement": round(ret, 6),
        "break_index": None,
        "break_time": None,
        "invalidated_at": None,
        "invalidation_reason": None,
    }


def _retest_triggered(
    direction: str,
    bar: Dict[str, Any],
    p2_price: float,
    p3_price: float,
    pocket_w: float,
    inv_buf: float,
) -> str:
    if direction == "bullish":
        if bar["close"] < p3_price - inv_buf:
            return "invalidated"
        if bar["low"] <= p2_price + pocket_w and bar["close"] > p2_price:
            return "retest"
    else:
        if bar["close"] > p3_price + inv_buf:
            return "invalidated"
        if bar["high"] >= p2_price - pocket_w and bar["close"] < p2_price:
            return "retest"
    return "waiting"


def _record_retest(signals, overlay_markers, st, bar):
    signals.append({
        "bar_time": bar["time"],
        "confirmed_at": bar["time"],
        "direction": st["direction"],
        "signal_kind": "retest",
        "price": bar["close"],
        "invalidated_at": None,
        "invalidation_reason": None,
        "metadata": {
            "structure_id": st["id"],
            "break_time": st["break_time"],
            "fidelity": "approximate",
        },
    })
    overlay_markers.append({
        "layer": "signals",
        "bar_time": bar["time"],
        "confirmed_at": bar["time"],
        "direction": st["direction"],
        "kind": "retest",
        "price": bar["close"],
    })


def _record_invalidation(signals, overlay_markers, st, bar):
    signals.append({
        "bar_time": bar["time"],
        "confirmed_at": bar["time"],
        "direction": st["direction"],
        "signal_kind": "invalidated",
        "price": bar["close"],
        "invalidated_at": bar["time"],
        "invalidation_reason": st["invalidation_reason"],
        "metadata": {
            "structure_id": st["id"],
            "fidelity": "approximate",
        },
    })
    overlay_markers.append({
        "layer": "invalidations",
        "bar_time": bar["time"],
        "confirmed_at": bar["time"],
        "direction": st["direction"],
        "kind": "invalidated",
        "reason": st["invalidation_reason"],
        "price": bar["close"],
    })


# ---------------------------------------------------------------------------
# Persistence & reference chart comparison
# ---------------------------------------------------------------------------

def _store_signals(
    store,
    version_id: str,
    origin: str,
    symbol: str,
    timeframe: str,
    items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if origin not in SIGNAL_ORIGINS:
        raise LabError("invalid_input")
    symbol = _validate_non_empty_str(symbol).upper()
    timeframe = _validate_non_empty_str(timeframe)
    now = _now()
    stored: List[Dict[str, Any]] = []
    with store._transaction() as db:
        ver = db.execute("SELECT id FROM indicator_versions WHERE id=?", (version_id,)).fetchone()
        if ver is None:
            raise LabError("not_found")
        for item in items:
            direction = item.get("direction")
            if direction not in DIRECTIONS:
                raise LabError("invalid_input")
            signal_kind = _validate_non_empty_str(item.get("signal_kind"))
            bar_time = _parse_iso(item.get("bar_time")).isoformat()
            confirmed_at = _parse_iso(item.get("confirmed_at")).isoformat()
            price = float(item["price"])
            invalidated_at = (
                _parse_iso(item["invalidated_at"]).isoformat()
                if item.get("invalidated_at")
                else None
            )
            invalidation_reason = item.get("invalidation_reason")
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            sig_id = uuid4().hex
            db.execute(
                """INSERT INTO indicator_signals
                   (id, indicator_version_id, origin, symbol, timeframe, bar_time,
                    confirmed_at, direction, signal_kind, price, invalidated_at,
                    invalidation_reason, metadata, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    sig_id, version_id, origin, symbol, timeframe, bar_time,
                    confirmed_at, direction, signal_kind, price, invalidated_at,
                    invalidation_reason, json.dumps(metadata, sort_keys=True), now,
                ),
            )
            row = db.execute("SELECT * FROM indicator_signals WHERE id=?", (sig_id,)).fetchone()
            stored.append(_decode_signal(row))
    return stored


def compute_and_store_signals(
    store,
    version_id: str,
    symbol: str,
    timeframe: str,
    bars: List[Dict[str, Any]],
) -> Dict[str, Any]:
    version = get_version(store, version_id)
    result = compute_agp123r_approx(bars, version["parameters"])
    stored = _store_signals(store, version_id, "computed", symbol, timeframe, result["signals"])
    result["stored_signals"] = stored
    return result


def record_reference_signals(
    store,
    version_id: str,
    symbol: str,
    timeframe: str,
    signals: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if not isinstance(signals, list) or not signals:
        raise LabError("invalid_input")
    return _store_signals(store, version_id, "reference", symbol, timeframe, signals)


def list_signals(
    store,
    version_id: str,
    *,
    origin: Optional[str] = None,
    symbol: Optional[str] = None,
    timeframe: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clauses = ["indicator_version_id=?"]
    params: List[Any] = [version_id]
    if origin is not None:
        if origin not in SIGNAL_ORIGINS:
            raise LabError("invalid_input")
        clauses.append("origin=?")
        params.append(origin)
    if symbol is not None:
        clauses.append("symbol=?")
        params.append(symbol.upper())
    if timeframe is not None:
        clauses.append("timeframe=?")
        params.append(timeframe)
    with store._transaction() as db:
        rows = db.execute(
            f"SELECT * FROM indicator_signals WHERE {' AND '.join(clauses)} "
            "ORDER BY confirmed_at ASC, created_at ASC",
            tuple(params),
        ).fetchall()
        return [_decode_signal(row) for row in rows]


def compare_signals(
    store,
    version_id: str,
    symbol: str,
    timeframe: str,
    *,
    time_tolerance_seconds: int = 0,
) -> Dict[str, Any]:
    if type(time_tolerance_seconds) is not int or time_tolerance_seconds < 0:
        raise LabError("invalid_input")
    computed = list_signals(store, version_id, origin="computed", symbol=symbol, timeframe=timeframe)
    reference = list_signals(store, version_id, origin="reference", symbol=symbol, timeframe=timeframe)

    used_computed = set()
    matched: List[Dict[str, Any]] = []
    missing_in_computed: List[Dict[str, Any]] = []
    timing_diffs: List[Dict[str, Any]] = []

    for ref in reference:
        ref_dt = _parse_iso(ref["confirmed_at"])
        best_idx: Optional[int] = None
        best_delta: Optional[float] = None
        for idx, comp in enumerate(computed):
            if idx in used_computed:
                continue
            if comp["direction"] != ref["direction"] or comp["signal_kind"] != ref["signal_kind"]:
                continue
            delta = abs((_parse_iso(comp["confirmed_at"]) - ref_dt).total_seconds())
            if delta <= time_tolerance_seconds and (best_delta is None or delta < best_delta):
                best_idx = idx
                best_delta = delta
        if best_idx is None:
            missing_in_computed.append(ref)
        else:
            used_computed.add(best_idx)
            comp = computed[best_idx]
            matched.append({"reference": ref, "computed": comp, "confirm_diff_seconds": best_delta})
            if best_delta and best_delta > 0:
                timing_diffs.append({
                    "direction": ref["direction"],
                    "signal_kind": ref["signal_kind"],
                    "reference_confirmed_at": ref["confirmed_at"],
                    "computed_confirmed_at": comp["confirmed_at"],
                    "confirm_diff_seconds": best_delta,
                })

    extra_in_computed = [c for idx, c in enumerate(computed) if idx not in used_computed]
    invalidated_count = sum(1 for c in computed if c["signal_kind"] == "invalidated" or c["invalidated_at"])

    return {
        "version_id": version_id,
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "time_tolerance_seconds": time_tolerance_seconds,
        "computed_count": len(computed),
        "reference_count": len(reference),
        "matched_count": len(matched),
        "missing_in_computed": missing_in_computed,
        "extra_in_computed": extra_in_computed,
        "timing_diffs": timing_diffs,
        "invalidated_count": invalidated_count,
        "parity_ok": len(missing_in_computed) == 0 and len(extra_in_computed) == 0,
    }
