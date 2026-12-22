"""Tests for Strategy Lab Phase 5 strategy composition, replay, costs, gaps, and parity."""

import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.strategy_lab import LabError, Store
from core.strategy_lab.indicators import seed_agp123r
from core.strategy_lab.strategies import (
    approve_strategy_version,
    compare_replay_with_forward,
    create_strategy,
    create_strategy_version,
    evaluate_strategy_signals,
    get_strategy,
    get_strategy_version,
    list_backtests,
    list_strategies,
    list_strategy_versions,
    replay_bars,
    run_backtest,
)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "lab")


def _bars(rows, start=None, step_minutes=60):
    if start is None:
        # Monday 2026-12-07 09:00 UTC
        start = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    return [
        {
            "time": (start + timedelta(minutes=step_minutes * idx)).isoformat(),
            "open": float(o),
            "high": float(h),
            "low": float(low),
            "close": float(c),
            "volume": 100.0,
        }
        for idx, (o, h, low, c) in enumerate(rows)
    ]


def test_strategy_crud_and_version_immutability(store):
    s = create_strategy(store, slug="agp_breakout", name="AGP Breakout", symbol="BTCUSD", timeframe="1h")
    assert s["status"] == "draft"
    with pytest.raises(LabError, match="duplicate_strategy"):
        create_strategy(store, slug="agp_breakout", name="Dup")

    v1 = create_strategy_version(store, "agp_breakout", exits={"stop_loss_pct": 1.0, "take_profit_pct": 2.0})
    v2 = create_strategy_version(store, "agp_breakout", exits={"stop_loss_pct": 0.5, "take_profit_pct": 1.5})
    assert v1["version"] == 1 and v2["version"] == 2
    assert len(list_strategy_versions(store, "agp_breakout")) == 2
    assert get_strategy(store, "agp_breakout")["versions"][0]["exits"]["stop_loss_pct"] == 1.0
    assert len(list_strategies(store)) == 1
    assert get_strategy_version(store, v2["id"])["exits"]["take_profit_pct"] == 1.5


def test_rule_composition_session_and_zero_lookahead():
    bars = _bars([
        (100, 101, 99, 100),  # 09:00
        (100, 102, 99, 101),  # 10:00
        (101, 103, 100, 102), # 11:00
        (102, 104, 101, 103), # 12:00
        (103, 105, 102, 104), # 13:00
    ])
    sigs = [
        {"confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break"},
        {"confirmed_at": bars[1]["time"], "direction": "bearish", "signal_kind": "break"},  # filtered dir
        {"confirmed_at": bars[2]["time"], "direction": "bullish", "signal_kind": "retest"}, # filtered kind
        {"confirmed_at": bars[3]["time"], "direction": "bullish", "signal_kind": "break"},  # outside session
        # Future signal confirmed past end of bars must be ignored
        {
            "confirmed_at": (datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)).isoformat(),
            "direction": "bullish",
            "signal_kind": "break",
        },
    ]
    out = evaluate_strategy_signals(
        bars,
        sigs,
        rules={"allowed_directions": ["bullish"], "entry_on": ["break"], "cooldown_bars": 0},
        session={"start_utc_hhmm": "09:00", "end_utc_hhmm": "11:30", "allowed_weekdays": [0]},
    )
    assert len(out) == 1
    assert out[0]["bar_index"] == 0
    assert out[0]["direction"] == "bullish"


def test_replay_next_bar_open_costs_and_sizing():
    # Signal confirmed on bar 0 (close=100), entry MUST fill on bar 1 open (105), NOT bar 0 close!
    bars = _bars([
        (99, 101, 98, 100),
        (105, 106, 104, 105),   # Entry bar: gap up to 105
        (105, 110, 104, 109),   # Hits 2% target (107.1+)
    ])
    sigs = [{"bar_index": 0, "bar_time": bars[0]["time"], "confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break", "signal_close": 100.0}]
    res = replay_bars(
        bars,
        sigs,
        exits={"stop_loss_pct": 2.0, "take_profit_pct": 2.0, "max_hold_bars": 10},
        sizing={"risk_pct_per_trade": 1.0, "max_exposure_pct": 20.0, "max_open_positions": 5, "daily_loss_limit_pct": 3.0, "lot_size": 1},
        costs={"fee_bps": 10.0, "slippage_bps": 10.0},
        initial_capital=100_000.0,
    )
    assert res["metrics"]["trade_count"] == 1
    trade = res["trades"][0]
    assert trade["entry_time"] == bars[1]["time"]
    assert trade["entry_price"] > 105.0  # slippage applied adversely on buy
    assert trade["exit_reason"] == "take_profit"
    assert trade["fees"] > 0
    assert trade["slippage"] > 0
    # Max exposure 20% of 100k = 20k -> qty capped <= 190
    assert trade["qty"] * trade["entry_price"] <= 20_000.0
    assert res["metrics"]["sparse_sample"] is True


