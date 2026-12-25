"""Tests for Strategy Lab Phase 7 daily reports, reconciliation, scheduling, and dedup."""

import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.strategy_lab import LabError, Store, creator
from core.strategy_lab.paper import create_account, execute_paper_order
from core.strategy_lab.reporting import (
    generate_daily_report,
    get_report,
    is_market_close_due,
    list_activity_log,
    list_reports,
    mark_report_delivered,
)
from core.strategy_lab.strategies import (
    approve_strategy_version,
    create_strategy,
    create_strategy_version,
    run_backtest,
)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "lab")


def _utc(hour=16, minute=0):
    return datetime(2026, 12, 22, hour, minute, 0, tzinfo=timezone.utc)


def test_market_close_scheduling():
    assert is_market_close_due(_utc(15, 29), "15:30") is False
    assert is_market_close_due(_utc(15, 30), "15:30") is True
    assert is_market_close_due(_utc(16, 0), "15:30") is True


def test_daily_report_reconciles_separates_backtests_and_warns_small_sample(store):
    now = _utc(16, 0)
    create_account(store, slug="alpha", name="Alpha", execution_enabled=True)
    from core.strategy_lab.indicators import create_indicator, create_version
    from core.strategy_lab.validation import register_indicator_engine
    register_indicator_engine(
        "reports_test_engine",
        lambda b, _p: {"signals": [{"bar_time": b[0]["time"], "confirmed_at": b[0]["time"], "direction": "bullish", "signal_kind": "break"}]},
    )
    create_indicator(store, slug="reports_exact", name="Reports Exact", fidelity="exact", status="verified")
    iv = create_version(
        store, "reports_exact", parameters={}, formula_spec={"engine": "reports_test_engine"},
        fidelity="exact", status="verified", open_questions=[],
    )
    create_strategy(store, slug="s1", name="Strat 1")
    sv = create_strategy_version(store, "s1", indicator_version_id=iv["id"])
    bars = [
        {"time": (now - timedelta(hours=3 - i)).isoformat(), "open": 100, "high": 103 if i >= 2 else 101, "low": 99, "close": 101, "volume": 10}
        for i in range(4)
    ]
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    approve_strategy_version(store, sv["id"], approved_by="tester")

    # One filled buy + one rejected buy (stale quote)
    execute_paper_order(
        store, "alpha", execution_key="r1", symbol="BTCUSD", side="buy",
        qty=10, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig1",
        strategy_version_id=sv["id"], now=now,
    )
    execute_paper_order(
        store, "alpha", execution_key="r2", symbol="BTCUSD", side="buy",
        qty=10, price=100.0, quote_time=(now - timedelta(hours=2)).isoformat(),
        source_kind="strategy_version", source_ref="sig2",
        strategy_version_id=sv["id"], now=now,
    )

    # Monitoring unavailable check
    creator.create_profile(store, "tradingtalkss")
    creator.check_profile(store, "tradingtalkss", now=now)

    # Too early when require_market_close=True
    with pytest.raises(LabError, match="market_not_closed"):
        generate_daily_report(
            store, report_date="2026-12-22", market_close_utc="15:30",
            require_market_close=True, now=_utc(14, 0),
        )

    rep = generate_daily_report(
        store,
        report_date="2026-12-22",
        market_close_utc="15:30",
        prices_by_symbol={"BTCUSD": 110.0},
        require_market_close=True,
        now=now,
    )
    assert rep["duplicate"] is False
    payload = rep["payload"]
    fwd = payload["forward_paper"]
    assert fwd["total_filled_orders"] == 1
    assert fwd["total_skipped_orders"] == 1
    assert fwd["skipped_by_reason"]["stale_quote"] == 1
    assert fwd["small_sample_warning"] is True
    assert fwd["total_unrealized_pnl"] > 0
    # Historical backtests separated from forward paper accounts
    assert len(payload["historical_backtests"]) == 1
    assert payload["historical_backtests"][0]["split"] == "out_of_sample"
    # Monitoring failure/unavailable reported clearly
    assert payload["monitoring"]["unavailable_checks"] == 1
    assert payload["monitoring"]["missed_or_no_check"] is False

    # Duplicate delivery prevention
    dup = generate_daily_report(store, report_date="2026-12-22", market_close_utc="15:30", now=now)
    assert dup["duplicate"] is True and dup["id"] == rep["id"]

    # Delivery tracking & activity log
    delivered = mark_report_delivered(store, rep["id"])
    assert delivered["status"] == "delivered"
    assert get_report(store, rep["id"])["status"] == "delivered"
    assert len(list_reports(store)) == 1
    assert len(list_activity_log(store)) == 1


def test_migration_from_v6_and_rollback(tmp_path):
    root = tmp_path / "upgrade_v7"
    s = Store(root)
    with sqlite3.connect(str(s.path)) as db:
        db.execute("DROP TABLE strategy_activity_log")
        db.execute("DROP TABLE strategy_reports")
        db.execute("UPDATE _meta SET value='6' WHERE key='schema_version'")

    upgraded = Store(root)
    with sqlite3.connect(str(upgraded.path)) as db:
        assert db.execute("SELECT value FROM _meta WHERE key='schema_version'").fetchone() == ("7",)

    upgraded.rollback()
    with sqlite3.connect(str(upgraded.path)) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()

    s2 = Store(tmp_path / "pop_v7")
    generate_daily_report(s2, report_date="2026-12-22")
    with pytest.raises(LabError, match="not_empty"):
        s2.rollback()


def test_python_s_import_and_no_trading_imports():
    proc = subprocess.run(
        [sys.executable, "-S", "-c", "import core.strategy_lab.reporting"],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr

    before = set(sys.modules)
    import core.strategy_lab.reporting as mod  # noqa: F401
    for name in set(sys.modules) - before:
        assert not name.startswith("core.intraday")
        assert not name.startswith("core.paper_trading")
        assert not name.startswith("api.")


def test_api_auth_and_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "api_rep"))
    monkeypatch.setenv("APP_API_KEY", "test-secret-key")
    from core import auth
    monkeypatch.setattr(auth, "CONFIG_FILE", tmp_path / "no_auth_config.json")
    monkeypatch.setattr(auth, "_api_key", None, raising=False)
    monkeypatch.setattr(auth, "_runtime_key", None, raising=False)

    from api import strategy_lab_reports
    app = FastAPI()
    app.include_router(strategy_lab_reports.router)
    client = TestClient(app)
    headers = {"X-API-Key": "test-secret-key"}

    assert client.get("/api/strategy-lab/reports").status_code == 401
    r = client.post(
        "/api/strategy-lab/reports/daily",
        headers=headers,
        json={"report_date": "2026-12-22"},
    )
    assert r.status_code == 200
    assert r.json()["duplicate"] is False
    rid = r.json()["id"]
    assert client.post(f"/api/strategy-lab/reports/{rid}/delivered", headers=headers).json()["status"] == "delivered"
    assert len(client.get("/api/strategy-lab/reports/activity", headers=headers).json()) == 1
