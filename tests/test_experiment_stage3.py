import csv
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.experiment import router
from core.auth import get_api_key
from core.experiment.demo import seed_demo_database
from core.experiment.engine import ExperimentEngine
from core.experiment.ledger import ExperimentLedger, LedgerError
from core.trader_core.calendar import IST


NOW = datetime(2026, 12, 16, 10, tzinfo=IST)
ROOT = "/api/experiment/"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("EXPERIMENT_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("EXPERIMENT_ALERT_LOG", str(tmp_path / "alerts"))
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.fixture
def ledger(tmp_path):
    db = ExperimentLedger(str(tmp_path / "test.db"))
    db.ensure_account("exp-v1", now=NOW)
    yield db
    db.close()


def trade(db, side="BUY", position_id=None):
    at = NOW if side == "BUY" else NOW + timedelta(minutes=10)
    fields = dict(strategy_version="exp-v1", session_date=NOW.date().isoformat(),
                  symbol="TCS", bar_start=at.isoformat(), action="ENTRY" if side == "BUY" else "EXIT",
                  status="ORDER_PLACED" if side == "BUY" else "TRIGGERED", now=at)
    decision, created = db.record_decision(**fields)
    assert created and db.record_decision(**fields) == (decision, False)
    order = db.create_order(symbol="TCS", side=side, quantity=10, reference_price=100,
                            position_id=position_id, decision_id=decision, now=at)
    args = dict(quantity=10, price=100 if side == "BUY" else 110, fees=2,
                filled_at=at + timedelta(seconds=1), fill_key=side)
    fill, created = db.record_fill(order["order_id"], **args)
    assert created and db.record_fill(order["order_id"], **args) == (fill, False)
    return fill["position_id"]


def test_missing_database_remains_missing(client, tmp_path):
    headers = {"X-API-Key": get_api_key()}
    for endpoint in ["status", "today", "portfolio", "decisions", "performance", "controls", "export"]:
        assert client.get(ROOT + endpoint).status_code == 401
        assert client.get(ROOT + endpoint, headers=headers).status_code == 200
    assert not (tmp_path / "test.db").exists()


def test_reads_and_linked_exports(client, ledger):
    headers = {"X-API-Key": get_api_key()}
    trade(ledger, "SELL", trade(ledger))
    with sqlite3.connect(ledger.db_path) as conn:
        before = list(conn.iterdump())
        for _ in range(2):
            for endpoint in ["portfolio", "status", "controls", "decisions"]:
                assert client.get(ROOT + endpoint, headers=headers).status_code == 200
        data = client.get(ROOT + "today", headers=headers).json()["data"]
        assert data["summary"]["realized_pnl"] == 96
        rows = list(csv.DictReader(client.get(ROOT + "export", headers=headers).text.splitlines()))
        assert len(rows) == 2 and all(r["fill_id"] and r["decision_id"] for r in rows)
        perf = client.get(ROOT + "performance?symbol=TCS", headers=headers).json()["data"]
        assert perf["trades"][0]["quantity"] == 10
        assert perf["metrics"]["gross_pnl"] == 100 and perf["metrics"]["net_pnl"] == 96
        assert not client.get(ROOT + "performance?symbol=INFY", headers=headers).json()["data"]["trades"]
        assert before == list(conn.iterdump())


def test_streaming_export_large_journal_and_ist_dates(client, ledger):
    headers = {"X-API-Key": get_api_key()}
    trade(ledger)
    with sqlite3.connect(ledger.db_path) as conn:
        conn.executemany("""
            INSERT INTO experiment_decisions
            (decision_id, account_id, strategy_version, session_date, bar_start, symbol,
             action, status, created_at)
            VALUES (?, 'paper-experiment', 'exp-v1', '2026-12-17', ?, 'TCS',
                    'ENTRY', 'SKIPPED', ?)
        """, ((str(i), str(i), NOW.timestamp() + 86400) for i in range(5001)))
    url = ROOT + "export?"
    rows = csv.DictReader(client.get(url + "dataset=decisions", headers=headers).text.splitlines())
    assert len({r["decision_id"] for r in rows}) == 5002
    journal = client.get(url + "format=json&date=2026-12-17", headers=headers).json()["data"]
    assert len(journal["decisions"]) == 5001
    assert not any(journal[k] for k in ("positions", "orders", "trades"))
    rows = csv.DictReader(client.get(url + "dataset=all&date=2026-12-16", headers=headers).text.splitlines())
    assert {r["record"] for r in rows} == {"order", "position", "fill", "decision"}
    assert client.get(url + "date=invalid", headers=headers).status_code == 422


@pytest.mark.parametrize("endpoint,field,column", [
    ("pause-entries", "paused", "paused_entries"), ("flatten-lock", "locked", "flatten_locked")
])
def test_controls(client, ledger, endpoint, field, column):
    url = ROOT + "controls/" + endpoint
    body = {field: True, "operator": "desk", "reason": "review"}
    headers = {"X-API-Key": get_api_key()}
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json={**body, "reason": " "}, headers=headers).status_code == 422
    assert not ledger.list_controls()
    assert client.post(url, json=body, headers=headers).status_code == 200
    assert ledger.get_account()[column] and ledger.list_controls()[0]["operator"] == "desk"


def test_unresolved_blocks_next_session_and_replay_is_separate(ledger):
    trade(ledger)
    tomorrow = NOW + timedelta(days=1)
    alerts = []
    engine = ExperimentEngine(ledger, ["TCS"], clock=lambda: tomorrow, alert_sink=alerts.append)
    account = engine.start_session(tomorrow.date())
    assert "unresolved" in engine._entry_block_reason(account, tomorrow.date().isoformat())
    assert alerts[0].kind == "unresolved_positions"
    with pytest.raises(LedgerError):
        ExperimentEngine(ledger, ["TCS"], mode="replay")
    with pytest.raises(ValueError, match="replay ledger"):
        seed_demo_database(ledger.db_path)
    assert ledger.list_positions("OPEN")
