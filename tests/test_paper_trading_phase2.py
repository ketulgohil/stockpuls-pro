import os
import asyncio
from threading import Event
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool


@pytest.fixture
def paper_database(monkeypatch):
    url = os.getenv("PAPER_PHASE2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PAPER_PHASE2_TEST_DATABASE_URL must point to disposable PostgreSQL")
    from db import database
    from db.models import AppStateRecord, PaperOrder, PaperPortfolio
    from core import paper_trading_repo

    schema = f"paper_test_{uuid4().hex}"
    engine = create_engine(
        url.replace("postgresql://", "postgresql+psycopg2://"),
        connect_args={"options": f"-csearch_path={schema}"},
    )
    async_engine = create_async_engine(
        url.replace("postgresql://", "postgresql+asyncpg://"),
        connect_args={"server_settings": {"search_path": schema}},
        poolclass=NullPool,
    )
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        for model in (AppStateRecord, PaperOrder, PaperPortfolio):
            model.__table__.create(conn)
    sync_factory = sessionmaker(engine, expire_on_commit=False)
    async_factory = async_sessionmaker(async_engine, expire_on_commit=False)
    monkeypatch.setattr(database, "sync_session_factory", sync_factory)
    monkeypatch.setattr(database, "async_session_factory", async_factory)
    monkeypatch.setattr(paper_trading_repo, "async_session_factory", async_factory)
    # Locks are bound to an event loop when contended; never leak them across tests.
    monkeypatch.setattr(paper_trading_repo, "_ACCOUNT_LOCKS", {})
    monkeypatch.setenv("STOCKPULSE_STATE_STORE", "db")
    yield sync_factory
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()


@pytest.fixture
def manual_desk(paper_database, monkeypatch, tmp_path):
    from api import paper_trading as paper_api
    from api import upstox_trading as api
    from core.intraday.paper_trading import PaperTradingDesk
    from core.paper_trading_repo import PaperTradingRepo

    from db.models import AppStateRecord

    with paper_database.begin() as session:
        session.add(AppStateRecord(namespace="paper_account", key="manual_desk", payload_json={
            "cash": 1000, "initial_capital": 1000, "positions": [],
        }))
    desk = PaperTradingDesk(initial_capital=1000, storage_file=str(tmp_path / "manual.json"), authoritative=True)
    desk.risk_config = {"fee_bps": 100, "slippage_bps": 0}
    monkeypatch.setattr(api, "paper_desk", desk)
    monkeypatch.setattr(api, "paper_repo", PaperTradingRepo(cache_path=desk.storage_file))
    monkeypatch.setattr(paper_api, "repo", api.paper_repo)
    monkeypatch.setattr(paper_api, "paper_desk", desk)
    quote = {"last_price": 100, "bid": 99.95, "ask": 100.05, "volume": 1000}
    monkeypatch.setattr(api.upstox_engine, "get_latest_quotes", lambda: {
        "TCS": {**quote, "last_trade_time": datetime.now(timezone.utc).isoformat()},
    })
    return api, desk, quote


def change_account(factory, **changes):
    from db.models import AppStateRecord

    with factory.begin() as session:
        record = session.scalar(select(AppStateRecord).filter_by(namespace="paper_account", key="manual_desk"))
        record.payload_json = {**record.payload_json, **changes}


def buy_request(api, **updates):
    return api.PaperOrderRequest(**{
        "symbol": "TCS", "quantity": 2, "stop_loss": 90, "target": 120,
        "idempotency_key": "buy-1", **updates,
    })


@pytest.mark.asyncio
async def test_trade_idempotency_replay_does_not_mutate_desk(manual_desk):
    api, desk, quote = manual_desk
    first = await api.execute_paper_order(buy_request(api))
    cash = desk.cash
    quote.update(last_price=101, bid=100.95, ask=101.05)
    replay = await api.execute_paper_order(buy_request(api))
    assert replay["position"] == first["position"]
    assert len(desk.positions) == 1
    assert desk.cash == cash
    assert len(await api.paper_repo.get_orders()) == 1


@pytest.mark.asyncio
async def test_close_replay_cannot_credit_cash_twice(manual_desk):
    api, desk, quote = manual_desk
    buy = await api.execute_paper_order(buy_request(api))
    quote.update(last_price=110, bid=109.95, ask=110.05)
    position_id = buy["position"]["id"]
    request = api.PaperCloseRequest(idempotency_key="close-1")
    first = await api.close_paper_position(position_id, request)
    cash = desk.cash
    replay = await api.close_paper_position(position_id, request)
    assert replay["position"] == first["position"]
    assert desk.cash == cash
    assert len(await api.paper_repo.get_orders()) == 2


