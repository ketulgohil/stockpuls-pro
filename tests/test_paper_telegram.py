from datetime import datetime, timezone
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import parse_qs

import pytest

from core import telegram
from core.intraday import paper_telegram


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram, "CONFIG_PATH", tmp_path / "telegram.json")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    return tmp_path


def test_settings_are_opt_in_and_destination_changes_pause_alerts(settings):
    with pytest.raises(ValueError, match="Configure Telegram"):
        telegram.set_paper_telegram(True)
    assert telegram.update_telegram_credentials("123:abc", "-100") == {
        "configured": True, "paper_trades_enabled": False,
    }
    assert telegram.set_paper_telegram(True)["paper_trades_enabled"]
    initial = telegram.read_json(telegram.CONFIG_PATH)["paper_trades_since"]
    telegram.set_paper_telegram(True)
    assert telegram.read_json(telegram.CONFIG_PATH)["paper_trades_since"] == initial
    assert telegram.update_telegram_credentials("123:abc", "@another_channel") == {
        "configured": True, "paper_trades_enabled": False,
    }


def test_worker_retries_unconfirmed_exit_without_resending_confirmed_fill(settings, monkeypatch):
    ledger = settings / "trial.json"
    receipts = settings / "receipts.json"
    telegram.write_json(telegram.CONFIG_PATH, {
        "bot_token": "123:abc",
        "chat_id": "-100",
        "paper_trades_since": "2026-12-07T05:00:00+00:00",
    })
    telegram.write_json(ledger, {"positions": [
        {"id": "historical", "created_at": "2026-12-06T09:30:00+05:30"},
        {"id": "first", "symbol": "TEST", "quantity": 4, "entry_price": 100, "exit_price": 94,
         "created_at": "2026-12-07T10:35:00+05:30", "closed_at": "2026-12-07T11:00:00+05:30",
         "status": "CLOSED", "realized_pnl": -24, "exit_reason": "STOP_LOSS_HIT"},
    ]})
    sent = []

    def sender(credentials, message):
        assert credentials == ("123:abc", "-100")
        sent.append(message)
        if len(sent) == 2:
            raise telegram.TelegramError("Rate limited", retry_after=45)

    monkeypatch.setattr(telegram, "send_telegram", sender)
    monkeypatch.setattr(paper_telegram, "_migrate_legacy_outbox", lambda *_args: False)
    monkeypatch.setattr(paper_telegram, "_drain_durable_outbox", lambda *_args: (0, None))
    assert paper_telegram.deliver_paper_telegram(ledger, receipts) == 45
    assert len(telegram.read_json(receipts)["sent"]) == 1

    assert paper_telegram.deliver_paper_telegram(ledger, receipts) == 60
    assert paper_telegram.deliver_paper_telegram(ledger, receipts) == 60
    assert len(sent) == 3
    assert "Paper buy filled" in sent[0] and "10:35:00 IST" in sent[0]
    assert sent[1] == sent[2] and "stop loss hit" in sent[2] and "₹-24.00" in sent[2]
    assert len(telegram.read_json(receipts)["sent"]) == 2

    telegram.set_paper_telegram(False)
    paper_telegram.deliver_paper_telegram(ledger, receipts)
    assert len(sent) == 3


def test_bot_api_confirmation_and_rate_limit(monkeypatch):
    def ok(request, timeout):
        assert timeout == 8
        assert request.get_method() == "POST"
        assert request.full_url.endswith("/bot123:abc/sendMessage")
        assert parse_qs(request.data.decode()) == {"chat_id": ["-100"], "text": ["Paper alert"]}
        return BytesIO(b'{"ok":true}')

    monkeypatch.setattr(telegram, "urlopen", ok)
    telegram.send_telegram(("123:abc", "-100"), "Paper alert")

    def rate_limit(request, timeout):
        raise HTTPError(request.full_url, 429, "Rate limited", {},
                        BytesIO(b'{"ok":false,"parameters":{"retry_after":60}}'))

    monkeypatch.setattr(telegram, "urlopen", rate_limit)
    with pytest.raises(telegram.TelegramError) as error:
        telegram.send_telegram(("123:abc", "-100"), "Paper alert")
    assert error.value.retry_after == 60
    assert "123:abc" not in str(error.value)


