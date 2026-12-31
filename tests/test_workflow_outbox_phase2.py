"""Phase 2 tests for workflow outbox wake-up dispatch and PostgreSQL repository integration."""

from __future__ import annotations

import io
import json
import os
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


def _postgres_outbox():
    from core.postgres_outbox import PostgresOutboxRepository

    return PostgresOutboxRepository()


@pytest.fixture
def pg_outbox_db(monkeypatch):
    url = os.environ.get("PAPER_PHASE2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PAPER_PHASE2_TEST_DATABASE_URL must point to disposable PostgreSQL")
    from db import database
    from db.models import OutboxEvent

    schema = f"wf_outbox_{uuid4().hex}"
    engine = create_engine(
        url.replace("postgresql://", "postgresql+psycopg2://"),
        connect_args={"options": f"-csearch_path={schema}"},
    )
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        OutboxEvent.__table__.create(conn)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "sync_session_factory", factory)
    yield SimpleNamespace(factory=factory, engine=engine)
    with engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    engine.dispose()


class _InMemoryOutboxRepo:
    def __init__(self, events=None):
        self.events = list(events or [])
        self.fetch_calls = 0
        self.dispatched = []
        self.failed = []
        self._lock = threading.Lock()

    def fetch_pending(self, limit=20):
        with self._lock:
            self.fetch_calls += 1
            return [dict(ev) for ev in self.events if ev["id"] not in self.dispatched][:limit]

    def mark_dispatched(self, event_id, claim_token=None):
        with self._lock:
            self.dispatched.append(event_id)
        return True

    def mark_failed(self, event_id, error, max_retries=5, claim_token=None):
        with self._lock:
            self.failed.append((event_id, error, max_retries))
        return True

    def add(self, event):
        with self._lock:
            self.events.append(event)


def _wf_event(eid="ev-1"):
    return {
        "id": eid,
        "event_name": "trade.signal",
        "idempotency_key": f"idem-{eid}",
        "payload": {"symbol": "TCS", "price": 100.0},
        "payload_json": json.dumps({"symbol": "TCS", "price": 100.0}),
        "retry_count": 0,
    }


def _ok_response():
    class Resp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    return Resp(b'{"ok": true}')


def test_default_dispatch_uses_long_fallback_timeout_not_one_second():
    from core.workflows.outbox import OutboxDispatcher

    repo = _InMemoryOutboxRepo()
    dispatcher = OutboxDispatcher(repository=repo, event_key="k")
    assert dispatcher.poll_interval >= 15, "idle workflow polling must not default to 1 second"

    explicit = OutboxDispatcher(repository=repo, event_key="k", poll_interval=12.0)
    assert explicit.poll_interval == 12.0


def test_worker_loop_waits_on_wakeup_with_fallback_timeout():
    from core.workflows.outbox import OutboxDispatcher

    repo = _InMemoryOutboxRepo()

    class ScriptedWakeup:
        def __init__(self):
            self.calls = []

        def wait(self, channel, timeout, **kwargs):
            self.calls.append((channel, timeout, kwargs.get("stop_event")))
            if len(self.calls) == 3:
                dispatcher._stop_event.set()
            return len(self.calls) == 1  # first = Redis wake-up, second = fallback timeout

    wakeup = ScriptedWakeup()
    dispatcher = OutboxDispatcher(repository=repo, event_key="k", poll_interval=30.0, wakeup=wakeup)
    dispatcher._worker_loop()

    assert len(wakeup.calls) == 3
    assert all(channel == wakeup.calls[0][0] and channel for channel, _t, _s in wakeup.calls)
    assert all(timeout == 30.0 for _c, timeout, _s in wakeup.calls)
    assert all(stop is dispatcher._stop_event for _c, _t, stop in wakeup.calls)
    assert repo.fetch_calls >= 3


def test_idle_worker_stops_one_second_polling_and_wakes_immediately_on_event(monkeypatch):
    import urllib.request

    from core.workflows.outbox import OutboxDispatcher

    posted = []

    def fake_urlopen(req, timeout=None):
        posted.append(json.loads(req.data.decode()))
        return _ok_response()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    class BlockingWakeup:
        def __init__(self):
            self._event = threading.Event()
            self.timeouts = []

        def wait(self, channel, timeout, stop_event=None):
            self.timeouts.append(timeout)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if stop_event is not None and stop_event.is_set():
                    return False
                if self._event.wait(min(0.05, max(0.0, deadline - time.monotonic()))):
                    self._event.clear()
                    return True
            return False

        def wake(self):
            self._event.set()

    wakeup = BlockingWakeup()
    repo = _InMemoryOutboxRepo([_wf_event("initial")])
    dispatcher = OutboxDispatcher(
        repository=repo, event_key="test-key", poll_interval=30.0, wakeup=wakeup,
    )
    dispatcher.start()
    thread = dispatcher._thread
    try:
        time.sleep(1.25)
        # Initial drain happened once; one-second idle polling would have polled >= 2 more times.
        assert repo.fetch_calls == 1
        assert repo.dispatched == ["initial"]

        repo.add(_wf_event("woken"))
        wakeup.wake()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and repo.dispatched != ["initial", "woken"]:
            time.sleep(0.02)
        assert repo.dispatched == ["initial", "woken"]
        assert len(posted) == 2
        assert posted[0]["id"] == "idem-initial"
    finally:
        dispatcher.stop(timeout=2.0)
    assert thread is not None and not thread.is_alive()


