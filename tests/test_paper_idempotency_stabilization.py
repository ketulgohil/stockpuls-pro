import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from test_paper_trading_phase2 import (  # noqa: F401
    buy_request, manual_desk, paper_database,
)


@pytest.fixture
def trial(paper_database, tmp_path):
    from core.intraday.paper_trial import PaperTrialDesk

    return PaperTrialDesk(tmp_path / "trial.json", db_key="paper_idempotency_trial")


def test_missing_or_invalid_idempotency_keys_rejected_with_422():
    from core.auth import get_api_key
    from main import app

    client = TestClient(app)
    headers = {"X-API-Key": get_api_key()}
    buy = {
        "symbol": "RELIANCE", "quantity": 10,
        "stop_loss": 2400.0, "target": 2600.0, "entry_price": 2500.0,
    }
    close = {"exit_price": 2500.0, "reason": "MANUAL"}
    trial_order = {"symbol": "RELIANCE", "side": "BUY", "quantity": 1, "price": 2500.0}

    assert client.post("/api/upstox/paper/order", json=buy, headers=headers).status_code == 422
    assert client.post("/api/upstox/paper/order", json={**buy, "idempotency_key": ""}, headers=headers).status_code == 422
    assert client.post(
        "/api/upstox/paper/order", json={**buy, "idempotency_key": "x" * 129}, headers=headers,
    ).status_code == 422

    assert client.post("/api/upstox/paper/close/pos_1", json=close, headers=headers).status_code == 422
    assert client.post(
        "/api/upstox/paper/close/pos_1", json={**close, "idempotency_key": ""}, headers=headers,
    ).status_code == 422

    assert client.post("/api/paper/auto-trial/order", json=trial_order, headers=headers).status_code == 422
    assert client.post(
        "/api/paper/auto-trial/order", json={**trial_order, "idempotency_key": ""}, headers=headers,
    ).status_code == 422


@pytest.mark.asyncio
async def test_auto_trade_scan_supplies_required_idempotency_key(monkeypatch):
    from api import paper_trading

    captured = []
    seen_scan_ids = []

    async def load_account(for_execution=False):
        return {"auto_trade_enabled": True, "auto_trade_config": {}}

    async def scan(_engine, execute, scan_id=None):
        seen_scan_ids.append(scan_id)
        await execute(
            symbol="TEST", quantity=1, stop_loss=90, target=110,
            idempotency_key="auto-trade:test-scan-order",
        )
        return 1

    async def execute_order(request, auth):
        captured.append((request, auth))

    monkeypatch.setattr(paper_trading.repo, "load_manual_account", load_account)
    monkeypatch.setattr(paper_trading.paper_desk, "project_account", lambda _account: None)
    monkeypatch.setattr(paper_trading.paper_desk, "auto_trade_scan", scan)
    monkeypatch.setattr(paper_trading, "execute_paper_order", execute_order)

    response = await paper_trading.auto_trade_scan_now(
        auth=True, scan_id="2026-12-31T09:20:00Z",
    )

    assert response["data"]["executed"] == 1
    assert len(captured) == 1
    assert captured[0][0].idempotency_key.startswith("auto-trade:")
    assert captured[0][1] is True
    assert seen_scan_ids == ["2026-12-31T09:20:00Z"]


@pytest.mark.asyncio
async def test_manual_order_same_key_replays_once_and_conflict_is_409(manual_desk):
    api, desk, _ = manual_desk
    request = buy_request(api, idempotency_key="stab-buy-replay")

    first = await api.execute_paper_order(request)
    replay = await api.execute_paper_order(request)

    assert first["duplicate"] is False
    assert replay["duplicate"] is True
    assert replay["position"] == first["position"]
    assert desk.cash == 798
    assert len(desk.positions) == 1
    assert len(await api.paper_repo.get_orders()) == 1
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == 798

    with pytest.raises(HTTPException) as conflict:
        await api.execute_paper_order(buy_request(api, idempotency_key="stab-buy-replay", target=125))
    assert conflict.value.status_code == 409
    assert len(await api.paper_repo.get_orders()) == 1
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == 798


@pytest.mark.asyncio
async def test_concurrent_manual_orders_with_same_key_cannot_duplicate(manual_desk):
    api, desk, _ = manual_desk
    request = buy_request(api, idempotency_key="stab-buy-concurrent")

    results = await asyncio.gather(*[api.execute_paper_order(request) for _ in range(5)])

    assert sum(not result["duplicate"] for result in results) == 1
    assert sum(result["duplicate"] for result in results) == 4
    assert {result["position"]["id"] for result in results} == {results[0]["position"]["id"]}
    assert desk.cash == 798
    assert len(desk.positions) == 1
    assert len(await api.paper_repo.get_orders()) == 1
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == 798


