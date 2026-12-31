from __future__ import annotations

import json
import threading

import pytest

from api import alerts


class SharedSyncRedis:
    """Small shared Redis fake for namespaced cache invalidation tests."""

    def __init__(self):
        self.values = {}
        self.published = []
        self.lock = threading.Lock()

    def eval(self, script, numkeys, *args):
        with self.lock:
            if numkeys == 1:
                epoch_key, token, _ttl = args
                return self.values.setdefault(epoch_key, token)
            key, epoch_key, *write = args
            if not write:
                self.values.pop(epoch_key, None)
                return int(self.values.pop(key, None) is not None)
            epoch, encoded, _ttl = write
            if self.values.get(epoch_key) != epoch:
                return 0
            self.values[key] = encoded
            return 1

    def get(self, key):
        return self.values.get(key)

    def publish(self, channel, message):
        self.published.append((channel, message))
        return 1


def _reset_alert_cache():
    alerts._alert_rules_cache._memory.clear()
    alerts._alert_rules_cache._pending.clear()
    alerts._MONITOR_DOCUMENT_CACHE.clear()
    alerts.reset_alert_monitor_persistence()


def test_successful_alert_document_save_invalidates_rule_cache_and_monitor_copy(monkeypatch):
    _reset_alert_cache()
    saved = []
    monkeypatch.setattr(alerts, "save_state", lambda *args, **kwargs: saved.append(args) or True)
    monkeypatch.setattr(alerts, "_document_stamp", lambda _path: (1, 2, 3))
    alerts._MONITOR_DOCUMENT_CACHE[alerts.ALERTS_FILE] = ((1, 2, 3), {"rules": ["old"]})
    calls = []
    cache_key = "_list_alert_rules_cached:():{}"
    alerts._alert_rules_cache._memory.set(alerts._alert_rules_cache._key(cache_key), {"rules": ["stale"]})
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)

    alerts._save_json(alerts.ALERTS_FILE, {"rules": ["new"]}, authoritative=True)

    assert saved
    assert calls == [cache_key]
    assert alerts._MONITOR_DOCUMENT_CACHE[alerts.ALERTS_FILE][1] == {"rules": ["new"]}


def test_failed_alert_document_save_does_not_invalidate(monkeypatch):
    _reset_alert_cache()
    calls = []
    monkeypatch.setattr(alerts, "save_state", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk")))
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)

    with pytest.raises(OSError):
        alerts._save_json(alerts.ALERTS_FILE, {"rules": []}, authoritative=True)

    assert calls == []


def test_false_alert_document_save_does_not_invalidate(monkeypatch):
    _reset_alert_cache()
    calls = []
    monkeypatch.setattr(alerts, "save_state", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)

    with pytest.raises(alerts.AlertError):
        alerts._save_json(alerts.ALERTS_FILE, {"rules": []}, authoritative=True)

    assert calls == []


@pytest.mark.parametrize("failure", ["false", "raises"])
@pytest.mark.parametrize("operation", ["create", "pause", "resume", "delete"])
def test_rule_mutations_fail_closed_when_authoritative_save_fails(monkeypatch, failure, operation):
    _reset_alert_cache()
    existing = {
        "id": "r1", "symbol": "AAPL", "type": "above", "price": 100, "paused": False,
    }
    document = {"rules": [existing.copy()]}
    monkeypatch.setattr(alerts, "_load_json", lambda _path, _default: document)
    calls = []
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)
    if failure == "false":
        monkeypatch.setattr(alerts, "save_state", lambda *_args, **_kwargs: False)
    else:
        monkeypatch.setattr(
            alerts, "save_state",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk unavailable")),
        )

    with pytest.raises(alerts.HTTPException) as exc_info:
        if operation == "create":
            alerts.add_alert_rule(alerts.AlertRule(symbol="MSFT", type="above", price=200), auth=True)
        elif operation in ("pause", "resume"):
            alerts.set_alert_rule_state(
                "r1", alerts.AlertRuleState(paused=operation == "pause"), auth=True
            )
        else:
            alerts.remove_alert_rule("r1", auth=True)

    assert exc_info.value.status_code == 500
    assert calls == []


