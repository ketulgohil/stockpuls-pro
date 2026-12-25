"""Tests for Strategy Lab Phase 6 isolated paper portfolios, call lifecycle, and safety gates."""

import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.strategy_lab import LabError, Store
from core.strategy_lab.paper import (
    LIVE_EXECUTION_ENABLED,
    amend_call,
    cancel_call,
    create_account,
    create_call,
    execute_paper_order,
    expire_calls,
    get_account,
    get_call,
    migrate_manual_account_copy,
    reconcile_account,
    set_execution_enabled,
    set_paused,
)
from core.strategy_lab.indicators import create_indicator, create_version, seed_agp123r
from core.strategy_lab.validation import register_indicator_engine


def _create_approved_strategy_version(store, slug, bars):
    engine_name = f"paper_test_engine_{slug}"
    register_indicator_engine(
        engine_name,
        lambda b, _p: {"signals": [{"bar_time": b[0]["time"], "confirmed_at": b[0]["time"], "direction": "bullish", "signal_kind": "break"}]},
    )
    create_indicator(store, slug=engine_name, name=engine_name, fidelity="exact", status="verified")
    iv = create_version(
        store,
        engine_name,
        parameters={},
        formula_spec={"engine": engine_name},
        fidelity="exact",
        status="verified",
        open_questions=[],
    )
    create_strategy(store, slug=slug, name=f"Strat {slug}")
    sv = create_strategy_version(store, slug, indicator_version_id=iv["id"])
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    return approve_strategy_version(store, sv["id"], approved_by="tester")
from core.strategy_lab.strategies import (
    approve_strategy_version,
    create_strategy,
    create_strategy_version,
    deprecate_strategy_version,
    run_backtest,
)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "lab")


def _utc(offset_seconds=0):
    return datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=offset_seconds)


def test_no_live_execution_path():
    assert LIVE_EXECUTION_ENABLED is False


def test_migrate_manual_account_copy_and_reconcile(store):
    snapshot = {
        "currency": "INR",
        "cash": 75_000.0,
        "positions": [
            {"symbol": "RELIANCE", "qty": 10, "avg_price": 2500.0},
        ],
    }
    res = migrate_manual_account_copy(store, snapshot)
    assert res["migrated"] is True
    assert res["reconciled"] is True
    assert res["expected_cost_basis"] == 25_000.0
    assert res["actual_cost_basis"] == 25_000.0

    # Idempotent repeat migration
    again = migrate_manual_account_copy(store, snapshot)
    assert again["migrated"] is False
    assert again["reconciled"] is True

    rec = reconcile_account(store, "manual-copy")
    assert rec["cash"] == 75_000.0
    assert rec["book_equity"] == 100_000.0
    assert rec["position_count"] == 1


def test_two_portfolios_trade_same_symbol_isolated(store):
    now = _utc()
    migrate_manual_account_copy(
        store,
        {"cash": 80_000.0, "positions": [{"symbol": "BTCUSD", "qty": 1, "avg_price": 20_000.0}]},
    )
    a1 = create_account(store, slug="alpha", name="Alpha", execution_enabled=True)
    a2 = create_account(store, slug="beta", name="Beta", execution_enabled=True)

    bars = [
        {"time": _utc(-3600 * (3 - i)).isoformat(), "open": 100, "high": 103 if i >= 2 else 101, "low": 99, "close": 101, "volume": 10}
        for i in range(4)
    ]
    sv = _create_approved_strategy_version(store, "s1", bars)

    o1 = execute_paper_order(
        store, "alpha", execution_key="k1", symbol="BTCUSD", side="buy",
        qty=100, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-1",
        strategy_version_id=sv["id"], now=now,
    )
    o2 = execute_paper_order(
        store, "beta", execution_key="k1", symbol="BTCUSD", side="buy",
        qty=50, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-2",
        strategy_version_id=sv["id"], now=now,
    )
    assert o1["status"] == "filled" and o2["status"] == "filled"
    assert get_account(store, "alpha")["positions"][0]["qty"] == 100
    assert get_account(store, "beta")["positions"][0]["qty"] == 50
    # Manual copy untouched
    assert get_account(store, "manual-copy")["positions"][0]["qty"] == 1
    assert get_account(store, "manual-copy")["cash"] == 80_000.0


