"""Phase 8 deployment, backup/restore, end-to-end fixture, and concurrency/recovery tests."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from core.strategy_lab import Store, creator
from core.strategy_lab.indicators import (
    compute_and_store_signals,
    create_indicator,
    create_version,
    seed_agp123r,
)
from core.strategy_lab.paper import (
    create_account,
    execute_paper_order,
    get_account,
    reconcile_account,
)
from core.strategy_lab.reporting import generate_daily_report
from core.strategy_lab.strategies import (
    approve_strategy_version,
    create_strategy,
    create_strategy_version,
    run_backtest,
)


def _utc(hour=16, minute=0):
    return datetime(2026, 12, 22, hour, minute, 0, tzinfo=timezone.utc)


def test_end_to_end_fixture_and_backup_restore(tmp_path):
    root = tmp_path / "e2e_lab"
    store = Store(root)
    now = _utc(16, 0)

    # 1. Creator monitoring fallback when network/auth unavailable
    creator.create_profile(store, "tradingtalkss")
    check = creator.check_profile(store, "tradingtalkss", now=now)
    assert check["status"] == "unavailable"
    assert check["manual_fallback"] is True

    # 2. Seed AGP123R indicator & compute closed-bar signals
    seeded = seed_agp123r(store)
    iv_id = seeded["version"]["id"]
    bars = [
        {
            "time": (now - timedelta(hours=20 - i)).isoformat(),
            "open": 100.0 + (i % 3),
            "high": 102.0 + (i % 3),
            "low": 99.0 + (i % 3),
            "close": 101.0 + (i % 3),
            "volume": 100.0,
        }
        for i in range(21)
    ]
    compute_and_store_signals(store, iv_id, "BTCUSD", "1h", bars)

    # 3. Create strategy, run OOS backtest with registered engine & verified data, approve
    from core.strategy_lab.validation import register_indicator_engine
    register_indicator_engine(
        "exact_e2e_engine",
        lambda b, _p: {"signals": [{"bar_time": b[0]["time"], "confirmed_at": b[0]["time"], "direction": "bullish", "signal_kind": "break"}]},
    )
    create_indicator(store, slug="e2e_verified", name="E2E Verified", fidelity="exact", status="verified")
    iv_verified = create_version(
        store,
        "e2e_verified",
        parameters={"period": 14},
        formula_spec={"engine": "exact_e2e_engine"},
        fidelity="exact",
        status="verified",
        open_questions=[],
    )
    create_strategy(store, slug="e2e_strat", name="E2E Strategy", symbol="BTCUSD", timeframe="1h")
    sv = create_strategy_version(store, "e2e_strat", indicator_version_id=iv_verified["id"])
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    approve_strategy_version(
        store, sv["id"], approved_by="ops", approval_note="E2E synthetic"
    )

    # 4. Create isolated paper account & execute one order
    create_account(store, slug="e2e_acct", name="E2E Account", execution_enabled=True)
    order = execute_paper_order(
        store, "e2e_acct", execution_key="e2e-1", symbol="BTCUSD", side="buy",
        qty=10, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-e2e",
        strategy_version_id=sv["id"], now=now,
    )
    assert order["status"] == "filled"

    # 5. Generate daily report & verify reconciliation
    rep = generate_daily_report(
        store, report_date="2026-12-22", market_close_utc="15:30",
        prices_by_symbol={"BTCUSD": 105.0}, require_market_close=True, now=now,
    )
    assert rep["payload"]["forward_paper"]["total_filled_orders"] == 1
    assert rep["payload"]["monitoring"]["unavailable_checks"] == 1
    assert rep["payload"]["historical_backtests"][0]["split"] == "out_of_sample"

    # 6. Online SQLite backup -> restore into fresh directory -> verify parity
    backup_dir = tmp_path / "restored_lab"
    backup_dir.mkdir(mode=0o700)
    backup_path = backup_dir / "imports.sqlite3"
    src = sqlite3.connect(str(store.path))
    dst = sqlite3.connect(str(backup_path))
    with dst:
        src.backup(dst)
    assert dst.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert dst.execute("SELECT value FROM _meta WHERE key='schema_version'").fetchone() == ("7",)
    src.close()
    dst.close()
    backup_path.chmod(0o600)

    restored = Store(backup_dir)
    assert reconcile_account(restored, "e2e_acct") == reconcile_account(store, "e2e_acct")


def test_simultaneous_workers_no_duplicate_trades_or_reports(tmp_path):
    root = tmp_path / "concurrent_lab"
    store = Store(root)
    now = _utc(16, 0)

    from core.strategy_lab.validation import register_indicator_engine
    register_indicator_engine(
        "concurrent_e2e_engine",
        lambda b, _p: {"signals": [{"bar_time": b[0]["time"], "confirmed_at": b[0]["time"], "direction": "bullish", "signal_kind": "break"}]},
    )
    create_indicator(store, slug="c_verified", name="C Verified", fidelity="exact", status="verified")
    iv = create_version(
        store, "c_verified", parameters={}, formula_spec={"engine": "concurrent_e2e_engine"},
        fidelity="exact", status="verified", open_questions=[],
    )
    create_strategy(store, slug="c_strat", name="Concurrent Strat")
    sv = create_strategy_version(store, "c_strat", indicator_version_id=iv["id"])
    bars = [
        {"time": (now - timedelta(hours=3 - i)).isoformat(), "open": 100, "high": 103 if i >= 2 else 101, "low": 99, "close": 101, "volume": 10}
        for i in range(4)
    ]
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    approve_strategy_version(store, sv["id"], approved_by="tester")
    create_account(store, slug="c_acct", name="Concurrent Account", execution_enabled=True)

    def place_same_order(_):
        s = Store(root)  # independent handle simulating separate worker process
        return execute_paper_order(
            s, "c_acct", execution_key="race-key-1", symbol="BTCUSD", side="buy",
            qty=10, price=100.0, quote_time=now.isoformat(),
            source_kind="strategy_version", source_ref="sig-race",
            strategy_version_id=sv["id"], now=now,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(place_same_order, range(6)))

    originals = [r for r in results if r["duplicate"] is False]
    duplicates = [r for r in results if r["duplicate"] is True]
    assert len(originals) == 1
    assert len(duplicates) == 5

    acct = get_account(store, "c_acct")
    assert len(acct["orders"]) == 1
    assert acct["positions"][0]["qty"] == 10

    # Concurrent daily report generation must produce only 1 report row
    def run_report(_):
        s = Store(root)
        return generate_daily_report(s, report_date="2026-12-22", now=now)

    with ThreadPoolExecutor(max_workers=4) as pool:
        rep_results = list(pool.map(run_report, range(4)))
    assert sum(1 for r in rep_results if r["duplicate"] is False) == 1
    assert sum(1 for r in rep_results if r["duplicate"] is True) == 3


def test_worker_restart_preserves_state_and_prevents_duplicates(tmp_path):
    root = tmp_path / "restart_lab"
    now = _utc(16, 0)
    s1 = Store(root)
    from core.strategy_lab.validation import register_indicator_engine
    register_indicator_engine(
        "restart_e2e_engine",
        lambda b, _p: {"signals": [{"bar_time": b[0]["time"], "confirmed_at": b[0]["time"], "direction": "bullish", "signal_kind": "break"}]},
    )
    create_indicator(s1, slug="r_verified", name="R Verified", fidelity="exact", status="verified")
    iv = create_version(
        s1, "r_verified", parameters={}, formula_spec={"engine": "restart_e2e_engine"},
        fidelity="exact", status="verified", open_questions=[],
    )
    create_strategy(s1, slug="r_strat", name="Restart Strat")
    sv = create_strategy_version(s1, "r_strat", indicator_version_id=iv["id"])
    bars = [
        {"time": (now - timedelta(hours=3 - i)).isoformat(), "open": 100, "high": 103 if i >= 2 else 101, "low": 99, "close": 101, "volume": 10}
        for i in range(4)
    ]
    run_backtest(s1, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    approve_strategy_version(s1, sv["id"], approved_by="tester")
    create_account(s1, slug="r_acct", name="Restart Account", execution_enabled=True)
    first = execute_paper_order(
        s1, "r_acct", execution_key="persist-1", symbol="BTCUSD", side="buy",
        qty=5, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-p1",
        strategy_version_id=sv["id"], now=now,
    )
    del s1

    # Simulated restart with brand new Store instance
    s2 = Store(root)
    replay = execute_paper_order(
        s2, "r_acct", execution_key="persist-1", symbol="BTCUSD", side="buy",
        qty=5, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-p1",
        strategy_version_id=sv["id"], now=now,
    )
    assert replay["duplicate"] is True and replay["id"] == first["id"]
    rec = reconcile_account(s2, "r_acct")
    assert rec["filled_order_count"] == 1
    assert rec["position_count"] == 1