def test_fallback_timeout_still_dispatches_when_redis_wakeup_is_lost(monkeypatch):
    import urllib.request

    from core.workflows.outbox import OutboxDispatcher

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _ok_response())
    repo = _InMemoryOutboxRepo()

    class LostWakeup:
        def __init__(self):
            self.waits = 0

        def wait(self, channel, timeout, **kwargs):
            self.waits += 1
            if self.waits == 1:
                # Event arrives in PostgreSQL without a Redis wake-up.
                repo.add(_wf_event("lost-wake"))
            else:
                dispatcher._stop_event.set()
            return False  # fallback timeout elapsed, no message received

    wakeup = LostWakeup()
    dispatcher = OutboxDispatcher(
        repository=repo, event_key="test-key", poll_interval=20.0, wakeup=wakeup, backoff_base=0.0,
    )
    dispatcher._worker_loop()

    assert wakeup.waits == 2
    assert repo.dispatched == ["lost-wake"]


def test_dispatcher_stop_interrupts_real_redis_wakeup_bounded_wait():
    from core.cache import RedisWakeup
    from core.workflows.outbox import OutboxDispatcher

    wakeup = RedisWakeup(
        url="redis://127.0.0.1:1/14", connect_timeout=0.1, socket_timeout=0.1,
    )
    dispatcher = OutboxDispatcher(
        repository=_InMemoryOutboxRepo(), event_key="test-key", poll_interval=60.0, wakeup=wakeup,
    )
    dispatcher.start()
    thread = dispatcher._thread
    time.sleep(0.1)
    dispatcher.stop(timeout=2.0)
    assert thread is not None and not thread.is_alive()