def test_call_amend_cancel_expiry_and_late_discovery(store):
    call = create_call(
        store,
        symbol="TCS",
        direction="bullish",
        published_at=_utc(-600).isoformat(),
        discovered_at=_utc(-300).isoformat(),
        expires_at=_utc(600).isoformat(),
        entry_price=4000.0,
        stop_price=3900.0,
        target_price=4200.0,
        creator="tradingtalkss",
    )
    amended = amend_call(store, call["id"], event_time=_utc(-100).isoformat(), target_price=4300.0, note="raised")
    assert amended["status"] == "amended"
    assert amended["target_price"] == 4200.0  # original row preserved
    assert len(amended["updates"]) == 1

    cancelled = cancel_call(store, call["id"], event_time=_utc(-50).isoformat(), note="setup invalidated")
    assert cancelled["status"] == "cancelled"
    assert len(cancelled["updates"]) == 2

    create_account(store, slug="calls", name="Calls", execution_enabled=True)
    rej = execute_paper_order(
        store, "calls", execution_key="c1", symbol="TCS", side="buy",
        qty=1, price=4000.0, quote_time=_utc().isoformat(),
        source_kind="direct_call", source_ref=call["id"], now=_utc(),
    )
    assert rej["status"] == "rejected"
    assert rej["reject_reason"] == "call_cancelled"

    # Late discovery call must never fill retrospectively
    late = create_call(
        store,
        symbol="INFY",
        direction="bullish",
        published_at=_utc(-7200).isoformat(),
        discovered_at=_utc(100).isoformat(),
        expires_at=_utc(-60).isoformat(),
        creator="tradingtalkss",
    )
    rej_late = execute_paper_order(
        store, "calls", execution_key="c2", symbol="INFY", side="buy",
        qty=1, price=1500.0, quote_time=_utc(100).isoformat(),
        source_kind="direct_call", source_ref=late["id"], now=_utc(100),
    )
    assert rej_late["status"] == "rejected"
    assert rej_late["reject_reason"] == "late_discovery"

    assert expire_calls(store, now=_utc(200)) == 1
    assert get_call(store, late["id"])["status"] == "expired"


def test_gates_stale_quote_pause_risk_and_idempotency(store):
    now = _utc()
    create_account(store, slug="guarded", name="Guarded", execution_enabled=False)

    # Execution disabled by default
    r1 = execute_paper_order(
        store, "guarded", execution_key="g1", symbol="ABC", side="buy",
        qty=10, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", now=now,
    )
    assert r1["reject_reason"] == "execution_disabled"

    # Duplicate execution_key returns existing order without re-executing
    dup = execute_paper_order(
        store, "guarded", execution_key="g1", symbol="ABC", side="buy",
        qty=10, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", now=now,
    )
    assert dup["duplicate"] is True and dup["id"] == r1["id"]

    set_execution_enabled(store, "guarded", True)
    # Stale quote rejected
    r2 = execute_paper_order(
        store, "guarded", execution_key="g2", symbol="ABC", side="buy",
        qty=10, price=100.0, quote_time=_utc(-3600).isoformat(),
        source_kind="strategy_version", source_ref="s", now=now,
    )
    assert r2["reject_reason"] == "stale_quote"

    # Unapproved strategy version rejected
    r3 = execute_paper_order(
        store, "guarded", execution_key="g3", symbol="ABC", side="buy",
        qty=10, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s",
        strategy_version_id="unapproved-id", now=now,
    )
    assert r3["reject_reason"] == "approval_required"

    # Paused account rejects new buys
    set_paused(store, "guarded", True)
    r4 = execute_paper_order(
        store, "guarded", execution_key="g4", symbol="ABC", side="buy",
        qty=10, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", now=now,
    )
    assert r4["reject_reason"] == "account_paused"

    # Strict boolean validation (no bool("false") coercion)
    with pytest.raises(LabError, match="invalid_input"):
        set_execution_enabled(store, "guarded", "false")
    with pytest.raises(LabError, match="invalid_input"):
        set_paused(store, "guarded", "false")


