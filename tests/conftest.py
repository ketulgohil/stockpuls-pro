"""Pytest configuration for tests."""
import os
import tempfile
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from dotenv import load_dotenv

# Load .env before any module imports
load_dotenv()

# Ensure test environment
os.environ.setdefault("TESTING", "1")
os.environ.setdefault("DB_USAGE_PATH", os.path.join(tempfile.gettempdir(), f"stockpulse-test-db-usage-{os.getpid()}.json"))


_PAPER_ISOLATED_MODULES = {
    "test_paper_trading_accounting.py",
    "test_portfolio_risk.py",
    "test_upstox_api.py",
}


@pytest.fixture(autouse=True)
def isolate_global_paper_state(request, monkeypatch, tmp_path):
    """Keep global paper API tests away from durable application state.

    The explicit ``paper_database`` fixture in the phase-2 integration tests
    already owns its schema and suspension lifecycle, so this fixture only
    covers older tests that use the application-level paper objects directly.
    """
    if request.path.name not in _PAPER_ISOLATED_MODULES:
        yield
        return

    url = os.getenv("PAPER_PHASE2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PAPER_PHASE2_TEST_DATABASE_URL must point to disposable PostgreSQL")

    from sqlalchemy import create_engine, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    from api import paper_trading, upstox_trading
    from core import paper_trading_repo
    from core.intraday.paper_trading import PaperTradingDesk
    from db import database
    from db.models import AppStateRecord, PaperOrder, PaperPortfolio

    schema = f"paper_test_{uuid4().hex}"
    sync_engine = create_engine(
        url.replace("postgresql://", "postgresql+psycopg2://"),
        connect_args={"options": f"-csearch_path={schema}"},
    )
    async_engine = create_async_engine(
        url.replace("postgresql://", "postgresql+asyncpg://"),
        connect_args={"server_settings": {"search_path": schema}},
        poolclass=NullPool,
    )
    with sync_engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
        for model in (AppStateRecord, PaperOrder, PaperPortfolio):
            model.__table__.create(connection)
        connection.execute(
            text(
                "INSERT INTO app_state_records "
                "(namespace, key, payload_json, updated_at) "
                "VALUES (:namespace, :key, CAST(:payload AS jsonb), :updated_at)"
            ),
            {
                "namespace": "paper_account",
                "key": "manual_desk",
                "payload": '{"cash": 10000000, "initial_capital": 10000000, "positions": []}',
                "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
            },
        )

    sync_factory = sessionmaker(sync_engine, expire_on_commit=False)
    async_factory = async_sessionmaker(async_engine, expire_on_commit=False)
    cache_path = tmp_path / "paper_trading_portfolio.json"
    desk = PaperTradingDesk(
        initial_capital=10_000_000,
        storage_file=str(cache_path),
        authoritative=True,
    )
    repo = paper_trading_repo.PaperTradingRepo(cache_path=str(cache_path))

    original_repo_init = paper_trading_repo.PaperTradingRepo.__init__

    isolated_cache_path = str(cache_path)

    def isolated_repo_init(instance, session=None, *, cache_path="data/paper_trading_portfolio.json"):
        if cache_path == "data/paper_trading_portfolio.json":
            cache_path = isolated_cache_path
        return original_repo_init(instance, session, cache_path=cache_path)

    monkeypatch.setattr(database, "sync_session_factory", sync_factory)
    monkeypatch.setattr(database, "async_session_factory", async_factory)
    monkeypatch.setattr(paper_trading_repo, "async_session_factory", async_factory)
    monkeypatch.setattr(paper_trading_repo.PaperTradingRepo, "__init__", isolated_repo_init)
    monkeypatch.setattr(upstox_trading, "paper_desk", desk)
    monkeypatch.setattr(upstox_trading, "paper_repo", repo)
    monkeypatch.setattr(paper_trading, "paper_desk", desk)
    monkeypatch.setattr(paper_trading, "repo", repo)

    yield

    sync_engine.dispose()
    with create_engine(
        url.replace("postgresql://", "postgresql+psycopg2://")
    ).begin() as connection:
        connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))


@pytest.fixture
def approve_trial():
    """Register controlled test evidence and approve a version in an isolated desk."""
    from core.strategy_lab.eligibility import compute_config_hash

    def approve(desk, strategy_id):
        cfg = desk.strategy_configs.get(strategy_id)
        if cfg is None:
            cfg = desk.update_strategy_config(strategy_id, {"mode": "shadow"})
        artifact = desk.register_validation_artifact(
            strategy_id=strategy_id,
            artifact_id=f"test-{strategy_id}-v{cfg['version']}",
            artifact_hash="a" * 64,
            version=cfg["version"],
            config_hash=compute_config_hash(desk._config_hash_payload(cfg)),
        )
        return desk.approve_trial_strategy(
            strategy_id, approved_by="test-operator", verified=True,
            artifact_id=artifact["artifact_id"], artifact_hash=artifact["artifact_hash"],
        )

    return approve