@pytest.mark.parametrize("operation", ["create", "delete"])
def test_auxiliary_state_save_failure_aborts_rule_mutation(monkeypatch, operation):
    _reset_alert_cache()
    saved_keys = []
    create_id = alerts._alert_id("AAPL", "enter_range", 100.0, "110.0|14|21")
    monkeypatch.setattr(
        alerts, "_load_json",
        lambda path, _default: (
            {"rules": [{"id": "r1", "symbol": "AAPL", "type": "enter_range", "price": 100}]}
            if path == alerts.ALERTS_FILE else {f"sample|{create_id if operation == 'create' else 'r1'}": 101}
        ),
    )
    monkeypatch.setattr(
        alerts, "save_state",
        lambda key, *_args, **_kwargs: saved_keys.append(key) or False,
    )
    invalidations = []
    monkeypatch.setattr(
        alerts._alert_rules_cache, "invalidate_sync", lambda key: invalidations.append(key) or True
    )

    with pytest.raises(alerts.HTTPException) as exc_info:
        if operation == "create":
            alerts.add_alert_rule(
                alerts.AlertRule(symbol="AAPL", type="enter_range", price=100, upper=110),
                auth=True,
            )
        else:
            alerts.remove_alert_rule("r1", auth=True)

    assert exc_info.value.status_code == 500
    assert saved_keys == ["alert_state"]
    assert invalidations == []


@pytest.mark.parametrize("operation", ["create", "delete"])
def test_real_authoritative_auxiliary_save_failure_writes_no_local_snapshot(
    monkeypatch, tmp_path, operation
):
    from db import database

    _reset_alert_cache()
    rules_path = tmp_path / "alerts.json"
    state_path = tmp_path / "alert_state.json"
    existing_rules = {"rules": [{"id": "r1", "symbol": "AAPL", "type": "enter_range", "price": 100}]}
    create_id = alerts._alert_id("AAPL", "enter_range", 100.0, "110.0|14|21")
    monkeypatch.setattr(alerts, "ALERTS_FILE", str(rules_path))
    monkeypatch.setattr(alerts, "ALERT_STATE_FILE", str(state_path))
    monkeypatch.setattr(
        alerts, "_alert_db_key",
        lambda path: "alerts" if path == str(rules_path) else "alert_state",
    )
    monkeypatch.setattr(
        alerts, "_load_json",
        lambda path, _default: (
            existing_rules.copy()
            if path == str(rules_path)
            else {f"sample|{create_id if operation == 'create' else 'r1'}": 101}
        ),
    )
    session_count = []

    class FailingCommitSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _statement):
            return type("Result", (), {"rowcount": 1})()

        def commit(self):
            raise OSError("database commit failed")

        def rollback(self):
            pass

    def session_factory():
        session_count.append(True)
        return FailingCommitSession()

    monkeypatch.setattr(database, "sync_session_factory", session_factory)
    invalidations = []
    monkeypatch.setattr(
        alerts._alert_rules_cache,
        "invalidate_sync",
        lambda key: invalidations.append(key) or True,
    )

    with pytest.raises(alerts.HTTPException) as exc_info:
        if operation == "create":
            alerts.add_alert_rule(
                alerts.AlertRule(symbol="AAPL", type="enter_range", price=100, upper=110),
                auth=True,
            )
        else:
            alerts.remove_alert_rule("r1", auth=True)

    assert exc_info.value.status_code == 500
    assert not state_path.exists()
    assert not rules_path.exists()
    assert session_count == [True]
    assert invalidations == []


