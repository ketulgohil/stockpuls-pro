"""Phase 2 tests for advisory Redis wake-up notifications and bounded fallback waits."""

from __future__ import annotations

import asyncio
import queue
import threading
import time

import pytest
import redis

from core import cache as core_cache


def RedisWakeup(*args, **kwargs):
    return core_cache.RedisWakeup(*args, **kwargs)


def wakeup_channel(*args, **kwargs):
    return core_cache.wakeup_channel(*args, **kwargs)


class FakePubSubHandle:
    def __init__(self, backend, ignore_subscribe_messages=True):
        self._backend = backend
        self.ignore_subscribe_messages = ignore_subscribe_messages
        self.messages = queue.Queue()
        self.channels = set()
        self.closed = False

    def subscribe(self, *channels):
        self._backend._subscribe(self, channels)

    def unsubscribe(self, *channels):
        self._backend._unsubscribe(self, channels or tuple(self.channels))

    def get_message(self, timeout=0.0):
        if self.closed:
            return None
        try:
            if timeout is None:
                return self.messages.get()
            if timeout <= 0:
                return self.messages.get_nowait()
            return self.messages.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        self.unsubscribe()
        self.closed = True

    def push(self, channel, message):
        self.messages.put({"type": "message", "channel": channel, "data": message})


class FakePubSubRedis:
    """Thread-safe in-memory stand-in for a sync Redis pub/sub client."""

    def __init__(self):
        self._lock = threading.Lock()
        self._subscribers = {}
        self.published = []
        self.fail_publish = False
        self.fail_pubsub = False
        self.closed = False

    def publish(self, channel, message):
        if self.fail_publish:
            raise redis.exceptions.ConnectionError("outage at redis://:supersecret@private-host:6379")
        with self._lock:
            handles = list(self._subscribers.get(channel, ()))
            self.published.append((channel, message))
        for handle in handles:
            handle.push(channel, message)
        return len(handles)

    def pubsub(self, ignore_subscribe_messages=True):
        if self.fail_pubsub:
            raise redis.exceptions.ConnectionError("pubsub unavailable")
        return FakePubSubHandle(self, ignore_subscribe_messages)

    def close(self):
        self.closed = True

    def _subscribe(self, handle, channels):
        with self._lock:
            for channel in channels:
                self._subscribers.setdefault(channel, set()).add(handle)
                handle.channels.add(channel)

    def _unsubscribe(self, handle, channels):
        with self._lock:
            for channel in channels:
                subs = self._subscribers.get(channel)
                if subs is not None:
                    subs.discard(handle)
                    if not subs:
                        self._subscribers.pop(channel, None)
            for channel in channels:
                handle.channels.discard(channel)


def test_publish_and_wait_deliver_between_separate_instances():
    backend = FakePubSubRedis()
    publisher = RedisWakeup(client=backend)
    subscriber = RedisWakeup(client=backend)
    channel = wakeup_channel("test-cross-instance")
    outcome = {}

    def listen():
        outcome["result"] = subscriber.wait(channel, timeout=2.0)

    thread = threading.Thread(target=listen)
    thread.start()
    try:
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if channel in backend._subscribers:
                break
            time.sleep(0.01)
        assert publisher.publish(channel, {"event_id": "evt-1", "secret_token": "do-not-trust"}) is True
        thread.join(timeout=1.5)
        assert not thread.is_alive()
        assert outcome["result"] is True
        assert backend.published[0][0] == channel
    finally:
        thread.join(timeout=0.5)


def test_wait_timeout_is_bounded_when_no_message_arrives():
    wakeup = RedisWakeup(client=FakePubSubRedis())
    started = time.monotonic()
    result = wakeup.wait(wakeup_channel("test-idle-timeout"), timeout=0.25)
    elapsed = time.monotonic() - started
    assert result is False
    assert 0.2 <= elapsed < 1.5


