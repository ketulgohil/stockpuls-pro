"""Tests for Strategy Lab Phase 4 indicator registry, overlays, and signal parity."""

import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.strategy_lab import BASE_TABLES, LabError, Store
from core.strategy_lab.indicators import (
    AGP123R_OBSERVED_PARAMS,
    AGP123R_OPEN_QUESTIONS,
    AGP123R_SLUG,
    compare_signals,
    compute_agp123r_approx,
    compute_atr,
    compute_and_store_signals,
    create_indicator,
    create_version,
    find_confirmed_pivots,
    get_indicator,
    get_version,
    list_indicators,
    list_signals,
    list_versions,
    record_reference_signals,
    seed_agp123r,
    update_indicator,
)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "lab")


def _make_bars(closes_hl, start=None, step_minutes=60):
    """Build valid OHLCV bars from a list of (open, high, low, close) tuples."""
    if start is None:
        start = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
    bars = []
    for idx, (o, h, low, c) in enumerate(closes_hl):
        bars.append({
            "time": (start + timedelta(minutes=step_minutes * idx)).isoformat(),
            "open": o,
            "high": h,
            "low": low,
            "close": c,
            "volume": 100.0 + idx,
        })
    return bars


def _bullish_reversal_bars():
    """Synthetic OHLCV series producing a bullish P1(low)->P2(high)->P3(higher low)->break->retest."""
    # Warm-up bars (14+ bars for ATR) with modest oscillation around 100
    rows = [
        (100, 102, 98, 100),
        (100, 101, 99, 100),
        (100, 102, 98, 101),
        (101, 102, 99, 100),
        (100, 101, 98, 99),
        (99, 101, 98, 100),
        (100, 102, 99, 101),
        (101, 102, 99, 100),
        (100, 101, 98, 99),
        (99, 101, 98, 100),
        (100, 102, 99, 101),
        (101, 102, 99, 100),
        (100, 101, 98, 100),
        (100, 102, 99, 101),
        # P1 low at idx 16 (low=90)
        (100, 101, 95, 96),
        (96, 97, 92, 93),
        (93, 95, 90, 94),
        (94, 98, 92, 97),
        (97, 101, 96, 100),
        # P2 high at idx 20 (high=110)
        (100, 106, 99, 105),
        (105, 110, 104, 108),
        (108, 109, 104, 105),
        (105, 106, 101, 102),
        # P3 higher low at idx 24 (low=98; retracement = (110-98)/(110-90) = 0.60)
        (102, 103, 99, 100),
        (100, 101, 98, 100),
        (100, 104, 99, 103),
        (103, 108, 102, 107),
        # Break bar above P2 (110) + 0.05 * ATR (~0.25) -> close=113, low stays above pocket
        (107, 114, 107, 113),
        # Retest bar dips into pocket (low <= 110 + pocket_w) and closes above 110
        (113, 114, 110.2, 112.5),
    ]
    return _make_bars(rows)


def test_registry_crud_and_duplicates(store):
    created = create_indicator(
        store,
        slug="custom_ema",
        name="Custom EMA Cross",
        fidelity="modified",
        market="NSE:RELIANCE",
        timeframe="15m",
    )
    assert created["slug"] == "custom_ema"
    assert created["fidelity"] == "modified"
    assert created["status"] == "draft"

    with pytest.raises(LabError, match="duplicate_indicator"):
        create_indicator(store, slug="custom_ema", name="Duplicate")

    items = list_indicators(store)
    assert len(items) == 1
    assert get_indicator(store, "custom_ema")["id"] == created["id"]

    updated = update_indicator(store, "custom_ema", name="Custom EMA v2", status="verified")
    assert updated["name"] == "Custom EMA v2"
    assert updated["status"] == "verified"

    with pytest.raises(LabError, match="invalid_slug"):
        create_indicator(store, slug="BAD SLUG!", name="Bad")
    with pytest.raises(LabError, match="invalid_fidelity"):
        create_indicator(store, slug="good_slug", name="Bad", fidelity="guessed")


