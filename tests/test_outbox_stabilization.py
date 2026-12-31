"""Regression coverage for atomic PostgreSQL outbox claim fencing."""
from __future__ import annotations

import os
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def outbox_repo(monkeypatch):
    url = os.environ.get("PAPER_PHASE2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PAPER_PHASE2_TEST_DATABASE_URL must point to disposable PostgreSQL")
    from db import database
    from db.models import OutboxEvent
    from core.postgres_outbox import PostgresOutboxRepository

    schema = f"outbox_stable_{uuid4().hex}"
    engine = create_engine(url.replace("postgresql://", "postgresql+psycopg2://"),
                           connect_args={"options": f"-csearch_path={schema}"})
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        OutboxEvent.__table__.create(conn)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "sync_session_factory", factory)
    yield PostgresOutboxRepository(), factory
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()


def _claim(repo, key, *, lease=60):
    repo.enqueue("stabilization.test", {}, key)
    return repo.claim(limit=1, event_name="stabilization.test", lease_seconds=lease)[0]


@pytest.mark.parametrize("transition", ["dispatched", "failed", "pending", "alias_delivered", "alias_sent", "release"])
def test_claimed_transition_rejects_missing_or_empty_token(outbox_repo, transition):
    repo, _ = outbox_repo
    row = _claim(repo, f"missing-{transition}")
    fn = {
        "dispatched": lambda token: repo.mark_dispatched(row["id"], claim_token=token),
        "failed": lambda token: repo.mark_failed(row["id"], "oops", claim_token=token),
        "pending": lambda token: repo.mark_pending(row["id"], claim_token=token),
        "alias_delivered": lambda token: repo.mark_delivered(row["id"], claim_token=token),
        "alias_sent": lambda token: repo.mark_sent(row["id"], claim_token=token),
        "release": lambda token: repo.release(row["id"], claim_token=token),
    }[transition]
    for token in (None, ""):
        with pytest.raises((ValueError, TypeError)):
            fn(token)
    assert repo.get_event(row["id"])["status"] == "CLAIMED"


def test_wrong_token_leaves_claim_unchanged(outbox_repo):
    repo, _ = outbox_repo
    row = _claim(repo, "wrong-token")
    before = repo.get_event(row["id"])
    assert repo.mark_dispatched(row["id"], claim_token="wrong") is False
    assert repo.mark_failed(row["id"], "no", claim_token="wrong") is False
    assert repo.mark_pending(row["id"], claim_token="wrong") is False
    after = repo.get_event(row["id"])
    assert (after["status"], after["retry_count"], after["last_error"]) == (before["status"], before["retry_count"], before["last_error"])


def test_expired_worker_cannot_overwrite_reclaimed_claim(outbox_repo):
    repo, _ = outbox_repo
    old = _claim(repo, "expired-token", lease=-1)
    new = repo.claim(limit=1, event_name="stabilization.test", lease_seconds=60)[0]
    assert new["id"] == old["id"] and new["claim_token"] != old["claim_token"]
    for transition in (
        lambda: repo.mark_dispatched(old["id"], claim_token=old["claim_token"]),
        lambda: repo.mark_failed(old["id"], "stale", claim_token=old["claim_token"]),
        lambda: repo.mark_pending(old["id"], claim_token=old["claim_token"]),
    ):
        assert transition() is False
    assert repo.get_event(old["id"])["status"] == "CLAIMED"


def test_atomic_conditional_claim_transition_allows_only_one_racer(outbox_repo):
    repo, _ = outbox_repo
    row = _claim(repo, "race-token")
    barrier = threading.Barrier(2)
    results = []
    def transition():
        barrier.wait()
        results.append(repo.mark_pending(row["id"], claim_token=row["claim_token"]))
    threads = [threading.Thread(target=transition) for _ in range(2)]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    assert sorted(results) == [False, True]


def test_mark_failed_keeps_retry_and_dead_letter_semantics(outbox_repo):
    repo, _ = outbox_repo
    row = _claim(repo, "retry-token")
    assert repo.mark_failed(row["id"], "first", max_retries=2, claim_token=row["claim_token"])
    current = repo.get_event(row["id"])
    assert current["status"] == "PENDING" and current["retry_count"] == 1
    row = repo.claim(limit=1, event_name="stabilization.test")[0]
    assert repo.mark_failed(row["id"], "second", max_retries=2, claim_token=row["claim_token"])
    current = repo.get_event(row["id"])
    assert current["status"] == "FAILED" and current["retry_count"] == 2
    row = _claim(repo, "unlimited-retries")
    assert repo.mark_failed(row["id"], "retry", max_retries=None, claim_token=row["claim_token"])
    assert repo.get_event(row["id"])["status"] == "PENDING"


def test_sqlite_atomic_transition_uses_same_claim_fence():
    from core.postgres_outbox import PostgresOutboxRepository
    from db.models import OutboxEvent

    engine = create_engine("sqlite://")
    OutboxEvent.__table__.create(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    repo = PostgresOutboxRepository(factory)
    row_id = repo.enqueue("stabilization.sqlite", {}, "sqlite-fence")
    claim = repo.claim(limit=1)
    assert claim[0]["id"] == row_id
    assert repo.mark_failed(row_id, "retry", max_retries=None, claim_token=claim[0]["claim_token"])
    assert repo.get_event(row_id)["status"] == "PENDING"
    engine.dispose()