def test_redis_publish_failure_returns_false_and_preserves_no_authority(caplog):
    backend = FakePubSubRedis()
    backend.fail_publish = True
    wakeup = RedisWakeup(client=backend)
    channel = wakeup_channel("test-publish-failure")

    assert wakeup.publish(channel, {"hint": "fill"}) is False
    assert backend.published == []
    # Error logs must never leak Redis URLs or credentials.
    assert "supersecret" not in caplog.text and "private-host" not in caplog.text


def test_wait_falls_back_to_bounded_wait_when_pubsub_fails():
    backend = FakePubSubRedis()
    backend.fail_pubsub = True
    wakeup = RedisWakeup(client=backend)
    started = time.monotonic()
    assert wakeup.wait(wakeup_channel("test-pubsub-fail"), timeout=0.3) is False
    assert time.monotonic() - started < 1.5


def test_redis_failure_does_not_spin_wait_loop_cpu():
    backend = FakePubSubRedis()
    backend.fail_pubsub = True
    wakeup = RedisWakeup(client=backend)
    started = time.monotonic()
    assert wakeup.wait(wakeup_channel("test-no-spin"), timeout=0.4) is False
    assert time.monotonic() - started >= 0.35


def test_real_redis_unreachable_degrades_without_hanging():
    # Port 1 on loopback refuses immediately; no server is contacted outside localhost.
    wakeup = RedisWakeup(
        url="redis://127.0.0.1:1/15",
        connect_timeout=0.2,
        socket_timeout=0.2,
    )
    assert wakeup.publish(wakeup_channel("test-unreachable"), "1") is False
    started = time.monotonic()
    assert wakeup.wait(wakeup_channel("test-unreachable"), timeout=0.3) is False
    assert time.monotonic() - started < 2.0
    wakeup.close()


def test_disabled_or_missing_url_skips_network():
    wakeup = RedisWakeup(url="redis://127.0.0.1:1/15", enabled=False)
    assert wakeup.publish(wakeup_channel("test-disabled"), "1") is False
    started = time.monotonic()
    assert wakeup.wait(wakeup_channel("test-disabled"), timeout=0.1) is False
    assert time.monotonic() - started < 1.0


def test_local_same_process_publish_wakes_waiter_even_with_redis_down():
    backend = FakePubSubRedis()
    backend.fail_publish = True
    publisher = RedisWakeup(client=backend)
    subscriber = RedisWakeup(client=backend)
    channel = wakeup_channel("test-local-wake")
    outcome = {}

    def listen():
        outcome["result"] = subscriber.wait(channel, timeout=2.0)

    thread = threading.Thread(target=listen)
    thread.start()
    try:
        time.sleep(0.1)
        publisher.publish(channel, "1")
        thread.join(timeout=1.0)
        assert outcome.get("result") is True
    finally:
        thread.join(timeout=0.5)


@pytest.mark.asyncio
async def test_async_publish_and_wait_helpers_work_on_event_loop():
    backend = FakePubSubRedis()
    wakeup = RedisWakeup(client=backend)
    channel = wakeup_channel("test-async-wakeup")

    assert await wakeup.apublish(channel, {"kind": "fill"}) is True
    started = time.monotonic()
    assert await wakeup.wait_async(channel, timeout=0.2) is False
    # Buffered message or bounded wait: both complete without blocking the loop.
    assert time.monotonic() - started < 1.0

    task = asyncio.create_task(wakeup.wait_async(channel, timeout=2.0))
    await asyncio.sleep(0.05)
    await wakeup.apublish(channel, "wake")
    assert await asyncio.wait_for(task, timeout=1.0) is True


def test_stop_event_interrupts_long_wait():
    wakeup = RedisWakeup(client=FakePubSubRedis())
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    started = time.monotonic()
    assert wakeup.wait(wakeup_channel("test-stop-event"), timeout=10.0, stop_event=stop) is False
    assert time.monotonic() - started < 1.0


def test_wakeup_channel_uses_environment_namespace(monkeypatch):
    monkeypatch.setenv("REDIS_KEY_PREFIX", "stockpulse:staging")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    channel = wakeup_channel("paper-telegram")
    assert channel.startswith("stockpulse:staging")
    assert channel.endswith("paper-telegram")
