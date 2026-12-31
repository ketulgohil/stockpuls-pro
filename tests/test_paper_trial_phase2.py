from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException

from test_paper_trading_phase2 import paper_database  # noqa: F401


@pytest.fixture
def trial(paper_database, tmp_path):
    from core.intraday.paper_trial import PaperTrialDesk

    return PaperTrialDesk(tmp_path / "trial.json", db_key="phase2_trial")


def test_persistence_failure_suspends_execution(trial, monkeypatch):
    from db import database
    from core.intraday.paper_trial import PaperTrialDesk

    trial.set_enabled(True)
    original = trial.storage_file
    with open(original) as snapshot:
        committed = snapshot.read()

    @contextmanager
    def unavailable():
        raise OSError("PostgreSQL unavailable")
        yield

    with monkeypatch.context() as outage:
        outage.setattr(database, "sync_session_factory", unavailable)
        with pytest.raises(RuntimeError):
            trial.execute_buy("TCS", 2, 90, 120, entry_price=100)
    assert trial.positions == []
    with open(original) as snapshot:
        assert snapshot.read() == committed
    with pytest.raises(RuntimeError, match="suspend"):
        trial.execute_buy("TCS", 2, 90, 120, entry_price=100)

    restarted = PaperTrialDesk(original, db_key="phase2_trial")
    with pytest.raises(RuntimeError, match="suspend"):
        restarted.execute_buy("TCS", 2, 90, 120, entry_price=100)
    restarted.reconcile_and_resume()
    assert restarted.execute_buy("TCS", 2, 90, 120, entry_price=100)["status"] == "OPEN"


def test_failed_close_does_not_mutate_position_or_project_json(trial, monkeypatch, tmp_path):
    from core import state_store
    from core.intraday.paper_trial import PaperTrialDesk

    position = trial.execute_buy("TCS", 2, 90, 120, entry_price=100)
    cash = trial.cash
    with open(trial.storage_file) as snapshot:
        committed = snapshot.read()

    monkeypatch.setattr(state_store, "save_state", lambda *args, **kwargs: False)
    with pytest.raises(RuntimeError):
        trial.close_position(position["id"], exit_price=110)
    assert trial.cash == cash
    assert trial.positions[0]["status"] == "OPEN"
    with open(trial.storage_file) as snapshot:
        assert snapshot.read() == committed
    restarted = PaperTrialDesk(tmp_path / "other-worker.json", db_key="phase2_trial")
    with pytest.raises(RuntimeError, match="suspend"):
        restarted.close_position(position["id"], exit_price=110)
    assert restarted.positions[0]["status"] == "OPEN"


@pytest.mark.asyncio
async def test_trial_order_replays_after_restart(trial, monkeypatch):
    from api import paper_trading as api
    from core.intraday.paper_trial import PaperTrialDesk

    monkeypatch.setattr(api, "trial_desk", trial)
    buy = api.ManualTrialOrderRequest(
        symbol="TCS", side="BUY", quantity=2, price=100, idempotency_key="trial-buy",
    )
    sell = api.ManualTrialOrderRequest(
        symbol="TCS", side="SELL", quantity=2, price=110, idempotency_key="trial-sell",
    )
    position = (await api.place_manual_trial_order(buy))["position"]
    with pytest.raises(HTTPException, match="No open paper position"):
        await api.place_manual_trial_order(sell.model_copy(update={"quantity": 1}))
    closed = (await api.place_manual_trial_order(sell))["position"]
    restarted = PaperTrialDesk(trial.storage_file, db_key="phase2_trial")
    monkeypatch.setattr(api, "trial_desk", restarted)
    assert (await api.place_manual_trial_order(buy))["position"] == position
    assert (await api.place_manual_trial_order(sell))["position"] == closed
    assert len(restarted.positions) == 1
    with pytest.raises(HTTPException) as error:
        await api.place_manual_trial_order(buy.model_copy(update={"quantity": 3}))
    assert error.value.status_code == 409


def test_external_revision_cannot_throttle_explicit_trial_control(trial, tmp_path):
    from core.intraday.paper_trial import PaperTrialDesk

    trial.set_enabled(True)
    other = PaperTrialDesk(tmp_path / "other-worker.json", db_key="phase2_trial")
    # Keep both workers' local fingerprints inside the persistence throttle.
    # The second worker changes the authoritative revision before the first
    # worker explicitly restores its own requested control value.
    other.set_enabled(False)
    trial.set_enabled(True)
    restarted = PaperTrialDesk(tmp_path / "readback.json", db_key="phase2_trial")
    assert restarted.auto_trade_enabled is True


def test_failed_trial_persist_blocks_another_connection_before_suspension_write(
    trial, monkeypatch, tmp_path,
):
    from core import state_store
    from core.intraday.paper_trial import PaperTrialDesk

    trial.set_enabled(True)
    other = PaperTrialDesk(tmp_path / "other-worker.json", db_key="phase2_trial")
    save = state_store.save_state
    suspend = trial._execution_control.suspend
    failed = Event()
    release = Event()

    def fail_primary(key, payload, **kwargs):
        if kwargs.get("cache_path") == trial.storage_file:
            return False
        return save(key, payload, **kwargs)

    def pause_suspension():
        failed.set()
        assert release.wait(10)
        suspend()

    monkeypatch.setattr(state_store, "save_state", fail_primary)
    monkeypatch.setattr(trial._execution_control, "suspend", pause_suspension)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(trial.execute_buy, "TCS", 2, 90, 120, entry_price=100)
        try:
            assert failed.wait(5)
            with pytest.raises(RuntimeError, match="suspend"):
                other.execute_buy("TCS", 2, 90, 120, entry_price=100)
        finally:
            release.set()
            with pytest.raises(RuntimeError):
                first.result(timeout=5)


def test_trial_reconcile_refuses_state_missing_after_restart(trial, paper_database, tmp_path):
    from core.intraday.paper_trial import PaperTrialDesk
    from db.models import AppStateRecord
    from sqlalchemy import delete

    trial.set_enabled(True)
    trial._execution_control.suspend()
    with paper_database.begin() as session:
        session.execute(delete(AppStateRecord).filter_by(namespace="data_json", key="phase2_trial"))
    restarted = PaperTrialDesk(tmp_path / "other-worker.json", db_key="phase2_trial")
    with pytest.raises(RuntimeError, match="missing"):
        restarted.reconcile_and_resume()
    assert restarted.execution_suspended