def test_versions_immutable_and_open_questions_gate(store):
    seeded = seed_agp123r(store)
    assert seeded["created"] is True
    ind = seeded["indicator"]
    v1 = seeded["version"]
    assert ind["slug"] == AGP123R_SLUG
    assert v1["version"] == 1
    assert v1["fidelity"] == "approximate"
    assert v1["paper_execution_allowed"] is False
    assert v1["parameters"] == AGP123R_OBSERVED_PARAMS
    assert len(v1["open_questions"]) == len(AGP123R_OPEN_QUESTIONS)

    # Idempotent re-seed
    again = seed_agp123r(store)
    assert again["created"] is False
    assert again["version"]["id"] == v1["id"]

    # Blocked while open questions remain
    with pytest.raises(LabError, match="open_questions_unresolved"):
        update_indicator(store, AGP123R_SLUG, status="verified")
    with pytest.raises(LabError, match="open_questions_unresolved"):
        update_indicator(store, AGP123R_SLUG, fidelity="exact")
    with pytest.raises(LabError, match="open_questions_unresolved"):
        create_version(
            store,
            AGP123R_SLUG,
            parameters=AGP123R_OBSERVED_PARAMS,
            formula_spec={"engine": "agp123r_approx"},
            fidelity="exact",
            status="verified",
            open_questions=AGP123R_OPEN_QUESTIONS,
        )

    # Creating v2 with resolved open questions increments version and preserves v1
    v2 = create_version(
        store,
        AGP123R_SLUG,
        parameters={**AGP123R_OBSERVED_PARAMS, "atr_smoothing": "sma"},
        formula_spec={"engine": "agp123r_approx"},
        fidelity="modified",
        status="draft",
        open_questions=[],
        notes="Resolved for synthetic check",
    )
    assert v2["version"] == 2
    assert len(list_versions(store, AGP123R_SLUG)) == 2
    assert get_version(store, v1["id"])["parameters"]["atr_smoothing"] == "wilder"


def test_atr_wilder_vs_sma():
    bars = _bullish_reversal_bars()
    wilder = compute_atr(bars, length=14, smoothing="wilder")
    sma = compute_atr(bars, length=14, smoothing="sma")
    assert wilder[12] is None and sma[12] is None
    assert wilder[13] == pytest.approx(sma[13])  # seeded identically on first window
    assert wilder[-1] != sma[-1]  # diverge after warm-up


def test_confirmed_pivots_delay_by_right_bars():
    bars = _bullish_reversal_bars()
    pivots = find_confirmed_pivots(bars, left=2, right=2)
    assert pivots
    for piv in pivots:
        assert piv["confirmed_index"] == piv["pivot_index"] + 2
        assert piv["confirmed_at"] == bars[piv["pivot_index"] + 2]["time"]
        assert piv["bar_time"] == bars[piv["pivot_index"]]["time"]
        assert piv["confirmed_at"] > piv["bar_time"]


def test_agp123r_approx_break_retest_and_overlays(store):
    bars = _bullish_reversal_bars()
    seeded = seed_agp123r(store)
    result = compute_and_store_signals(
        store, seeded["version"]["id"], "BTCUSD", "1h", bars
    )
    assert result["fidelity"] == "approximate"
    assert result["paper_execution_allowed"] is False

    kinds = [(s["direction"], s["signal_kind"]) for s in result["signals"]]
    assert ("bullish", "break") in kinds
    assert ("bullish", "retest") in kinds

    layers = {m["layer"] for m in result["overlays"]["markers"]}
    assert "pivots" in layers
    assert "signals" in layers
    assert result["overlays"]["levels"]
    assert result["overlays"]["zones"]

    stored = list_signals(store, seeded["version"]["id"], origin="computed", symbol="BTCUSD", timeframe="1h")
    assert len(stored) == len(result["signals"])


def test_agp123r_approx_invalidated_by_p1_wick():
    bars = _bullish_reversal_bars()[:-2]
    # Add a bar that wicks below P1 (90) - inv_buf (~0.75) without breaking P2
    last_dt = datetime.fromisoformat(bars[-1]["time"])
    bars.append({
        "time": (last_dt + timedelta(hours=1)).isoformat(),
        "open": 102.0,
        "high": 103.0,
        "low": 85.0,
        "close": 95.0,
        "volume": 200.0,
    })
    res = compute_agp123r_approx(bars)
    inv = [s for s in res["signals"] if s["signal_kind"] == "invalidated"]
    assert inv
    assert inv[0]["invalidation_reason"] == "p1_invalidated"


def test_compare_signals_parity_and_diffs(store):
    bars = _bullish_reversal_bars()
    ver = seed_agp123r(store)["version"]
    comp = compute_and_store_signals(store, ver["id"], "BTCUSD", "1h", bars)
    computed = comp["stored_signals"]
    assert computed

    # Exact parity when reference matches computed
    record_reference_signals(
        store,
        ver["id"],
        "BTCUSD",
        "1h",
        [
            {
                "bar_time": s["bar_time"],
                "confirmed_at": s["confirmed_at"],
                "direction": s["direction"],
                "signal_kind": s["signal_kind"],
                "price": s["price"],
            }
            for s in computed
        ],
    )
    report = compare_signals(store, ver["id"], "BTCUSD", "1h", time_tolerance_seconds=0)
    assert report["parity_ok"] is True
    assert report["matched_count"] == len(computed)
    assert report["missing_in_computed"] == []
    assert report["extra_in_computed"] == []

    # Add an extra unmatched reference signal on a different timeframe
    record_reference_signals(
        store,
        ver["id"],
        "BTCUSD",
        "4h",
        [
            {
                "bar_time": bars[0]["time"],
                "confirmed_at": bars[0]["time"],
                "direction": "bearish",
                "signal_kind": "break",
                "price": 99.0,
            }
        ],
    )
    mismatch = compare_signals(store, ver["id"], "BTCUSD", "4h")
    assert mismatch["parity_ok"] is False
    assert len(mismatch["missing_in_computed"]) == 1