@pytest.mark.asyncio
async def test_manual_close_same_key_replays_once_and_conflict_is_409(manual_desk):
    api, desk, quote = manual_desk
    buy = await api.execute_paper_order(
        buy_request(api, idempotency_key="stab-close-buy"),
    )
    quote.update(last_price=110, bid=109.95, ask=110.05)
    position_id = buy["position"]["id"]
    request = api.PaperCloseRequest(idempotency_key="stab-close-replay")

    first = await api.close_paper_position(position_id, request)
    replay = await api.close_paper_position(position_id, request)

    assert first["duplicate"] is False
    assert replay["duplicate"] is True
    assert replay["position"] == first["position"]
    assert desk.cash == pytest.approx(1015.80)
    assert len(await api.paper_repo.get_orders()) == 2
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == pytest.approx(1015.80)

    with pytest.raises(HTTPException) as conflict:
        await api.close_paper_position(
            position_id,
            api.PaperCloseRequest(idempotency_key="stab-close-replay", exit_price=111.0),
        )
    assert conflict.value.status_code == 409
    assert len(await api.paper_repo.get_orders()) == 2
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == pytest.approx(1015.80)


@pytest.mark.asyncio
async def test_concurrent_manual_closes_with_same_key_cannot_duplicate(manual_desk):
    api, desk, quote = manual_desk
    buy = await api.execute_paper_order(
        buy_request(api, idempotency_key="stab-close-concurrent-buy"),
    )
    quote.update(last_price=110, bid=109.95, ask=110.05)
    request = api.PaperCloseRequest(idempotency_key="stab-close-concurrent")

    results = await asyncio.gather(*[
        api.close_paper_position(buy["position"]["id"], request) for _ in range(5)
    ])

    assert sum(not result["duplicate"] for result in results) == 1
    assert sum(result["duplicate"] for result in results) == 4
    assert {result["position"]["status"] for result in results} == {"CLOSED"}
    assert desk.cash == pytest.approx(1015.80)
    assert len(await api.paper_repo.get_orders()) == 2
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == pytest.approx(1015.80)


@pytest.mark.asyncio
async def test_trial_order_same_key_replays_once_and_conflict_is_409(trial, monkeypatch):
    from api import paper_trading as api

    monkeypatch.setattr(api, "trial_desk", trial)
    trial.set_enabled(True)
    request = api.ManualTrialOrderRequest(
        symbol="TCS", side="BUY", quantity=2, price=100,
        idempotency_key="stab-trial-replay",
    )

    first = await api.place_manual_trial_order(request)
    replay = await api.place_manual_trial_order(request)

    assert first["duplicate"] is False
    assert replay["duplicate"] is True
    assert replay["position"] == first["position"]
    assert trial.cash == trial.initial_capital - 200
    assert len(trial.positions) == 1

    with pytest.raises(HTTPException) as conflict:
        await api.place_manual_trial_order(request.model_copy(update={"quantity": 3}))
    assert conflict.value.status_code == 409
    assert trial.cash == trial.initial_capital - 200
    assert len(trial.positions) == 1


def test_concurrent_trial_orders_with_same_key_cannot_duplicate(trial, monkeypatch):
    from api import paper_trading as api

    monkeypatch.setattr(api, "trial_desk", trial)
    trial.set_enabled(True)
    request = api.ManualTrialOrderRequest(
        symbol="TCS", side="BUY", quantity=2, price=100,
        idempotency_key="stab-trial-concurrent",
    )

    def place(_):
        return asyncio.run(api.place_manual_trial_order(request))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(place, range(4)))

    assert sum(not result["duplicate"] for result in results) == 1
    assert sum(result["duplicate"] for result in results) == 3
    assert {result["position"]["id"] for result in results} == {results[0]["position"]["id"]}
    assert trial.cash == trial.initial_capital - 200
    assert len(trial.positions) == 1


def test_auto_trade_key_is_stable_and_scoped_to_scan_and_order():
    from core.intraday.paper_trading import auto_trade_idempotency_key

    signal = {"type": "ORB", "direction": "UP", "stop_loss": 98, "target": 104}
    key = auto_trade_idempotency_key("2026-12-31T09:20:00+00:00", "TCS", "BUY", signal)

    assert key == auto_trade_idempotency_key(
        "2026-12-31T09:20:00+00:00", "tcs", "buy", dict(signal),
    )
    assert key != auto_trade_idempotency_key(
        "2026-12-31T09:25:00+00:00", "TCS", "BUY", signal,
    )
    assert key != auto_trade_idempotency_key(
        "2026-12-31T09:20:00+00:00", "INFY", "BUY", signal,
    )
    assert key != auto_trade_idempotency_key(
        "2026-12-31T09:20:00+00:00", "TCS", "BUY", {**signal, "target": 105},
    )


