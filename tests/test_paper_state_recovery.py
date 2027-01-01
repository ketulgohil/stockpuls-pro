"""Read-only portfolio visibility when the authoritative store is unavailable."""

import json

import pytest
from fastapi import HTTPException


@pytest.mark.asyncio
async def test_auto_trial_outage_never_returns_successful_empty_account(tmp_path, monkeypatch):
    from api import paper_trading
    from core import state_store
    from core.intraday.paper_trial import PaperTrialDesk

    original = state_store.load_state

    def unavailable(key, **kwargs):
        if key == "paper_auto_trial":
            raise state_store.PersistenceError("quota exceeded")
        return original(key, **kwargs)

    monkeypatch.setattr(state_store, "load_state", unavailable)
    monkeypatch.setattr(
        PaperTrialDesk, "_handle_persistence_failure",
        lambda self, _exc: setattr(self, "status", "persistence_suspended"),
    )
    desk = PaperTrialDesk(str(tmp_path / "paper_auto_trial.json"), db_key="paper_auto_trial")
    monkeypatch.setattr(paper_trading, "trial_desk", desk)
    with pytest.raises(HTTPException) as error:
        await paper_trading.get_auto_trial(auth=True)
    assert error.value.status_code == 503
    assert error.value.detail["data_status"] == "unavailable"


@pytest.mark.asyncio
async def test_auto_trial_outage_shows_verified_snapshot_then_reconnects_without_resuming(
    tmp_path, monkeypatch
):
    from api import paper_trading
    from core import state_store
    from core.intraday.paper_trial import PaperTrialDesk
    from core.paper_read_snapshot import write_verified_snapshot

    path = tmp_path / "paper_auto_trial.json"
    payload = {
        "initial_capital": 1000, "cash": 900,
        "_revision": 0, "reset_generation": 1,
        "positions": [{"id": "auto-1", "symbol": "TEST", "quantity": 1,
                       "entry_price": 100, "current_price": 100,
                       "status": "OPEN"}],
    }
    assert write_verified_snapshot("auto_trial", path, payload, 0, 1)
    original = state_store.load_state
    healthy = [False]

    def load(key, **kwargs):
        if key == "paper_auto_trial":
            if not healthy[0]:
                raise state_store.PersistenceError("Neon unavailable")
            return payload
        return original(key, **kwargs)

    monkeypatch.setattr(state_store, "load_state", load)
    monkeypatch.setattr(
        PaperTrialDesk, "_handle_persistence_failure",
        lambda self, _exc: setattr(self, "status", "persistence_suspended"),
    )
    desk = PaperTrialDesk(str(path), db_key="paper_auto_trial")
    desk._execution_control.blocked = True
    monkeypatch.setattr(paper_trading, "trial_desk", desk)
    stale = await paper_trading.get_auto_trial(auth=True)
    assert stale["data_status"] == "stale"
    assert stale["positions"][0]["id"] == "auto-1"
    assert stale["execution_suspended"] is True
    healthy[0] = True
    desk._next_portfolio_probe = 0
    fresh = await paper_trading.get_auto_trial(auth=True)
    assert fresh["data_status"] == "fresh"
    assert fresh["positions"][0]["id"] == "auto-1"
    assert fresh["execution_suspended"] is True
    assert fresh["requires_reconciliation"] is True


def test_unverified_legacy_file_does_not_become_a_current_account(tmp_path):
    from core.paper_read_snapshot import read_verified_snapshot

    path = tmp_path / "paper_auto_trial.json"
    path.write_text(json.dumps({
        "initial_capital": 1000, "cash": 900, "reset_generation": 0,
        "positions": [{"id": "p1", "symbol": "TEST", "quantity": 1,
                       "entry_price": 100, "status": "OPEN"}],
    }))
    assert read_verified_snapshot("auto_trial", path) is None