def test_migration_from_v3_and_rollback(tmp_path):
    root = tmp_path / "upgrade"
    s = Store(root)
    # Downgrade to v3 state (drop phase 4-7 tables and set _meta back to 3)
    with sqlite3.connect(str(s.path)) as db:
        for t in ("strategy_activity_log", "strategy_reports", "stock_call_updates", "stock_calls", "paper_orders", "paper_positions", "paper_accounts"):
            db.execute(f"DROP TABLE {t}")
        db.execute("DROP TABLE strategy_backtests")
        db.execute("DROP TABLE strategy_versions")
        db.execute("DROP TABLE trading_strategies")
        db.execute("DROP TABLE indicator_signals")
        db.execute("DROP TABLE indicator_versions")
        db.execute("DROP TABLE custom_indicators")
        db.execute("UPDATE _meta SET value='3' WHERE key='schema_version'")

    # Re-opening Store upgrades cleanly to v4+
    upgraded = Store(root)
    with sqlite3.connect(str(upgraded.path)) as db:
        ver = db.execute("SELECT value FROM _meta WHERE key='schema_version'").fetchone()
        assert ver is not None and int(ver[0]) >= 4

    # Empty rollback succeeds
    upgraded.rollback()
    with sqlite3.connect(str(upgraded.path)) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

    # Populated rollback refused
    s2 = Store(tmp_path / "populated")
    seed_agp123r(s2)
    with pytest.raises(LabError, match="not_empty"):
        s2.rollback()


def test_python_s_import_and_no_trading_imports():
    proc = subprocess.run(
        [sys.executable, "-S", "-c", "import core.strategy_lab.indicators"],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr

    before = set(sys.modules)
    import core.strategy_lab.indicators as mod  # noqa: F401
    added = set(sys.modules) - before
    for name in added:
        assert not name.startswith("core.intraday")
        assert not name.startswith("core.paper_trading")
        assert not name.startswith("api.")


def test_api_auth_and_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "api_lab"))
    monkeypatch.setenv("APP_API_KEY", "test-secret-key")
    from core import auth
    monkeypatch.setattr(auth, "CONFIG_FILE", tmp_path / "no_auth_config.json")
    monkeypatch.setattr(auth, "_api_key", None, raising=False)
    monkeypatch.setattr(auth, "_runtime_key", None, raising=False)
    from api import strategy_lab_indicators

    app = FastAPI()
    app.include_router(strategy_lab_indicators.router)
    client = TestClient(app)
    headers = {"X-API-Key": "test-secret-key"}

    # Anonymous rejected
    assert client.get("/api/strategy-lab/indicators").status_code == 401

    # Seed AGP123R
    res = client.post("/api/strategy-lab/indicators/seed/agp123r", headers=headers)
    assert res.status_code == 200
    body = res.json()
    ver_id = body["version"]["id"]
    assert body["version"]["fidelity"] == "approximate"
    assert body["version"]["paper_execution_allowed"] is False

    # List & get
    assert len(client.get("/api/strategy-lab/indicators", headers=headers).json()) == 1
    assert client.get(f"/api/strategy-lab/indicators/{AGP123R_SLUG}", headers=headers).status_code == 200

    # Verification blocked while open questions remain
    blocked = client.patch(
        f"/api/strategy-lab/indicators/{AGP123R_SLUG}",
        headers=headers,
        json={"status": "verified"},
    )
    assert blocked.status_code == 409

    # Compute signals
    bars = _bullish_reversal_bars()
    comp = client.post(
        f"/api/strategy-lab/indicators/versions/{ver_id}/compute",
        headers=headers,
        json={"symbol": "BTCUSD", "timeframe": "1h", "bars": bars},
    )
    assert comp.status_code == 200
    assert comp.json()["signals"]
    assert comp.json()["overlays"]["markers"]

    # Record matching reference & compare
    ref_payload = [
        {
            "bar_time": s["bar_time"],
            "confirmed_at": s["confirmed_at"],
            "direction": s["direction"],
            "signal_kind": s["signal_kind"],
            "price": s["price"],
        }
        for s in comp.json()["signals"]
    ]
    r = client.post(
        f"/api/strategy-lab/indicators/versions/{ver_id}/reference",
        headers=headers,
        json={"symbol": "BTCUSD", "timeframe": "1h", "signals": ref_payload},
    )
    assert r.status_code == 200

    cmp_res = client.post(
        f"/api/strategy-lab/indicators/versions/{ver_id}/compare",
        headers=headers,
        json={"symbol": "BTCUSD", "timeframe": "1h"},
    )
    assert cmp_res.status_code == 200
    assert cmp_res.json()["parity_ok"] is True
