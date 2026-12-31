from contextlib import contextmanager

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
    closed = (await api.place_manual_trial_order(sell))["position"]
    restarted = PaperTrialDesk(trial.storage_file, db_key="phase2_trial")
    monkeypatch.setattr(api, "trial_desk", restarted)
    assert (await api.place_manual_trial_order(buy))["position"] == position
    assert (await api.place_manual_trial_order(sell))["position"] == closed
    assert len(restarted.positions) == 1
    with pytest.raises(HTTPException) as error:
        await api.place_manual_trial_order(buy.model_copy(update={"quantity": 3}))
    assert error.value.status_code == 409