def test_verified_post_commit_snapshot_survives_restart_and_rejects_tampering(tmp_path):
    from core.paper_read_snapshot import read_verified_snapshot, write_verified_snapshot

    path = tmp_path / "paper_auto_trial.json"
    payload = {
        "initial_capital": 1000, "cash": 900, "_revision": 1,
        "reset_generation": 2,
        "positions": [{"id": "p1", "symbol": "TEST", "quantity": 1,
                       "entry_price": 100, "current_price": 100,
                       "status": "OPEN"}],
    }
    assert write_verified_snapshot("auto_trial", path, payload, 1, 2)
    assert read_verified_snapshot("auto_trial", path)["payload"]["positions"][0]["id"] == "p1"
    assert read_verified_snapshot("manual_desk", path) is None
    assert not write_verified_snapshot("auto_trial", path, {**payload, "_revision": 0}, 0, 2)
    assert read_verified_snapshot("auto_trial", path)["revision"] == 1
    artifact = path.with_name(path.name + ".verified.json")
    changed = json.loads(artifact.read_text())
    changed["payload"]["positions"] = []
    artifact.write_text(json.dumps(changed))
    assert read_verified_snapshot("auto_trial", path) is None


def test_snapshot_with_incomplete_open_position_is_unavailable(tmp_path):
    from core.paper_read_snapshot import read_verified_snapshot, write_verified_snapshot

    path = tmp_path / "account.json"
    payload = {
        "initial_capital": 1000, "cash": 900, "version": 1,
        "reset_generation": 0,
        "positions": [{"id": "p1", "symbol": "TEST", "quantity": 1,
                       "entry_price": 100, "status": "OPEN"}],
    }
    write_verified_snapshot("manual_desk", path, payload, 1, 0)
    assert read_verified_snapshot("manual_desk", path) is None


@pytest.mark.asyncio
async def test_manual_portfolio_outage_reads_only_verified_manual_snapshot(tmp_path, monkeypatch):
    from api import upstox_trading
    from core.paper_read_snapshot import write_verified_snapshot
    from core.state_store import PersistenceError

    path = tmp_path / "paper_trading_portfolio.json"
    payload = {
        "initial_capital": 1000, "cash": 900, "version": 3,
        "reset_generation": 1,
        "positions": [{"id": "manual-1", "symbol": "TEST", "quantity": 1,
                       "entry_price": 100, "current_price": 100,
                       "status": "OPEN"}],
    }
    assert write_verified_snapshot("manual_desk", path, payload, 3, 1)

    async def unavailable():
        raise PersistenceError("Neon quota exhausted")

    class Desk:
        storage_file = str(path)

        def draft(self, account):
            from core.intraday.paper_trading import PaperTradingDesk
            return PaperTradingDesk(
                initial_capital=1000, storage_file=str(tmp_path / "unused.json")
            ).draft(account)

    monkeypatch.setattr(upstox_trading, "marked_manual_portfolio", unavailable)
    monkeypatch.setattr(upstox_trading, "paper_desk", Desk())
    response = await upstox_trading.get_paper_portfolio(auth=True)
    assert response["data_status"] == "stale"
    assert response["execution_suspended"] is True
    assert response["positions"][0]["id"] == "manual-1"


@pytest.mark.asyncio
async def test_manual_outage_without_verified_snapshot_is_not_empty_success(tmp_path, monkeypatch):
    from api import upstox_trading
    from core.state_store import PersistenceError

    async def unavailable():
        raise PersistenceError("Neon quota exhausted")

    monkeypatch.setattr(upstox_trading, "marked_manual_portfolio", unavailable)
    monkeypatch.setattr(
        upstox_trading, "paper_desk",
        type("Desk", (), {"storage_file": str(tmp_path / "missing.json")})(),
    )
    with pytest.raises(HTTPException) as error:
        await upstox_trading.get_paper_portfolio(auth=True)
    assert error.value.status_code == 503
