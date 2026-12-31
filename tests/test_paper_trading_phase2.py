import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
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
    monkeypatch.setenv("STOCKPULSE_STATE_STORE", "db")
    yield sync_factory
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()


@pytest.fixture
def manual_desk(paper_database, monkeypatch, tmp_path):
    from api import upstox_trading as api
    from core.intraday.paper_trading import PaperTradingDesk
    from core.paper_trading_repo import PaperTradingRepo

    desk = PaperTradingDesk(initial_capital=1000, storage_file=str(tmp_path / "manual.json"))
    desk.risk_config = {"fee_bps": 100, "slippage_bps": 0}
    monkeypatch.setattr(api, "paper_desk", desk)
    monkeypatch.setattr(api, "paper_repo", PaperTradingRepo(cache_path=desk.storage_file))
    quote = {"last_price": 100, "bid": 99.95, "ask": 100.05, "volume": 1000}
    monkeypatch.setattr(api.upstox_engine, "get_latest_quotes", lambda: {
        "TCS": {**quote, "last_trade_time": datetime.now(timezone.utc).isoformat()},
    })
    return api, desk, quote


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
    await api.close_paper_position(buy["position"]["id"], api.PaperCloseRequest())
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