def test_replay_gap_fill_on_stop():
    bars = _bars([
        (100, 101, 99, 100),
        (100, 101, 99.5, 100), # entry at 100 (does not hit 1% stop on entry bar)
        (90, 91, 89, 90),      # gaps down well below 1% stop (99) -> fills at 90 (stop_gap)
    ])
    sigs = [{"bar_index": 0, "bar_time": bars[0]["time"], "confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break", "signal_close": 100.0}]
    res = replay_bars(
        bars,
        sigs,
        exits={"stop_loss_pct": 1.0, "take_profit_pct": 5.0, "max_hold_bars": 10},
        costs={"fee_bps": 0.0, "slippage_bps": 0.0},
    )
    trade = res["trades"][0]
    assert trade["exit_reason"] == "stop_gap"
    assert trade["exit_price"] == pytest.approx(90.0)
    assert trade["net_pnl"] < 0


def test_same_bar_ambiguity_policies():
    bars = _bars([
        (100, 101, 99, 100),
        (100, 100.5, 99.5, 100),  # entry at 100
        (100, 105, 95, 101),      # hits BOTH 1% stop (99) and 2% target (102)
    ])
    sigs = [{"bar_index": 0, "bar_time": bars[0]["time"], "confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break", "signal_close": 100.0}]
    stop_first = replay_bars(bars, sigs, exits={"stop_loss_pct": 1.0, "take_profit_pct": 2.0}, costs={"fee_bps": 0, "slippage_bps": 0}, same_bar_policy="stop_first")
    target_first = replay_bars(bars, sigs, exits={"stop_loss_pct": 1.0, "take_profit_pct": 2.0}, costs={"fee_bps": 0, "slippage_bps": 0}, same_bar_policy="target_first")

    assert stop_first["trades"][0]["same_bar_ambiguous"] is True
    assert stop_first["trades"][0]["exit_reason"] == "stop_loss"
    assert stop_first["trades"][0]["net_pnl"] < 0

    assert target_first["trades"][0]["same_bar_ambiguous"] is True
    assert target_first["trades"][0]["exit_reason"] == "take_profit"
    assert target_first["trades"][0]["net_pnl"] > 0


def test_oos_backtest_and_approval_gate(store):
    seeded = seed_agp123r(store)
    iv_id = seeded["version"]["id"]
    create_strategy(store, slug="agp_strat", name="AGP Strategy", symbol="BTCUSD", timeframe="1h")
    sv = create_strategy_version(store, "agp_strat", indicator_version_id=iv_id)

    # Cannot approve without out-of-sample backtest
    with pytest.raises(LabError, match="backtest_required"):
        approve_strategy_version(store, sv["id"], approved_by="tester")

    bars = _bars([(100 + (i % 3), 102 + (i % 3), 99 + (i % 3), 101 + (i % 3)) for i in range(10)])
    # In-sample alone does NOT satisfy approval gate
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="in_sample", indicator_signals=[])
    with pytest.raises(LabError, match="backtest_required"):
        approve_strategy_version(store, sv["id"], approved_by="tester")

    # Record out-of-sample backtest
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", indicator_signals=[])
    assert len(list_backtests(store, sv["id"], split="out_of_sample")) == 1

    # Blocked because linked AGP123R indicator has open_questions
    with pytest.raises(LabError, match="open_questions_unresolved"):
        approve_strategy_version(store, sv["id"], approved_by="tester")

    # Explicit confirmation approves the version
    approved = approve_strategy_version(
        store,
        sv["id"],
        approved_by="tester",
        approval_note="Approved approximate simulation only",
        confirm_approximate=True,
    )
    assert approved["status"] == "approved"
    assert approved["approved_by"] == "tester"