def test_postgres_outbox_repository_works_with_dispatcher_success_and_retries(pg_outbox_db, monkeypatch):
    import urllib.request

    from core.workflows.outbox import OutboxDispatcher

    repo = _postgres_outbox()
    dispatcher = OutboxDispatcher(
        repository=repo, event_key="test-key", max_retries=2, backoff_base=0.0, batch_size=10,
    )

    # 1. Confirmed dispatch marks DISPATCHED with deterministic Inngest id.
    repo.enqueue("trade.signal", {"symbol": "INFY"}, "wf-key-success")
    bodies = []

    def ok_urlopen(req, timeout=None):
        bodies.append(json.loads(req.data.decode()))
        return _ok_response()

    monkeypatch.setattr(urllib.request, "urlopen", ok_urlopen)
    assert dispatcher.dispatch_pending() == 1
    assert len(bodies) == 1 and bodies[0]["id"] == "wf-key-success"
    assert repo.fetch_pending() == []
    assert repo.get_event_by_idempotency_key("wf-key-success")["status"] == "DISPATCHED"

    # 2. Non-retryable HTTP 400 dead-letters immediately (unchanged behavior).
    repo.enqueue("trade.signal", {"symbol": "SBIN"}, "wf-key-bad-request")

    def bad_request(req, timeout=None):
        raise HTTPError(req.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error":"bad"}'))

    monkeypatch.setattr(urllib.request, "urlopen", bad_request)
    assert dispatcher.dispatch_pending() == 0
    failed = repo.get_event_by_idempotency_key("wf-key-bad-request")
    assert failed["status"] == "FAILED" and failed["retry_count"] == 1

    # 3. Retryable HTTP 500 / 429 retries up to max_retries then dead-letters.
    repo.enqueue("trade.signal", {"symbol": "TCS"}, "wf-key-server-error")

    def server_error(req, timeout=None):
        raise HTTPError(req.full_url, 500, "Server Error", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", server_error)
    assert dispatcher.dispatch_pending() == 0
    row = repo.get_event_by_idempotency_key("wf-key-server-error")
    assert row["status"] == "PENDING" and row["retry_count"] == 1

    assert dispatcher.dispatch_pending() == 0
    row = repo.get_event_by_idempotency_key("wf-key-server-error")
    assert row["status"] == "FAILED" and row["retry_count"] == 2

    # 4. Disabled dispatcher (no event key) never touches outbox rows.
    repo.enqueue("trade.signal", {"symbol": "ITC"}, "wf-key-disabled")
    disabled = OutboxDispatcher(repository=repo, event_key="", max_retries=2, backoff_base=0.0)
    disabled.event_key = ""
    assert disabled.dispatch_pending() == 0
    assert repo.get_event_by_idempotency_key("wf-key-disabled")["status"] == "PENDING"


def test_postgres_outbox_supports_mark_alias_and_count(pg_outbox_db):
    repo = _postgres_outbox()
    eid = repo.enqueue("trade.signal", {"symbol": "HDFCBANK"}, "mark-alias-key")
    assert repo.count_pending() == 1
    assert repo.mark_pending is not None

    claimed = repo.claim(limit=1)
    # Non-dead-lettering failure (max_retries=None) leaves the event PENDING for retry.
    repo.mark_failed(eid, "temporary outage", max_retries=None, claim_token=claimed[0]["claim_token"])
    row = repo.get_event(eid)
    assert row["status"] == "PENDING" and row["retry_count"] == 1

    claimed = repo.claim(limit=1)
    assert (repo.mark_delivered(eid, claim_token=claimed[0]["claim_token"]) if hasattr(repo, "mark_delivered") else repo.mark_dispatched(eid, claim_token=claimed[0]["claim_token"])) is True
    assert repo.count_pending() == 0
    assert repo.get_event(eid)["status"] == "DISPATCHED"


def test_outbox_claim_token_is_validated_on_mark_transitions(pg_outbox_db):
    repo = _postgres_outbox()
    eid = repo.enqueue("trade.signal", {"symbol": "TCS"}, "claim-token-key")
    claimed = repo.claim(limit=1, event_name="trade.signal")
    assert len(claimed) == 1 and claimed[0]["claim_token"]

    assert repo.mark_dispatched(eid, claim_token="wrong-token") is False
    assert repo.get_event(eid)["status"] == "CLAIMED"
    assert repo.mark_failed(eid, "boom", max_retries=5, claim_token="wrong-token") is False
    assert repo.get_event(eid)["status"] == "CLAIMED"
    assert repo.mark_pending(eid, claim_token="wrong-token") is False
    assert repo.get_event(eid)["status"] == "CLAIMED"

    assert repo.mark_failed(eid, "boom", max_retries=5, claim_token=claimed[0]["claim_token"]) is True
    assert repo.get_event(eid)["status"] == "PENDING"
    reclaimed = repo.claim(limit=1, event_name="trade.signal")
    assert repo.mark_pending(reclaimed[0]["id"], claim_token=reclaimed[0]["claim_token"]) is True
    reclaimed = repo.claim(limit=1, event_name="trade.signal")
    assert repo.mark_dispatched(reclaimed[0]["id"], claim_token=reclaimed[0]["claim_token"]) is True
    assert repo.get_event(reclaimed[0]["id"])["status"] == "DISPATCHED"


def test_enqueue_wakes_dispatcher_promptly_before_long_fallback(pg_outbox_db, monkeypatch):
    import urllib.request

    from core.workflows import outbox as outbox_module
    from core.workflows.outbox import OutboxDispatcher

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _ok_response())

    class SharedWakeup:
        def __init__(self):
            self.events = {}
            self.published = []

        def publish(self, channel, payload="1"):
            self.published.append(channel)
            self.events.setdefault(channel, threading.Event()).set()
            return True

        def wait(self, channel, timeout, stop_event=None):
            event = self.events.setdefault(channel, threading.Event())
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if stop_event is not None and stop_event.is_set():
                    return False
                if event.wait(min(0.05, max(0.0, deadline - time.monotonic()))):
                    event.clear()
                    return True
            return False

    wakeup = SharedWakeup()
    monkeypatch.setattr(outbox_module, "get_default_wakeup", lambda: wakeup)
    repo = _postgres_outbox()
    dispatcher = OutboxDispatcher(
        repository=repo, event_key="test-key", poll_interval=30.0, wakeup=wakeup,
    )
    dispatcher.start()
    try:
        repo.enqueue("trade.signal", {"symbol": "TCS"}, "prompt-wake-key")
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if repo.get_event_by_idempotency_key("prompt-wake-key")["status"] == "DISPATCHED":
                break
            time.sleep(0.02)
        assert outbox_module.workflow_outbox_wakeup_channel() in wakeup.published
        assert repo.get_event_by_idempotency_key("prompt-wake-key")["status"] == "DISPATCHED"
    finally:
        dispatcher.stop(timeout=2.0)
