"""Stabilization regressions for paper Telegram polling and legacy migration."""

from datetime import datetime, timedelta, timezone
import asyncio
from contextlib import suppress

import pytest
from core import telegram
from core.intraday import paper_telegram


def _enable(monkeypatch):
    since = datetime.now(timezone.utc) - timedelta(minutes=5)
    monkeypatch.setattr(telegram, "CONFIG_PATH", "/tmp/paper-telegram-config.json")
    monkeypatch.setattr(telegram, "read_json", lambda _path: {
        "bot_token": "123:abc",
        "chat_id": "-100",
        "paper_trades_since": since.isoformat(),
    })
    monkeypatch.setattr(telegram, "telegram_credentials", lambda _config: ("123:abc", "-100"))
    return since


class FakeOutbox:
    def __init__(self):
        self.entries = {}
        self.delivered = []
        self.enqueued = []

    def enqueue_many(self, entries):
        for entry in entries:
            self.enqueued.append(entry)
            self.entries.setdefault(entry["idempotency_key"], {
                "id": entry["idempotency_key"],
                "idempotency_key": entry["idempotency_key"],
                "event_name": entry["event_name"],
                "payload": entry["payload"],
            })

    def claim(self, **_kwargs):
        rows = [{**row, "claim_token": "fake-token"} for row in self.entries.values()]
        self.entries.clear()
        return rows

    def mark_dispatched(self, _event_id, claim_token=None):
        assert claim_token == "fake-token"
        return True

    def mark_pending(self, _event_id, claim_token=None):
        assert claim_token in ("fake-token", None)
        return True

    def mark_failed(self, *_args, **_kwargs):
        return True


def test_idle_delay_defaults_to_60_seconds(monkeypatch, tmp_path):
    _enable(monkeypatch)
    monkeypatch.setattr(telegram, "telegram_credentials", lambda _config: None)

    assert paper_telegram.deliver_paper_telegram(
        tmp_path / "paper_auto_trial.json", tmp_path / "paper_telegram_receipts.json",
    ) == 60


def test_idle_delay_is_configurable(monkeypatch, tmp_path):
    _enable(monkeypatch)
    monkeypatch.setenv("PAPER_TELEGRAM_IDLE_POLL_SECONDS", "17")
    monkeypatch.setattr(telegram, "telegram_credentials", lambda _config: None)

    assert paper_telegram.deliver_paper_telegram(
        tmp_path / "paper_auto_trial.json", tmp_path / "paper_telegram_receipts.json",
    ) == 17


@pytest.mark.asyncio
async def test_wakeup_rechecks_durable_outbox_without_waiting_for_idle_timeout(monkeypatch, tmp_path):
    calls = []
    delivered = asyncio.Event()
    wait_started = asyncio.Event()

    def deliver(*_args, **_kwargs):
        calls.append(True)
        if len(calls) == 2:
            delivered.set()
        return 60

    class Wakeup:
        async def wait_async(self, _channel, timeout):
            assert timeout == 60
            wait_started.set()
            if len(calls) == 1:
                return True
            await asyncio.Future()

    monkeypatch.setattr(paper_telegram, "deliver_paper_telegram", deliver)
    task = asyncio.create_task(paper_telegram.paper_telegram_loop(
        tmp_path / "paper_auto_trial.json", wakeup=Wakeup(), channel="test:paper",
    ))
    try:
        await asyncio.wait_for(wait_started.wait(), timeout=1)
        await asyncio.wait_for(delivered.wait(), timeout=1)
        assert len(calls) == 2
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_worker_uses_30_second_wait_after_delivery_error(monkeypatch, tmp_path):
    wait_started = asyncio.Event()

    def fail(*_args, **_kwargs):
        raise RuntimeError("transient")

    class Wakeup:
        async def wait_async(self, _channel, timeout):
            assert timeout == 30
            wait_started.set()
            await asyncio.Future()

    monkeypatch.setattr(paper_telegram, "deliver_paper_telegram", fail)
    task = asyncio.create_task(paper_telegram.paper_telegram_loop(
        tmp_path / "paper_auto_trial.json", wakeup=Wakeup(), channel="test:paper",
    ))
    try:
        await asyncio.wait_for(wait_started.wait(), timeout=1)
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def test_legacy_events_migrate_once_and_are_delivered(monkeypatch, tmp_path):
    since = _enable(monkeypatch)
    ledger = tmp_path / "paper_auto_trial.json"
    receipts = tmp_path / "paper_telegram_receipts.json"
    position = {
        "id": "legacy-1", "symbol": "TCS", "quantity": 2, "entry_price": 100,
        "created_at": since.isoformat(), "closed_at": None,
    }
    documents = {
        str(ledger): {"positions": [position]},
        str(tmp_path / "paper_telegram_outbox.json"): None,
        str(receipts): {},
    }
    reads = []
    def load(path, default):
        reads.append(str(path))
        value = documents.get(str(path))
        if value is None and callable(default):
            return default()
        return value if value is not None else default

    monkeypatch.setattr(paper_telegram, "_load_document", load)
    repo = FakeOutbox()
    stored_marker = {}
    from core import state_store

    monkeypatch.setattr(state_store, "load_state", lambda key, **kwargs: stored_marker.get(key, kwargs.get("default")))

    def save_state(key, payload, **kwargs):
        stored_marker[key] = payload
        repo.enqueue_many(kwargs.get("outbox_events", []))
        return True

    monkeypatch.setattr(state_store, "save_state", save_state)
    sent = []
    monkeypatch.setattr(telegram, "send_paper_message", lambda _creds, _config, text: sent.append(text))
    monkeypatch.setattr(telegram, "send_telegram", lambda *_args, **_kwargs: sent.append("sent"))

    delay = paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo)
    assert delay == 60
    assert len(sent) == 1 and "TCS" in sent[0]
    legacy_reads = [path for path in reads if path in {str(ledger), str(tmp_path / "paper_telegram_outbox.json")}]

    paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo)
    assert [path for path in reads if path in {str(ledger), str(tmp_path / "paper_telegram_outbox.json")}] == legacy_reads