def test_deprecated_unresolved_and_hash_mismatch_rejected(store):
    now = _utc()
    create_account(store, slug="strict", name="Strict", execution_enabled=True)
    bars = [
        {"time": _utc(-3600 * (3 - i)).isoformat(), "open": 100, "high": 103 if i >= 2 else 101, "low": 99, "close": 101, "volume": 10}
        for i in range(4)
    ]
    approved = _create_approved_strategy_version(store, "s_strict", bars)

    # Config hash mismatch rejected
    mismatch = execute_paper_order(
        store, "strict", execution_key="h1", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-hash",
        strategy_version_id=approved["id"],
        expected_config_hash="0" * 64,
        now=now,
    )
    assert mismatch["status"] == "rejected"
    assert mismatch["reject_reason"] == "config_hash_mismatch"

    # Deprecated approved version rejected
    deprecate_strategy_version(store, approved["id"], reason="Retired")
    dep = execute_paper_order(
        store, "strict", execution_key="h2", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-dep",
        strategy_version_id=approved["id"],
        now=now,
    )
    assert dep["status"] == "rejected"
    assert dep["reject_reason"] == "approval_deprecated"

    # Tampered approved status backed by unresolved AGP123R open_questions is STILL rejected
    seeded = seed_agp123r(store)
    sv_agp = create_strategy_version(store, "s_strict", indicator_version_id=seeded["version"]["id"])
    with sqlite3.connect(str(store.path)) as db:
        db.execute("UPDATE strategy_versions SET status='approved' WHERE id=?", (sv_agp["id"],))
    blocked = execute_paper_order(
        store, "strict", execution_key="h3", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-agp",
        strategy_version_id=sv_agp["id"],
        now=now,
    )
    assert blocked["status"] == "rejected"
    assert blocked["reject_reason"] == "open_questions_unresolved"


def test_migration_from_v5_and_rollback(tmp_path):
    root = tmp_path / "upgrade_v6"
    s = Store(root)
    with sqlite3.connect(str(s.path)) as db:
        for t in ("strategy_activity_log", "strategy_reports", "stock_call_updates", "stock_calls", "paper_orders", "paper_positions", "paper_accounts"):
            db.execute(f"DROP TABLE {t}")
        db.execute("UPDATE _meta SET value='5' WHERE key='schema_version'")

    upgraded = Store(root)
    with sqlite3.connect(str(upgraded.path)) as db:
        ver = db.execute("SELECT value FROM _meta WHERE key='schema_version'").fetchone()
        assert ver is not None and int(ver[0]) >= 6

    upgraded.rollback()
    with sqlite3.connect(str(upgraded.path)) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

    s2 = Store(tmp_path / "pop_v6")
    create_account(s2, slug="keep", name="Keep")
    with pytest.raises(LabError, match="not_empty"):
        s2.rollback()


def test_python_s_import_and_no_trading_imports():
    proc = subprocess.run(
        [sys.executable, "-S", "-c", "import core.strategy_lab.paper"],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr

    before = set(sys.modules)
    import core.strategy_lab.paper as mod  # noqa: F401
    for name in set(sys.modules) - before:
        assert not name.startswith("core.intraday")
        assert not name.startswith("core.paper_trading")
        assert not name.startswith("api.")


def test_api_auth_and_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "api_paper"))
    monkeypatch.setenv("APP_API_KEY", "test-secret-key")
    from core import auth
    monkeypatch.setattr(auth, "CONFIG_FILE", tmp_path / "no_auth_config.json")
    monkeypatch.setattr(auth, "_api_key", None, raising=False)
    monkeypatch.setattr(auth, "_runtime_key", None, raising=False)

    from api import strategy_lab_paper
    app = FastAPI()
    app.include_router(strategy_lab_paper.router)
    client = TestClient(app)
    headers = {"X-API-Key": "test-secret-key"}

    assert client.get("/api/strategy-lab/paper/accounts").status_code == 401
    res = client.post(
        "/api/strategy-lab/paper/accounts",
        headers=headers,
        json={"slug": "api_acct", "name": "API Account"},
    )
    assert res.status_code == 200
    assert res.json()["execution_enabled"] is False
    bad_exec = client.post(
        "/api/strategy-lab/paper/accounts/api_acct/execution",
        headers=headers,
        json={"enabled": "false"},
    )
    assert bad_exec.status_code == 422
    bad_pause = client.post(
        "/api/strategy-lab/paper/accounts/api_acct/pause",
        headers=headers,
        json={"paused": "false"},
    )
    assert bad_pause.status_code == 422
    rec = client.get("/api/strategy-lab/paper/accounts/api_acct/reconcile", headers=headers)
    assert rec.status_code == 200
    assert rec.json()["live_execution_enabled"] is False
    assert rec.json()["reconciled"] is True