def test_worker_idle_polls_use_outbox_not_full_ledger(settings, monkeypatch):
    ledger = settings / "trial.json"
    receipts = settings / "receipts.json"
    telegram.write_json(telegram.CONFIG_PATH, {
        "bot_token": "123:abc",
        "chat_id": "-100",
        "paper_trades_since": "2026-12-07T05:00:00+00:00",
    })
    telegram.write_json(ledger, {"positions": [{
        "id": "legacy", "symbol": "OLD", "quantity": 1, "entry_price": 10,
        "created_at": "2026-12-07T10:35:00+05:30", "closed_at": None, "status": "OPEN",
    }]})
    sent = []
    monkeypatch.setattr(telegram, "send_telegram", lambda credentials, text: sent.append(text))
    monkeypatch.setattr(telegram, "send_paper_message",
                        lambda credentials, config, text: sent.append(text))

    loaded = []
    original = paper_telegram._load_document

    def count_ledger(path, default):
        if str(path) == str(ledger):
            loaded.append(str(path))
        return original(path, default)

    monkeypatch.setattr(paper_telegram, "_load_document", count_ledger)
    class Outbox:
        def __init__(self):
            self.entries = []

        def enqueue_many(self, entries):
            self.entries.extend(entries)

        def claim(self, **_kwargs):
            rows = [{**entry, "id": entry["idempotency_key"], "claim_token": "test"}
                    for entry in self.entries]
            self.entries.clear()
            return rows

        def mark_dispatched(self, *_args, **_kwargs):
            return True

    repo = Outbox()

    def migrate_once(path, since):
        if not repo.entries and not getattr(migrate_once, "done", False):
            migrate_once.done = True
            positions = paper_telegram._load_document(path, dict)["positions"]
            repo.enqueue_many(paper_telegram.build_paper_telegram_outbox_events(path, positions))
        return True

    monkeypatch.setattr(paper_telegram, "_migrate_legacy_outbox", migrate_once)
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert loaded == [str(ledger)]
    assert len(sent) == 1 and "OLD" in sent[0]
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert loaded == [str(ledger)]

    ledger.write_text('{"positions": [{"id": "new", "symbol": "NEW", "quantity": 1, '
                      '"entry_price": 10, "created_at": "2026-12-07T10:35:00+05:30", '
                      '"closed_at": null, "status": "OPEN"}]}')
    assert paper_telegram.deliver_paper_telegram(ledger, receipts, outbox=repo) == 60
    assert loaded == [str(ledger)]
    assert len(sent) == 1 and "OLD" in sent[0] and "NEW" not in sent[0]


def test_published_outbox_delivers_without_reading_full_ledger(settings, monkeypatch):
    ledger = settings / "trial.json"
    receipts = settings / "receipts.json"
    telegram.write_json(telegram.CONFIG_PATH, {
        "bot_token": "123:abc",
        "chat_id": "-100",
        "paper_trades_since": "2026-12-07T05:00:00+00:00",
    })
    telegram.write_json(ledger, {"positions": []})
    paper_telegram.publish_paper_telegram_outbox(ledger, [{
        "id": "fill", "symbol": "TEST", "quantity": 2, "entry_price": 100,
        "created_at": "2026-12-07T10:35:00+05:30", "closed_at": None, "status": "OPEN",
    }])
    sent = []
    monkeypatch.setattr(telegram, "send_telegram", lambda credentials, text: sent.append(text))
    monkeypatch.setattr(paper_telegram, "_migrate_legacy_outbox", lambda *_args: False)
    monkeypatch.setattr(paper_telegram, "_drain_durable_outbox", lambda *_args: (0, None))
    original = paper_telegram._load_document

    def forbid_ledger(path, default):
        assert str(path) != str(ledger)
        return original(path, default)

    monkeypatch.setattr(paper_telegram, "_load_document", forbid_ledger)
    assert paper_telegram.deliver_paper_telegram(ledger, receipts) == 60
    assert len(sent) == 1 and "TEST" in sent[0]


def test_existing_position_can_generate_new_exit_without_historical_fill():
    since = datetime.fromisoformat("2026-12-07T05:00:00+00:00").astimezone(timezone.utc)
    events = paper_telegram._events([{
        "id": "existing", "created_at": "2026-12-07T10:00:00+05:30",
        "closed_at": "2026-12-07T10:35:00+05:30",
    }], since)
    assert [event[2] for event in events] == ["exit"]


def test_routes_require_api_key_and_never_return_credentials(settings, monkeypatch):
    from api import advanced
    from core.auth import verify_api_key

    protected = {
        ("/api/advanced/telegram/config", "GET"),
        ("/api/advanced/telegram/config", "POST"),
        ("/api/advanced/telegram/test", "POST"),
        ("/api/advanced/telegram/paper-trades", "PUT"),
    }
    for route in advanced.router.routes:
        if any((route.path, method) in protected for method in route.methods):
            assert verify_api_key in [dependency.call for dependency in route.dependant.dependencies]
    result = advanced.set_telegram_config(advanced.TelegramConfigRequest(bot_token="123:abc", chat_id="-100"), auth=True)
    assert "123:abc" not in str(result) and "-100" not in str(result)
    assert advanced.get_telegram_config(auth=True) == {"configured": True, "paper_trades_enabled": False}
    delivered = []
    monkeypatch.setattr(telegram, "send_telegram", lambda credentials, text: delivered.append(text))
    advanced.test_telegram(auth=True)
    assert len(delivered) == 1 and "test notification" in delivered[0]
    assert advanced.configure_paper_telegram(advanced.PaperTelegramRequest(enabled=True), auth=True)["paper_trades_enabled"]