@pytest.mark.asyncio
async def test_trade_idempotency_conflict_checks_request_fields(manual_desk):
    api, desk, _ = manual_desk
    await api.execute_paper_order(buy_request(api))
    with pytest.raises(HTTPException) as error:
        await api.execute_paper_order(buy_request(api, target=125))
    assert error.value.status_code == 409
    assert len(desk.positions) == 1


@pytest.mark.asyncio
async def test_ledger_and_desk_charge_identical_fees(manual_desk):
    api, desk, quote = manual_desk
    buy = await api.execute_paper_order(buy_request(api))
    assert desk.cash == 798
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == 798
    quote.update(last_price=110, bid=109.95, ask=110.05)
    await api.close_paper_position(buy["position"]["id"], api.PaperCloseRequest(idempotency_key="close-fees"))
    assert desk.cash == pytest.approx(1015.80)
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == pytest.approx(1015.80)
    assert {order.side: order.fees for order in await api.paper_repo.get_orders()} == {
        "BUY": 2, "SELL": 2.20,
    }


@pytest.mark.asyncio
async def test_position_projection_failure_rolls_back_manual_trade(manual_desk, monkeypatch):
    api, desk, _ = manual_desk
    before = await api.paper_repo.get_authoritative_account_state()

    def bad_position(*args, **kwargs):
        raise RuntimeError("cannot construct position")

    monkeypatch.setattr(type(desk), "execute_buy", bad_position)
    with pytest.raises(HTTPException) as failure:
        await api.execute_paper_order(buy_request(api))
    assert failure.value.status_code == 503
    assert desk.cash == 1000
    assert desk.positions == []
    assert await api.paper_repo.get_orders() == []
    assert await api.paper_repo.get_authoritative_account_state() == before
    with pytest.raises(HTTPException) as blocked:
        await api.execute_paper_order(buy_request(api))
    assert blocked.value.status_code == 503


@pytest.mark.asyncio
async def test_authoritative_restart_and_concurrent_retry(manual_desk, tmp_path, monkeypatch):
    api, _, quote = manual_desk
    first, second = await asyncio.gather(*[api.execute_paper_order(buy_request(api)) for _ in range(2)])
    assert {first["duplicate"], second["duplicate"]} == {False, True}
    assert first["position"] == second["position"]
    restarted = type(api.paper_desk)(storage_file=str(tmp_path / "restart.json"), authoritative=True)
    monkeypatch.setattr(api, "paper_desk", restarted)
    quote.clear()
    assert (await api.execute_paper_order(buy_request(api)))["position"] == first["position"]
    assert restarted.positions == []
    assert len(await api.paper_repo.get_orders()) == 1


@pytest.mark.asyncio
async def test_staged_commit_failure_blocks_second_connection_and_rolls_back_receipt(
    manual_desk, paper_database, monkeypatch, tmp_path,
):
    from core import paper_trading_repo as repo_module
    from core.state_store import PaperExecutionControl
    from db.models import AppStateRecord

    api, desk, _ = manual_desk
    contender = repo_module.PaperTradingRepo(cache_path=str(tmp_path / "other-host.json"))
    # Simulate distinct application processes, each with its own local lock.
    monkeypatch.setattr(repo_module, "_get_account_lock", lambda _: asyncio.Lock())
    order_id = repo_module.trade_order_id("key:buy-1")
    with paper_database.begin() as session:
        session.execute(text(f"""
            CREATE FUNCTION fail_first_fill() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'injected order commit failure'; END; $$;
            CREATE CONSTRAINT TRIGGER fail_first_fill AFTER INSERT ON paper_orders
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.id = '{order_id}')
            EXECUTE FUNCTION fail_first_fill();
        """))
    failed = Event()
    release = Event()
    original_suspend = PaperExecutionControl.suspend

    def pause_suspension(control):
        if control.marker == api.paper_repo._execution_control("manual_desk").marker:
            failed.set()
            assert release.wait(10)
        original_suspend(control)

    monkeypatch.setattr(PaperExecutionControl, "suspend", pause_suspension)
    first = asyncio.create_task(api.execute_paper_order(buy_request(api)))
    try:
        assert await asyncio.to_thread(failed.wait, 5)
        with pytest.raises(RuntimeError, match="suspend"):
            await contender.apply_capital_movement(
                order_id="other-order", side="DEPOSIT", amount=10, available_cash=1000,
            )
    finally:
        release.set()
        with pytest.raises(HTTPException) as error:
            await first
        assert error.value.status_code == 503
    assert desk.cash == 1000 and desk.positions == []
    assert await contender.get_orders() == []
    with paper_database() as session:
        assert session.scalar(select(AppStateRecord).filter_by(namespace="paper_trade_receipt", key=order_id)) is None


