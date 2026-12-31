"""Phase 2 tests for durable PostgreSQL outbox delivery of paper Telegram events."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from core import telegram
from core.intraday import paper_telegram


def _postgres_outbox_class():
    from core.postgres_outbox import PostgresOutboxRepository

    return PostgresOutboxRepository


@pytest.fixture
def outbox_db(monkeypatch, tmp_path):
    url = __import__("os").environ.get("PAPER_PHASE2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PAPER_PHASE2_TEST_DATABASE_URL must point to disposable PostgreSQL")
    from db import database
    from db.models import AppStateRecord, OutboxEvent

    schema = f"tg_outbox_{uuid4().hex}"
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
        for model in (AppStateRecord, OutboxEvent):
            model.__table__.create(conn)
    sync_factory = sessionmaker(engine, expire_on_commit=False)
    async_factory = async_sessionmaker(async_engine, expire_on_commit=False)
    monkeypatch.setattr(database, "sync_session_factory", sync_factory)
    monkeypatch.setattr(database, "async_session_factory", async_factory)
    monkeypatch.setenv("STOCKPULSE_STATE_STORE", "db")

    monkeypatch.setattr(telegram, "CONFIG_PATH", tmp_path / "telegram_config.json")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)

    sleeps = []
    monkeypatch.setattr(paper_telegram, "time", SimpleNamespace(sleep=lambda s: sleeps.append(s)))

    yield SimpleNamespace(
        schema=schema,
        sync_factory=sync_factory,
        async_factory=async_factory,
        engine=engine,
        tmp_path=tmp_path,
        sleeps=sleeps,
    )

    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()
    import asyncio as _asyncio

    _asyncio.run(async_engine.dispose())


def _enable_paper_telegram(since=None):
    since = since or (datetime.now(timezone.utc) - timedelta(hours=1))
    telegram.write_json(telegram.CONFIG_PATH, {
        "bot_token": "123:abc",
        "chat_id": "-100",
        "paper_trades_since": since.isoformat(),
    })
    return since


def _event_entry(position_id="pos-1", kind="fill", traded_at=None, symbol="TCS", **extra):
    traded_at = traded_at or datetime.now(timezone.utc)
    event_id = f"{position_id}:{kind}:{traded_at.isoformat()}"
    position = {
        "id": position_id, "symbol": symbol, "quantity": 2, "entry_price": 100.0,
        "stop_loss": 90.0, "target": 120.0, "status": "OPEN" if kind == "fill" else "CLOSED",
    }
    if kind == "exit":
        position.update(exit_price=110.0, realized_pnl=20.0, exit_reason="TARGET_HIT")
    payload = {
        "event_id": event_id,
        "kind": kind,
        "traded_at": traded_at.isoformat(),
        "position": position,
    }
    payload.update(extra)
    return {"event_name": paper_telegram.PAPER_TELEGRAM_EVENT_NAME, "idempotency_key": event_id, "payload": payload}


def _status_of(factory, event_id):
    from db.models import OutboxEvent

    with factory() as session:
        return session.scalar(select(OutboxEvent.status).where(OutboxEvent.id == event_id))


def test_postgres_outbox_enqueue_deduplicates_by_idempotency_key(outbox_db):
    Repo = _postgres_outbox_class()
    repo = Repo()
    first = repo.enqueue("paper.telegram.trade", {"event_id": "a"}, "dedupe-key")
    second = repo.enqueue("paper.telegram.trade", {"event_id": "b"}, "dedupe-key")
    via_alias = repo.enqueue_event("paper.telegram.trade", {"event_id": "c"}, "dedupe-key")

    assert first == second == via_alias
    with outbox_db.sync_factory() as session:
        from db.models import OutboxEvent

        rows = session.scalars(select(OutboxEvent).where(OutboxEvent.idempotency_key == "dedupe-key")).all()
        assert len(rows) == 1
        assert rows[0].payload_json == {"event_id": "a"}
        assert rows[0].status == "PENDING"

    fetched = repo.fetch_pending()
    assert len(fetched) == 1 and fetched[0]["id"] == first
    assert fetched[0]["payload"] == {"event_id": "a"}
    assert repo.get_event_by_idempotency_key("dedupe-key")["id"] == first


def test_outbox_claim_only_claims_requested_limit_and_supports_leases(outbox_db):
    Repo = _postgres_outbox_class()
    repo = Repo()
    repo.enqueue("workflow.test", {"n": 1}, "wf-a")
    repo.enqueue("workflow.test", {"n": 2}, "wf-b")
    repo.enqueue("other.topic", {"n": 3}, "other-a")

    claimed = repo.claim(limit=1, event_name="workflow.test")
    assert len(claimed) == 1
    assert claimed[0]["payload"] == {"n": 1}
    remaining = repo.fetch_pending(event_name="workflow.test")
    assert len(remaining) == 1 and remaining[0]["id"] != claimed[0]["id"]
    # Other topics are untouched and not claimed.
    assert repo.count_pending(event_name="other.topic") == 1

    assert repo.mark_dispatched(claimed[0]["id"], claim_token=claimed[0]["claim_token"]) is True
    assert _status_of(outbox_db.sync_factory, claimed[0]["id"]) == "DISPATCHED"

    # Expired lease from a crashed worker is reclaimable (restart recovery).
    lease_claim = repo.claim(limit=1, event_name="workflow.test", lease_seconds=-1)
    assert len(lease_claim) == 1
    reclaimed = repo.claim(limit=5, event_name="workflow.test", lease_seconds=60)
    assert [row["id"] for row in reclaimed] == [lease_claim[0]["id"]]

    # Retry / dead-letter semantics mirror the legacy repository.
    repo.mark_failed(reclaimed[0]["id"], "boom", max_retries=2, claim_token=reclaimed[0]["claim_token"])
    row = repo.get_event(reclaimed[0]["id"])
    assert row["status"] == "PENDING" and row["retry_count"] == 1
    reclaimed = repo.claim(limit=1, event_name="workflow.test")
    repo.mark_failed(reclaimed[0]["id"], "boom again", max_retries=2, claim_token=reclaimed[0]["claim_token"])
    row = repo.get_event(reclaimed[0]["id"])
    assert row["status"] == "FAILED" and row["retry_count"] == 2


def test_save_state_enqueues_outbox_in_same_commit_and_wakes_only_after_commit(outbox_db):
    from core import state_store
    from db.models import AppStateRecord, OutboxEvent

    seen_at_wakeup = []

    class CommitVerifyingWakeup:
        def __init__(self):
            self.calls = []
            self.fail = False

        def publish(self, channel, payload=None):
            self.calls.append((channel, payload))
            if self.fail:
                raise ConnectionError("redis unavailable")
            # A separate DB connection must already see BOTH committed state and outbox.
            with outbox_db.sync_factory() as session:
                record = session.query(AppStateRecord).filter_by(namespace="data_json", key="phase2_outbox_state").one()
                events = session.scalars(select(OutboxEvent)).all()
                seen_at_wakeup.append((record.payload_json.get("cash"), len(events)))
            return True

        async def apublish(self, channel, payload=None):
            return self.publish(channel, payload)

    wakeup = CommitVerifyingWakeup()
    entry = _event_entry("pos-commit")

    ok = state_store.save_state(
        "phase2_outbox_state",
        {"cash": 1234.0, "positions": []},
        authoritative=True,
        cache_path=outbox_db.tmp_path / "state.json",
        outbox_events=[entry],
        wakeup_channel="test:paper-telegram-wake",
        wakeup=wakeup,
    )
    assert ok is True
    assert len(wakeup.calls) == 1 and wakeup.calls[0][0] == "test:paper-telegram-wake"
    # publish happened after commit, never before.
    assert seen_at_wakeup == [(1234.0, 1)]

    # Re-saving the same trade event deduplicates the outbox row and does not re-wake.
    ok = state_store.save_state(
        "phase2_outbox_state",
        {"cash": 1234.0, "positions": []},
        authoritative=True,
        cache_path=outbox_db.tmp_path / "state.json",
        outbox_events=[entry],
        wakeup_channel="test:paper-telegram-wake",
        wakeup=wakeup,
    )
    assert ok is True
    assert len(wakeup.calls) == 1
    with outbox_db.sync_factory() as session:
        assert session.scalar(select(func.count(OutboxEvent.id))) == 1

    # Wake-up failure after a real commit never fails the authoritative save.
    wakeup.fail = True
    second = _event_entry("pos-after-redis-outage")
    ok = state_store.save_state(
        "phase2_outbox_state",
        {"cash": 1300.0, "positions": []},
        authoritative=True,
        outbox_events=[second],
        wakeup_channel="test:paper-telegram-wake",
        wakeup=wakeup,
    )
    assert ok is True
    with outbox_db.sync_factory() as session:
        assert session.scalar(select(func.count(OutboxEvent.id))) == 2


def test_save_state_rollback_never_commits_or_wakes_outbox(outbox_db):
    from core import state_store
    from db.models import OutboxEvent

    wakeup = SimpleNamespace(calls=[], publish=lambda *a, **k: wakeup.calls.append(a) or True)
    with outbox_db.sync_factory() as session:
        def failing_commit():
            raise SQLAlchemyError("simulated commit failure")

        session.commit = failing_commit
        with pytest.raises(state_store.PersistenceError):
            state_store.save_state(
                "rollback_state",
                {"cash": 1.0},
                authoritative=True,
                session=session,
                outbox_events=[_event_entry("rollback-pos")],
                wakeup_channel="test:wake-rollback",
                wakeup=wakeup,
            )
        session.rollback()

    with outbox_db.sync_factory() as verify:
        assert verify.scalar(select(func.count(OutboxEvent.id))) == 0
    assert wakeup.calls == []


def test_paper_trial_buy_persists_durable_event_and_wakes_post_commit(outbox_db, monkeypatch):
    import core.cache as cache_module
    from core.intraday.paper_trial import PaperTrialDesk
    from db.models import AppStateRecord, OutboxEvent

    _enable_paper_telegram()

    class SpyWakeup:
        def __init__(self):
            self.calls = []
            self.committed_visible_at_publish = []

        def publish(self, channel, payload=None):
            self.calls.append(channel)
            with outbox_db.sync_factory() as session:
                count = session.scalar(select(func.count(OutboxEvent.id)))
                state = session.query(AppStateRecord).filter_by(
                    namespace="data_json", key="phase2_tg_trial",
                ).one()
                self.committed_visible_at_publish.append((count, state.payload_json.get("_revision")))
            return True

    spy = SpyWakeup()
    monkeypatch.setattr(cache_module, "get_default_wakeup", lambda: spy)

    ledger = outbox_db.tmp_path / "trial.json"
    trial = PaperTrialDesk(ledger, db_key="phase2_tg_trial")
    position = trial.execute_buy("TCS", 2, 90, 120, entry_price=100)
    assert position["status"] == "OPEN"
    assert len(spy.calls) == 1
    assert spy.committed_visible_at_publish == [(1, trial._revision)]
    assert paper_telegram.paper_telegram_wakeup_channel() == spy.calls[0]

    with outbox_db.sync_factory() as session:
        rows = session.scalars(select(OutboxEvent)).all()
        assert len(rows) == 1
        assert rows[0].status == "PENDING"
        assert rows[0].event_name == paper_telegram.PAPER_TELEGRAM_EVENT_NAME
        assert rows[0].payload_json["position"]["symbol"] == "TCS"

    # Unrelated trial save with no new trade events does not enqueue or wake again.
    trial.set_risk_config({"fee_bps": 5})
    assert len(spy.calls) == 1
    with outbox_db.sync_factory() as session:
        assert session.scalar(select(func.count(OutboxEvent.id))) == 1


def test_redis_failure_preserves_pending_event(outbox_db, monkeypatch):
    """Review focus: Redis wake-up loss must leave a durable event for fallback delivery."""
    import core.cache as cache_module
    from core.cache import RedisWakeup
    from core.intraday.paper_trial import PaperTrialDesk
    from db.models import OutboxEvent

    _enable_paper_telegram()

    class FailingRedisClient:
        def publish(self, channel, message):
            raise ConnectionError("Redis is unreachable")

    failing_wakeup = RedisWakeup(client=FailingRedisClient())
    monkeypatch.setattr(cache_module, "get_default_wakeup", lambda: failing_wakeup)

    ledger = outbox_db.tmp_path / "trial.json"
    receipts = outbox_db.tmp_path / "receipts.json"
    trial = PaperTrialDesk(ledger, db_key="phase2_tg_redis_down")

    # Authoritative trade commits even though Redis wake-up publication fails.
    position = trial.execute_buy("INFY", 3, 1400, 1600, entry_price=1500)
    assert position["status"] == "OPEN"

    Repo = _postgres_outbox_class()
    with outbox_db.sync_factory() as session:
        rows = session.scalars(select(OutboxEvent)).all()
        assert len(rows) == 1 and rows[0].status == "PENDING"

    # Delivery via fallback drain succeeds without any Redis wake-up.
    delivered = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: delivered.append(text))

    # Fresh repository and call simulate an independent worker / later fallback tick.
    delay = paper_telegram.deliver_paper_telegram(
        ledger, receipts, outbox=Repo(),
    )
    assert delay == 60
    assert len(delivered) == 1 and "INFY" in delivered[0] and "Paper buy filled" in delivered[0]

    with outbox_db.sync_factory() as session:
        row = session.scalars(select(OutboxEvent)).one()
        assert row.status == "DISPATCHED" and row.dispatched_at is not None

    # Restart / repeated delivery never resends a confirmed event.
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=Repo()) == 60
    assert len(delivered) == 1


def test_durable_delivery_respects_opt_in_rate_limit_and_receipt_dedupe(outbox_db, monkeypatch):
    Repo = _postgres_outbox_class()
    repo = Repo()
    entry = _event_entry("pos-opt", symbol="HDFCBANK")
    repo.enqueue(entry["event_name"], entry["payload"], entry["idempotency_key"])

    ledger = outbox_db.tmp_path / "trial.json"
    receipts = outbox_db.tmp_path / "receipts.json"

    # Opt-out: paper_trades_since missing -> nothing sent, durable row remains pending.
    telegram.write_json(telegram.CONFIG_PATH, {"bot_token": "123:abc", "chat_id": "-100"})
    sent = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: sent.append(text))
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert sent == []
    assert repo.fetch_pending() != []

    # Opt-in, but Telegram rate-limits: preserve retry_after delay and leave event pending.
    _enable_paper_telegram()

    def rate_limited(creds, text, **kwargs):
        raise telegram.TelegramError("Rate limited", retry_after=45)

    monkeypatch.setattr(telegram, "send_telegram", rate_limited)
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 45
    assert sent == []
    pending = repo.fetch_pending()
    assert len(pending) == 1 and pending[0]["status"] == "PENDING"
    assert telegram.read_json(receipts).get("sent", []) == []

    # Retry delivers once; a receipt saved before crash also suppresses re-send.
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: sent.append(text))
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert len(sent) == 1 and "HDFCBANK" in sent[0]

    # Second durable row for the same event_id deduplicated by idempotency_key;
    # simulate crash window where receipt is saved but outbox still PENDING.
    row_id = pending[0]["id"]
    with outbox_db.sync_factory() as session:
        from db.models import OutboxEvent
        row = session.get(OutboxEvent, row_id)
        row.status = "PENDING"
        row.dispatched_at = None
        session.commit()
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert len(sent) == 1  # not resent because receipt already recorded event_id
    assert _status_of(outbox_db.sync_factory, row_id) == "DISPATCHED"


def test_restart_recovers_crashed_claim_via_lease_expiry(outbox_db, monkeypatch):
    import time as real_time

    Repo = _postgres_outbox_class()
    repo = Repo()
    _enable_paper_telegram()
    entry = _event_entry("pos-crash", symbol="RELIANCE")
    repo.enqueue(entry["event_name"], entry["payload"], entry["idempotency_key"])

    # Simulate worker A claiming the row and dying before Telegram confirmation.
    delivered = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: delivered.append(text))
    claimed = repo.claim(limit=1, lease_seconds=0.15)
    assert len(claimed) == 1
    assert paper_telegram.deliver_paper_telegram(
        outbox_db.tmp_path / "trial.json", outbox_db.tmp_path / "receipts.json", outbox=Repo(),
    ) == 60
    assert delivered == []  # active lease from another worker is not double-delivered

    real_time.sleep(0.2)
    delivered.clear()
    # Worker B starts fresh (restart) and drains after fallback interval / restart scan.
    assert paper_telegram.deliver_paper_telegram(
        outbox_db.tmp_path / "trial.json", outbox_db.tmp_path / "receipts.json", outbox=Repo(),
    ) == 60
    assert len(delivered) == 1 and "RELIANCE" in delivered[0]


def test_legacy_bootstrap_and_durable_outbox_coexist_without_duplicate_send(outbox_db, monkeypatch):
    Repo = _postgres_outbox_class()
    repo = Repo()
    since = _enable_paper_telegram()
    traded_at = datetime.now(timezone.utc)
    position = {
        "id": "legacy-pos", "symbol": "SBIN", "quantity": 5, "entry_price": 800.0,
        "created_at": traded_at.isoformat(), "closed_at": None, "status": "OPEN",
    }
    ledger = outbox_db.tmp_path / "trial.json"
    receipts = outbox_db.tmp_path / "receipts.json"
    telegram.write_json(ledger, {"positions": [position]})

    event_id = f"{position['id']}:fill:{traded_at.isoformat()}"
    entry = _event_entry(position["id"], "fill", traded_at, symbol="SBIN")
    repo.enqueue(entry["event_name"], entry["payload"], entry["idempotency_key"])

    sent = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: sent.append(text))
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert len(sent) == 1 and "SBIN" in sent[0]
    assert event_id in telegram.read_json(receipts)["sent"]
    assert repo.fetch_pending() == []
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_paper_telegram_loop_wakes_immediately_and_uses_fallback(outbox_db, monkeypatch):
    Repo = _postgres_outbox_class()
    repo = Repo()
    _enable_paper_telegram()

    delivered = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: delivered.append(text))
    ledger = outbox_db.tmp_path / "trial.json"
    receipts = outbox_db.tmp_path / "receipts.json"

    class FakeWakeup:
        def __init__(self):
            self.waits = []
            self.calls = 0
            self.block = asyncio.Event()

        async def wait_async(self, channel, timeout):
            self.waits.append((channel, timeout))
            self.calls += 1
            if self.calls == 1:
                # First drain sees nothing; a commit then publishes a wake-up.
                return True
            await self.block.wait()
            return True

    wakeup = FakeWakeup()
    task = asyncio.create_task(paper_telegram_loop_task(ledger, wakeup, repo))
    try:
        await asyncio.sleep(0.2)
        # First drain found nothing and loop is now waiting on wakeup (not idle-polling constantly).
        count_after_idle = len(delivered)
        entry = _event_entry("pos-wake", symbol="LT")
        repo.enqueue(entry["event_name"], entry["payload"], entry["idempotency_key"])
        # Simulate wake-up for the pending wait: enqueue happened after first drain,
        # so trigger loop's wait completion.
        wakeup.block.set()
        for _ in range(50):
            if delivered:
                break
            await asyncio.sleep(0.05)
        assert count_after_idle == 0
        assert len(delivered) == 1 and "LT" in delivered[0]
        assert wakeup.waits, "loop must wait on wakeup rather than plain sleep"
        assert all(t == 60 for _ch, t in wakeup.waits)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def paper_telegram_loop_task(ledger, wakeup, repo):
    return paper_telegram.paper_telegram_loop(ledger, wakeup=wakeup, outbox=repo, channel="test:wake:paper")


def test_outbox_rows_are_uncommitted_inside_transaction_until_save_state_commit(outbox_db, monkeypatch):
    from sqlalchemy.pool import NullPool

    from core import state_store
    from core.postgres_outbox import PostgresOutboxRepository
    from db.models import OutboxEvent

    real_enqueue_many = PostgresOutboxRepository.enqueue_many
    visibility_before_commit = []
    # Dedicated NullPool engine guarantees a genuinely separate physical connection.
    separate_engine = create_engine(
        outbox_db.engine.url,
        connect_args={"options": f"-csearch_path={outbox_db.schema}"},
        poolclass=NullPool,
    )
    separate_factory = sessionmaker(separate_engine, expire_on_commit=False)

    def observing_enqueue_many(self, entries, *, session=None):
        result = real_enqueue_many(self, entries, session=session)
        with separate_factory() as other_session:
            visibility_before_commit.append(other_session.scalar(select(func.count(OutboxEvent.id))))
        return result

    monkeypatch.setattr(PostgresOutboxRepository, "enqueue_many", observing_enqueue_many)
    try:
        entry = _event_entry("isolated-pos")
        assert state_store.save_state(
            "isolated_state", {"cash": 10}, authoritative=True, outbox_events=[entry],
        ) is True
    finally:
        separate_engine.dispose()

    assert visibility_before_commit == [0]
    with outbox_db.sync_factory() as check:
        assert check.scalar(select(func.count(OutboxEvent.id))) == 1


def test_paper_trial_close_enqueues_exit_event_once_and_delivers_both_in_order(outbox_db, monkeypatch):
    from core.intraday.paper_trial import PaperTrialDesk
    from db.models import OutboxEvent

    _enable_paper_telegram()
    ledger = outbox_db.tmp_path / "trial.json"
    receipts = outbox_db.tmp_path / "receipts.json"
    trial = PaperTrialDesk(ledger, db_key="phase2_tg_exit")
    pos = trial.execute_buy("TCS", 2, 90, 120, entry_price=100)
    trial.close_position(pos["id"], exit_price=110, reason="TARGET_HIT")

    Repo = _postgres_outbox_class()
    repo = Repo()
    pending = repo.fetch_pending(limit=10)
    assert len(pending) == 2
    assert {row["payload"]["kind"] for row in pending} == {"fill", "exit"}
    assert len({row["idempotency_key"] for row in pending}) == 2

    # Unrelated re-save does not enqueue duplicates or reset statuses.
    trial.set_risk_config({"fee_bps": 5})
    assert len(repo.fetch_pending(limit=10)) == 2

    delivered = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: delivered.append(text))
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert len(delivered) == 2
    assert "Paper buy filled" in delivered[0] and "Paper position closed" in delivered[1]
    assert repo.count_pending() == 0
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert len(delivered) == 2


@pytest.mark.asyncio
async def test_async_save_state_stages_outbox_and_wakes_after_commit(outbox_db):
    from core import state_store
    from db.models import AppStateRecord, OutboxEvent

    seen = []

    class AsyncSpyWakeup:
        def publish(self, channel, payload=None):
            raise AssertionError("async path must not block loop via sync publish when apublish exists")

        async def apublish(self, channel, payload=None):
            with outbox_db.sync_factory() as session:
                record = session.query(AppStateRecord).filter_by(namespace="data_json", key="async_state").one()
                count = session.scalar(select(func.count(OutboxEvent.id)))
                seen.append((channel, record.payload_json.get("cash"), count))
            return True

    wakeup = AsyncSpyWakeup()
    entry = _event_entry("async-pos")
    ok = await state_store.async_save_state(
        "async_state", {"cash": 777.0}, authoritative=True,
        outbox_events=[entry], wakeup_channel="test:async-wake", wakeup=wakeup,
    )
    assert ok is True
    assert seen == [("test:async-wake", 777.0, 1)]

    # A failure staging the outbox rolls back the state row too (one transaction).
    bad_entry = {"event_name": "", "idempotency_key": "bad-key", "payload": {}}
    with pytest.raises(state_store.PersistenceError):
        await state_store.async_save_state(
            "async_state_fail", {"cash": 1.0}, authoritative=True,
            outbox_events=[bad_entry],
        )
    with outbox_db.sync_factory() as session:
        from sqlalchemy import select as sa_select
        assert session.scalar(sa_select(AppStateRecord).where(AppStateRecord.key == "async_state_fail")) is None



@pytest.mark.asyncio
async def test_paper_telegram_loop_fallback_timeout_still_delivers_without_wakeup(outbox_db, monkeypatch):
    Repo = _postgres_outbox_class()
    repo = Repo()
    _enable_paper_telegram()
    delivered = []
    monkeypatch.setattr(telegram, "send_telegram", lambda creds, text, **kw: delivered.append(text))
    ledger = outbox_db.tmp_path / "trial.json"

    entry = _event_entry("pos-fallback", symbol="AXISBANK")
    # Insert after first empty drain so only a fallback wake can deliver it without publish.
    state = {"inserted": False}

    class TimeoutWakeup:
        async def wait_async(self, channel, timeout):
            if not state["inserted"]:
                state["inserted"] = True
                repo.enqueue(entry["event_name"], entry["payload"], entry["idempotency_key"])
            # Simulate a bounded fallback timeout (return False without Redis message).
            await asyncio.sleep(0.01)
            return False

    task = asyncio.create_task(paper_telegram.paper_telegram_loop(ledger, wakeup=TimeoutWakeup(), outbox=repo))
    try:
        for _ in range(50):
            if delivered:
                break
            await asyncio.sleep(0.05)
        assert len(delivered) == 1 and "AXISBANK" in delivered[0]
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


# --- Task 5: Failed persistence, duplicate delivery, and restart regressions ---


def test_failed_trial_persist_does_not_enqueue_outbox_event(outbox_db, monkeypatch):
    from core import state_store
    from core.intraday.paper_trial import PaperTrialDesk
    from db.models import OutboxEvent

    _enable_paper_telegram()
    trial = PaperTrialDesk(outbox_db.tmp_path / "failed-trial.json", db_key="phase2_failed_outbox")

    with monkeypatch.context() as outage:
        outage.setattr(state_store, "save_state", lambda *args, **kwargs: False)
        with pytest.raises(RuntimeError):
            trial.execute_buy("TCS", 2, 90, 120, entry_price=100)

    assert trial.positions == []
    assert trial.execution_suspended is True
    with outbox_db.sync_factory() as session:
        assert session.scalar(select(func.count(OutboxEvent.id))) == 0


def test_concurrent_paper_telegram_workers_deliver_event_once(outbox_db, monkeypatch, tmp_path):
    import time
    from concurrent.futures import ThreadPoolExecutor

    Repo = _postgres_outbox_class()
    repo = Repo()
    _enable_paper_telegram()
    entry = _event_entry("pos-concurrent-worker", symbol="TCS")
    repo.enqueue(entry["event_name"], entry["payload"], entry["idempotency_key"])

    delivered = []

    def slow_send(creds, text, **kwargs):
        time.sleep(0.05)
        delivered.append(text)

    monkeypatch.setattr(telegram, "send_telegram", slow_send)
    ledger = tmp_path / "trial.json"
    receipts = tmp_path / "receipts.json"

    def worker(_):
        return paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=Repo())

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, range(2)))

    assert results == [60, 60]
    assert len(delivered) == 1 and "TCS" in delivered[0]
    assert repo.get_event_by_idempotency_key(entry["idempotency_key"])["status"] == "DISPATCHED"