def test_compare_replay_with_forward_parity():
    bars = _bars([(100, 102, 99, 101), (101, 103, 100, 102), (102, 104, 101, 103)])
    ind_sigs = [
        {"confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break"},
        {"confirmed_at": bars[2]["time"], "direction": "bearish", "signal_kind": "break"},
    ]
    forward = evaluate_strategy_signals(bars, ind_sigs)
    report = compare_replay_with_forward(bars, ind_sigs, forward)
    assert report["parity_ok"] is True
    assert report["matched_count"] == 2

    # Missing signal breaks parity
    bad = compare_replay_with_forward(bars, ind_sigs, forward[:1])
    assert bad["parity_ok"] is False
    assert len(bad["extra_in_replay"]) == 1


def test_migration_from_v4_and_rollback(tmp_path):
    root = tmp_path / "upgrade_v5"
    s = Store(root)
    with sqlite3.connect(str(s.path)) as db:
        for t in ("strategy_activity_log", "strategy_reports", "stock_call_updates", "stock_calls", "paper_orders", "paper_positions", "paper_accounts"):
            db.execute(f"DROP TABLE {t}")
        db.execute("DROP TABLE strategy_backtests")
        db.execute("DROP TABLE strategy_versions")
        db.execute("DROP TABLE trading_strategies")
        db.execute("UPDATE _meta SET value='4' WHERE key='schema_version'")

    upgraded = Store(root)
    with sqlite3.connect(str(upgraded.path)) as db:
        ver = db.execute("SELECT value FROM _meta WHERE key='schema_version'").fetchone()
        assert ver is not None and int(ver[0]) >= 5

    upgraded.rollback()
    with sqlite3.connect(str(upgraded.path)) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

    s2 = Store(tmp_path / "pop_v5")
    create_strategy(s2, slug="keep_me", name="Keep Me")
    with pytest.raises(LabError, match="not_empty"):
        s2.rollback()


def test_python_s_import_and_no_trading_imports():
    proc = subprocess.run(
        [sys.executable, "-S", "-c", "import core.strategy_lab.strategies"],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr

    before = set(sys.modules)
    import core.strategy_lab.strategies as mod  # noqa: F401
    for name in set(sys.modules) - before:
        assert not name.startswith("core.intraday")
        assert not name.startswith("core.paper_trading")
        assert not name.startswith("api.")


def test_api_auth_and_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "api_strat"))
    monkeypatch.setenv("APP_API_KEY", "test-secret-key")
    from core import auth
    monkeypatch.setattr(auth, "CONFIG_FILE", tmp_path / "no_auth_config.json")
    monkeypatch.setattr(auth, "_api_key", None, raising=False)
    monkeypatch.setattr(auth, "_runtime_key", None, raising=False)

    from api import strategy_lab_strategies
    app = FastAPI()
    app.include_router(strategy_lab_strategies.router)
    client = TestClient(app)
    headers = {"X-API-Key": "test-secret-key"}

    assert client.get("/api/strategy-lab/strategies").status_code == 401

    s_res = client.post(
        "/api/strategy-lab/strategies",
        headers=headers,
        json={"slug": "api_strat", "name": "API Strategy", "symbol": "BTCUSD", "timeframe": "1h"},
    )
    assert s_res.status_code == 200
    v_res = client.post(
        "/api/strategy-lab/strategies/api_strat/versions",
        headers=headers,
        json={"exits": {"stop_loss_pct": 1.0, "take_profit_pct": 2.0}},
    )
    assert v_res.status_code == 200
    ver_id = v_res.json()["id"]

    bars = _bars([(100, 101, 99, 100), (100, 102, 99.5, 101), (101, 104, 100.5, 103)])
    bt = client.post(
        f"/api/strategy-lab/strategies/versions/{ver_id}/backtest",
        headers=headers,
        json={
            "symbol": "BTCUSD",
            "timeframe": "1h",
            "split": "out_of_sample",
            "bars": bars,
            "indicator_signals": [{"confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break"}],
        },
    )
    assert bt.status_code == 200
    assert bt.json()["metrics"]["trade_count"] == 1

    ap = client.post(
        f"/api/strategy-lab/strategies/versions/{ver_id}/approve",
        headers=headers,
        json={"approved_by": "tester"},
    )
    assert ap.status_code == 200
    assert ap.json()["status"] == "approved"