@pytest.mark.asyncio
async def test_manual_reconcile_rejects_cash_inconsistent_with_ledger(manual_desk, paper_database):
    api, _, _ = manual_desk
    await api.execute_paper_order(buy_request(api))
    api.paper_repo._execution_control("manual_desk").suspend()
    change_account(paper_database, cash=999)
    with pytest.raises(RuntimeError, match="cash|ledger"):
        await api.paper_repo.reconcile_manual_account()
    with pytest.raises(HTTPException) as error:
        await api.execute_paper_order(buy_request(api, idempotency_key="new-order"))
    assert error.value.status_code == 503
    change_account(paper_database, cash=798)
    assert (await api.paper_repo.reconcile_manual_account())["cash"] == 798


@pytest.mark.asyncio
async def test_manual_reconcile_rejects_missing_established_account(manual_desk, paper_database):
    from core.state_store import PersistenceError
    from db.models import AppStateRecord

    api, _, _ = manual_desk
    await api.execute_paper_order(buy_request(api))
    api.paper_repo._execution_control("manual_desk").suspend()
    with paper_database.begin() as session:
        session.execute(
            text("DELETE FROM app_state_records WHERE namespace = 'paper_account' AND key = 'manual_desk'")
        )
    with pytest.raises(PersistenceError, match="missing"):
        await api.paper_repo.reconcile_manual_account()
    with paper_database() as session:
        record = session.scalar(select(AppStateRecord).filter_by(
            namespace="paper_execution_control", key="manual_desk",
        ))
        assert record.payload_json["suspended"] is True


@pytest.mark.asyncio
async def test_manual_read_endpoints_use_fresh_account_after_restart(manual_desk, monkeypatch, tmp_path):
    from api import paper_trading as paper_api

    api, desk, _ = manual_desk
    await api.execute_paper_order(buy_request(api))
    restarted = type(desk)(storage_file=str(tmp_path / "restart.json"), authoritative=True)
    monkeypatch.setattr(paper_api, "paper_desk", restarted)
    assert (await paper_api.get_analytics())["data"]["current_cash"] == 798
    equity = (await paper_api.get_equity_curve(days=30))["data"]["equity"]
    assert equity[-1]["value"] == 998
    assert (await paper_api.get_portfolio_risk_summary(account_id="manual_desk"))["free_cash"] == 798


@pytest.mark.asyncio
async def test_fractional_slipped_fill_rounds_affordability_and_realized_profit(manual_desk, paper_database):
    api, desk, quote = manual_desk
    change_account(paper_database, cash=10.10, initial_capital=10.10)
    desk.risk_config = {"fee_bps": 100, "slippage_bps": 4}
    quote.update(last_price=10, bid=9.995, ask=10.005)
    buy = await api.execute_paper_order(buy_request(api, quantity=1))
    assert buy["position"]["entry_price"] == pytest.approx(10.004)
    assert desk.cash == 0
    quote.update(last_price=12, bid=11.995, ask=12.005)
    closed = await api.close_paper_position(buy["position"]["id"], api.PaperCloseRequest(idempotency_key="close-rounding"))
    assert desk.cash == 11.88
    assert closed["position"]["realized_pnl"] == 1.78
    assert (await api.paper_repo.get_closed_trades())[0]["realized_pnl"] == 1.78


@pytest.mark.asyncio
async def test_stop_loss_response_reloads_cash_and_positions_together(manual_desk, monkeypatch):
    api, _, quote = manual_desk
    await api.execute_paper_order(buy_request(api))
    quote.update(last_price=85, bid=84.95, ask=85.05)
    close = api.close_paper_position

    async def close_and_fill_elsewhere(*args, **kwargs):
        result = await close(*args, **kwargs)
        await api.execute_paper_order(buy_request(api, idempotency_key="interleaved-buy"))
        return result

    monkeypatch.setattr(api, "close_paper_position", close_and_fill_elsewhere)
    summary = await api.marked_manual_portfolio()
    assert summary["cash"] == 794.60
    assert summary["open_positions_count"] == summary["closed_positions_count"] == 1


@pytest.mark.asyncio
async def test_reset_key_rejects_changed_capital(manual_desk):
    api, _, _ = manual_desk
    await api.reset_paper_portfolio(500, "same-reset")
    with pytest.raises(HTTPException) as error:
        await api.reset_paper_portfolio(501, "same-reset")
    assert error.value.status_code == 409