@pytest.mark.asyncio
async def test_auto_buy_passes_same_key_across_desk_instances(tmp_path):
    from core.intraday.paper_trading import PaperTradingDesk

    signal = {"type": "ORB", "direction": "UP", "stop_loss": 98, "target": 104}
    keys = []

    async def execute(**order):
        keys.append(order["idempotency_key"])

    for _ in range(2):
        desk = PaperTradingDesk(initial_capital=1000, storage_file=str(tmp_path / "desk.json"))
        desk.cash = 1000
        await desk._execute_auto_buy(
            "TCS", signal, {"position_size_pct": 0.15},
            {"TCS": {"last_price": 100}}, execute=execute,
            scan_id="2026-12-31T09:20:00+00:00",
        )

    assert len(keys) == 2
    assert keys[0] == keys[1]


@pytest.mark.asyncio
async def test_default_scan_retries_reuse_stable_session_identity(tmp_path, monkeypatch):
    from core.intraday.orb import ORBScanner
    from core.intraday.paper_trading import PaperTradingDesk

    monkeypatch.setattr(
        ORBScanner, "scan_all",
        lambda self, engine: [{
            "symbol": "TCS", "direction": "UP", "type": "ORB",
            "stop_loss": 90, "target": 120,
        }],
    )

    class Engine:
        def get_latest_quotes(self):
            return {"TCS": {
                "last_price": 100, "bid": 99.95, "ask": 100.05, "volume": 1000,
                "last_trade_time": datetime.now(timezone.utc).isoformat(),
            }}

        def metadata(self):
            return {"session_date": "2026-12-31"}

    desk = PaperTradingDesk(initial_capital=1000, storage_file=str(tmp_path / "default-scan.json"))
    desk.auto_trade_enabled = True
    desk.auto_trade_config = {
        "signal_sources": ["orb"], "min_confluence_score": 7,
        "max_positions": 5, "position_size_pct": 0.15,
    }
    keys = []

    async def execute(**order):
        keys.append(order["idempotency_key"])

    await desk.auto_trade_scan(Engine(), execute=execute)
    await desk.auto_trade_scan(Engine(), execute=execute)

    assert len(keys) == 2
    assert keys[0] == keys[1]


def test_scan_identity_survives_engine_restart_within_same_session():
    from core.intraday.paper_trading import stable_scan_id

    class Engine:
        def __init__(self, started_at):
            self.started_at = started_at

    first = Engine(datetime(2026, 12, 31, 9, 15, tzinfo=timezone.utc))
    restarted = Engine(datetime(2026, 12, 31, 10, 5, tzinfo=timezone.utc))

    assert stable_scan_id(first) == stable_scan_id(restarted) == "session:2026-12-31"


@pytest.mark.asyncio
async def test_real_scan_replay_uses_generated_key_and_creates_one_position(
    manual_desk, monkeypatch,
):
    from core.intraday.orb import ORBScanner

    api, desk, _ = manual_desk
    submitted_keys = []
    responses = []
    scan_calls = []

    async def execute_order(**order):
        request = api.PaperOrderRequest(**order)
        submitted_keys.append(request.idempotency_key)
        response = await api.execute_paper_order(request, auth=True)
        responses.append(response)
        return response

    monkeypatch.setattr(
        ORBScanner, "scan_all",
        lambda self, engine: (
            scan_calls.append(engine) or [{
                "symbol": "TCS", "direction": "UP", "type": "ORB",
                "stop_loss": 95, "target": 120,
            }]
        ),
    )
    desk.auto_trade_enabled = True
    desk.auto_trade_config = {
        "signal_sources": ["orb"], "min_confluence_score": 7,
        "max_positions": 5, "position_size_pct": 0.15,
    }
    desk.risk_config["max_exposure_per_instrument_pct"] = 80
    first = await desk.auto_trade_scan(
        api.upstox_engine, execute=execute_order, scan_id="2026-12-31T09:20:00Z",
    )
    from core.intraday.paper_trading import PaperTradingDesk
    restarted_desk = PaperTradingDesk(
        initial_capital=1000, storage_file=str(desk.storage_file) + ".restart",
        authoritative=True,
    )
    restarted_desk.auto_trade_enabled = True
    restarted_desk.auto_trade_config = desk.auto_trade_config
    restarted_desk.risk_config = dict(desk.risk_config)
    replay = await restarted_desk.auto_trade_scan(
        api.upstox_engine, execute=execute_order, scan_id="2026-12-31T09:20:00Z",
    )

    assert len(first) == len(replay) == 1
    assert len(scan_calls) == 2
    assert len(submitted_keys) == 2
    assert submitted_keys[0] == submitted_keys[1]
    assert submitted_keys[0].startswith("auto-trade:")
    assert [response["duplicate"] for response in responses] == [False, True]
    assert len(desk.positions) == 1
    assert len(await api.paper_repo.get_orders()) == 1