def test_real_authoritative_rule_save_failure_does_not_write_local_snapshot(monkeypatch, tmp_path):
    from db import database

    _reset_alert_cache()
    rules_path = tmp_path / "alerts.json"
    monkeypatch.setattr(alerts, "ALERTS_FILE", str(rules_path))
    monkeypatch.setattr(alerts, "_alert_db_key", lambda _path: "alerts")
    monkeypatch.setattr(alerts, "_load_json", lambda _path, _default: {"rules": []})

    class FailingCommitSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _statement):
            return type("Result", (), {"rowcount": 1})()

        def commit(self):
            raise OSError("database commit failed")

        def rollback(self):
            pass

    monkeypatch.setattr(database, "sync_session_factory", lambda: FailingCommitSession())
    invalidations = []
    monkeypatch.setattr(
        alerts._alert_rules_cache,
        "invalidate_sync",
        lambda key: invalidations.append(key) or True,
    )

    with pytest.raises(alerts.HTTPException) as exc_info:
        alerts.add_alert_rule(alerts.AlertRule(symbol="MSFT", type="above", price=200), auth=True)

    assert exc_info.value.status_code == 500
    assert not rules_path.exists()
    assert invalidations == []


def test_quote_snapshot_keeps_non_authoritative_local_fallback(monkeypatch, tmp_path):
    from db import database

    _reset_alert_cache()
    rules_path = tmp_path / "alerts.json"
    prices_path = tmp_path / "prices.json"
    monkeypatch.setattr(alerts, "ALERTS_FILE", str(rules_path))
    monkeypatch.setattr(alerts, "_alert_db_key", lambda _path: "prices")
    monkeypatch.setattr(
        alerts, "latest_quote",
        lambda _symbol: {"price": 123.4, "change": 1.2, "changePercent": 0.98},
        raising=False,
    )

    class FailingCommitSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _statement):
            return type("Result", (), {"rowcount": 1})()

        def commit(self):
            raise OSError("database commit failed")

        def rollback(self):
            pass

    monkeypatch.setattr(database, "sync_session_factory", lambda: FailingCommitSession())

    result = alerts.alert_quote("AAPL", alerts.QuoteRequest(symbol="AAPL"), auth=True)

    assert result["symbol"] == "AAPL"
    assert result["price"] == 123.4
    assert __import__("json").loads(prices_path.read_text())["price"] == 123.4


def test_local_fallback_is_cleared_after_successful_alert_save(monkeypatch):
    _reset_alert_cache()
    cache = alerts._alert_rules_cache
    cache_key = "_list_alert_rules_cached:():{}"
    cache._memory.set(cache._key(cache_key), {"rules": ["stale"]})
    monkeypatch.setattr(alerts, "save_state", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(alerts, "_document_stamp", lambda _path: None)
    monkeypatch.setattr(cache, "_sync_redis", lambda **_kwargs: None)

    alerts._save_json(alerts.ALERTS_FILE, {"rules": ["fresh"]}, authoritative=True)

    assert cache._memory.get(cache._key(cache_key)) is None


def test_alert_rule_list_refreshes_after_rule_mutations(monkeypatch):
    _reset_alert_cache()
    document = {"rules": []}
    monkeypatch.setattr(alerts, "_load_json", lambda path, default: document if path == alerts.ALERTS_FILE else default)
    monkeypatch.setattr(alerts, "save_state", lambda _key, value, **_kwargs: document.update(value) or True)
    monkeypatch.setattr(alerts, "_document_stamp", lambda _path: None)
    calls = []
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)

    first = alerts.add_alert_rule(alerts.AlertRule(symbol="AAPL", type="above", price=100), auth=True)
    assert alerts.list_alert_rules(auth=True)["rules"][0]["id"] == first["id"]
    alerts.set_alert_rule_state(first["id"], alerts.AlertRuleState(paused=True), auth=True)
    assert alerts.list_alert_rules(auth=True)["rules"][0]["paused"] is True
    alerts.remove_alert_rule(first["id"], auth=True)
    assert alerts.list_alert_rules(auth=True)["rules"] == []
    assert calls == ["_list_alert_rules_cached:():{}"] * 3