# --- Task 5: Duplicate execution, failed persistence, and restart regressions ---


@pytest.mark.asyncio
async def test_concurrent_duplicate_buy_requests_execute_once(manual_desk):
    api, desk, _ = manual_desk
    request = buy_request(api, idempotency_key="buy-concurrent")
    results = await asyncio.gather(*[api.execute_paper_order(request) for _ in range(5)])
    assert sum(not result["duplicate"] for result in results) == 1
    assert sum(result["duplicate"] for result in results) == 4
    assert {result["position"]["id"] for result in results} == {results[0]["position"]["id"]}
    assert desk.cash == 798
    assert len(desk.positions) == 1
    assert len(await api.paper_repo.get_orders()) == 1
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == 798


@pytest.mark.asyncio
async def test_concurrent_duplicate_close_requests_execute_once(manual_desk):
    api, desk, quote = manual_desk
    buy = await api.execute_paper_order(buy_request(api))
    quote.update(last_price=110, bid=109.95, ask=110.05)
    request = api.PaperCloseRequest(idempotency_key="close-concurrent")
    results = await asyncio.gather(*[
        api.close_paper_position(buy["position"]["id"], request) for _ in range(5)
    ])
    assert sum(not result["duplicate"] for result in results) == 1
    assert sum(result["duplicate"] for result in results) == 4
    assert {result["position"]["status"] for result in results} == {"CLOSED"}
    assert desk.cash == pytest.approx(1015.80)
    assert len(await api.paper_repo.get_orders()) == 2


@pytest.mark.asyncio
async def test_persistence_outage_suspends_and_retry_after_reconcile_executes_once(
    manual_desk, monkeypatch,
):
    from core import paper_trading_repo as repo_module
    from api import upstox_trading as api

    api, desk, _ = manual_desk

    class UnavailableSession:
        async def __aenter__(self):
            raise OSError("PostgreSQL unavailable")

        async def __aexit__(self, *args):
            return False

    request = buy_request(api, idempotency_key="buy-outage")
    with monkeypatch.context() as outage:
        outage.setattr(repo_module, "async_session_factory", lambda: UnavailableSession())
        with pytest.raises(HTTPException) as failed:
            await api.execute_paper_order(request)
    assert failed.value.status_code == 503
    assert desk.cash == 1000
    assert desk.positions == []
    assert await api.paper_repo.get_orders() == []
    assert (await api.paper_repo.get_authoritative_account_state())["cash"] == 1000

    with pytest.raises(HTTPException) as blocked:
        await api.execute_paper_order(buy_request(api, idempotency_key="buy-after-outage"))
    assert blocked.value.status_code == 503

    await api.paper_repo.reconcile_manual_account()
    first = await api.execute_paper_order(request)
    replay = await api.execute_paper_order(request)
    assert first["duplicate"] is False
    assert replay["duplicate"] is True
    assert replay["position"] == first["position"]
    assert desk.cash == 798
    assert len(await api.paper_repo.get_orders()) == 1


@pytest.mark.asyncio
async def test_restart_requires_explicit_reconcile_after_suspension(
    manual_desk, tmp_path, monkeypatch,
):
    from core.intraday.paper_trading import PaperTradingDesk
    from core.paper_trading_repo import PaperTradingRepo
    from api import upstox_trading as api

    api, desk, _ = manual_desk
    await api.execute_paper_order(buy_request(api))
    api.paper_repo._execution_control("manual_desk").suspend()

    restarted_repo = PaperTradingRepo(cache_path=desk.storage_file)
    restarted_desk = PaperTradingDesk(
        initial_capital=1000, storage_file=str(tmp_path / "restarted.json"), authoritative=True,
    )
    restarted_desk.risk_config = {"fee_bps": 100, "slippage_bps": 0}
    monkeypatch.setattr(api, "paper_repo", restarted_repo)
    monkeypatch.setattr(api, "paper_desk", restarted_desk)

    with pytest.raises(HTTPException) as blocked:
        await api.execute_paper_order(buy_request(api, idempotency_key="buy-restart"))
    assert blocked.value.status_code == 503
    assert restarted_desk.positions == []
    assert len(await restarted_repo.get_orders()) == 1

    await restarted_repo.reconcile_manual_account()
    first = await api.execute_paper_order(buy_request(api, idempotency_key="buy-restart"))
    assert first["duplicate"] is False
    assert len(await restarted_repo.get_orders()) == 2