def test_repeated_migration_deduplicates_events(monkeypatch, tmp_path):
    since = _enable(monkeypatch)
    position = {
        "id": "legacy-dup", "symbol": "INFY", "quantity": 1, "entry_price": 10,
        "created_at": since.isoformat(),
    }
    ledger = tmp_path / "paper_auto_trial.json"
    monkeypatch.setattr(paper_telegram, "_load_document", lambda path, default:
        {"positions": [position]} if str(path) == str(ledger) else (default() if callable(default) else {}))
    from core import state_store

    repo = FakeOutbox()
    monkeypatch.setattr(state_store, "load_state", lambda _key, **kwargs: kwargs.get("default"))

    def save_state(key, payload, **kwargs):
        repo.enqueue_many(kwargs.get("outbox_events", []))
        return True

    monkeypatch.setattr(state_store, "save_state", save_state)
    monkeypatch.setattr(telegram, "send_paper_message", lambda *_args: None)
    monkeypatch.setattr(telegram, "send_telegram", lambda *_args, **_kwargs: None)
    for _ in range(2):
        paper_telegram._migrate_legacy_outbox(ledger, since)
    assert len(repo.enqueued) == 2
    assert len(repo.entries) == 1


def test_migration_marker_is_scoped_to_resolved_ledger_path(monkeypatch, tmp_path):
    since = _enable(monkeypatch)
    ledger_a = tmp_path / "account-a" / "paper_auto_trial.json"
    ledger_b = tmp_path / "account-b" / "paper_auto_trial.json"
    position_a = {
        "id": "legacy-a", "symbol": "TCS", "quantity": 1, "entry_price": 10,
        "created_at": since.isoformat(),
    }
    position_b = {
        "id": "legacy-b", "symbol": "INFY", "quantity": 1, "entry_price": 20,
        "created_at": since.isoformat(),
    }
    documents = {
        str(ledger_a): {"positions": [position_a]},
        str(ledger_b): {"positions": [position_b]},
    }
    reads = []

    def load_document(path, default):
        reads.append(str(path))
        value = documents.get(str(path))
        return value if value is not None else (default() if callable(default) else default)

    monkeypatch.setattr(paper_telegram, "_load_document", load_document)
    from core import state_store

    repo = FakeOutbox()
    stored_markers = {}
    monkeypatch.setattr(
        state_store, "load_state",
        lambda key, **kwargs: stored_markers.get(key, kwargs.get("default")),
    )

    def save_state(key, payload, **kwargs):
        stored_markers[key] = payload
        repo.enqueue_many(kwargs.get("outbox_events", []))
        return True

    monkeypatch.setattr(state_store, "save_state", save_state)

    paper_telegram._migrate_legacy_outbox(ledger_a, since)
    reads_after_a = list(reads)
    paper_telegram._migrate_legacy_outbox(ledger_a, since)
    assert reads == reads_after_a
    paper_telegram._migrate_legacy_outbox(ledger_b, since)

    assert {entry["payload"]["position"]["symbol"] for entry in repo.enqueued} == {"TCS", "INFY"}


def test_unavailable_durable_store_keeps_legacy_delivery(monkeypatch, tmp_path):
    since = _enable(monkeypatch)
    ledger = tmp_path / "paper_auto_trial.json"
    position = {
        "id": "fallback", "symbol": "WIPRO", "quantity": 1, "entry_price": 10,
        "created_at": since.isoformat(),
    }
    monkeypatch.setattr(paper_telegram, "_load_document", lambda path, default:
        {"positions": [position]} if str(path) == str(ledger) else (default() if callable(default) else {}))
    from core import state_store

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(state_store, "load_state", unavailable)
    monkeypatch.setattr(state_store, "save_state", unavailable)
    sent = []
    monkeypatch.setattr(telegram, "send_paper_message", lambda _creds, _config, text: sent.append(text))
    monkeypatch.setattr(telegram, "send_telegram", lambda *_args, **_kwargs: None)

    paper_telegram.deliver_paper_telegram(ledger, tmp_path / "receipts.json", outbox=FakeOutbox())
    assert len(sent) == 1 and "WIPRO" in sent[0]