def test_replacing_existing_alert_rule_invalidates_cache(monkeypatch):
    _reset_alert_cache()
    document = {"rules": []}
    monkeypatch.setattr(alerts, "_load_json", lambda path, default: document if path == alerts.ALERTS_FILE else default)
    monkeypatch.setattr(alerts, "save_state", lambda _key, value, **_kwargs: document.update(value) or True)
    monkeypatch.setattr(alerts, "_document_stamp", lambda _path: None)
    calls = []
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)

    original = alerts.add_alert_rule(
        alerts.AlertRule(symbol="AAPL", type="above", price=100, label="old"), auth=True
    )
    replacement = alerts.add_alert_rule(
        alerts.AlertRule(symbol="AAPL", type="above", price=100, label="new"), auth=True
    )

    assert replacement["id"] == original["id"]
    assert alerts.list_alert_rules(auth=True)["rules"][0]["label"] == "new"
    assert calls == ["_list_alert_rules_cached:():{}"] * 2


def test_check_alerts_rule_save_invalidates_cached_rules(monkeypatch):
    _reset_alert_cache()
    document = {"rules": [{"id": "r1", "symbol": "AAPL", "type": "time", "at": "00:00", "rung": False, "rearm": False}]}
    calls = []
    monkeypatch.setattr(alerts, "_monitor_load", lambda path, default: document if path == alerts.ALERTS_FILE else {})
    monkeypatch.setattr(alerts, "save_state", lambda _key, value, **_kwargs: document.update(value) or True)
    monkeypatch.setattr(alerts, "_document_stamp", lambda _path: None)
    monkeypatch.setattr(alerts._alert_rules_cache, "invalidate_sync", lambda key: calls.append(key) or True)
    monkeypatch.setattr(alerts, "get_session_phase", lambda _now: "closed")

    alerts.check_alerts(auth=True)

    assert calls == ["_list_alert_rules_cached:():{}"]


def test_check_alerts_rolls_back_memory_when_state_save_fails_after_rules_save(monkeypatch):
    _reset_alert_cache()
    rules = {
        "rules": [{
            "id": "r1", "symbol": "AAPL", "type": "time", "at": "00:00",
            "rung": False, "rearm": False,
        }],
    }
    state = {}
    original_rules = json.loads(json.dumps(rules))
    original_state = json.loads(json.dumps(state))
    monkeypatch.setattr(
        alerts, "_monitor_load",
        lambda path, default: rules if path == alerts.ALERTS_FILE else state,
    )
    saved_paths = []

    def save(path, _document, **_kwargs):
        saved_paths.append(path)
        if path == alerts.ALERT_STATE_FILE:
            raise OSError("state persistence failed")

    monkeypatch.setattr(alerts, "_save_json", save)

    with pytest.raises(alerts.HTTPException, match="state persistence failed"):
        alerts.check_alerts(auth=True)

    assert saved_paths == [
        alerts.ALERTS_FILE, alerts.ALERT_STATE_FILE,
        alerts.ALERTS_FILE, alerts.ALERT_STATE_FILE,
    ]
    assert rules == original_rules
    assert state == original_state


def test_shared_cache_instance_observes_mutation_invalidation(monkeypatch):
    from core.cache import Cache

    backend = SharedSyncRedis()
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setattr("core.cache.REDIS_URL", "redis://fake")
    first = Cache(namespace="alert-rules")
    second = Cache(namespace="alert-rules")
    first._sync_client = second._sync_client = backend
    first._sync_next_connect_at = second._sync_next_connect_at = 0
    key = "_list_alert_rules_cached:():{}"
    second.set(key, {"rules": ["stale"]})
    assert second.get(key) == {"rules": ["stale"]}

    first.invalidate_sync(key)

    assert first._key(key) not in backend.values
    assert second.get(key) is None
    assert backend.published
    assert backend.published[-1][0].startswith(first._key("") + ":")
