"""trader_workflows.outbox - Transactional Outbox Dispatcher for Inngest.

Runs as a decoupled background daemon thread waiting on advisory Redis wake-ups
(with a long fallback timeout) and delivering pending semantic events to Inngest
via HTTPS with bounded backoff and deterministic idempotency.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Optional

from core.cache import RedisWakeup, get_default_wakeup, wakeup_channel as _wakeup_channel
from core.trader_core.storage.repository import sanitize_storage_data
from core.workflows.publisher import _find_inngest_credentials

logger = logging.getLogger(__name__)

DEFAULT_FALLBACK_INTERVAL = 30.0
WORKFLOW_WAKEUP_TOPIC = "workflow-outbox"


def _default_fallback_interval() -> float:
    try:
        value = float(os.getenv("WORKFLOW_OUTBOX_FALLBACK_SECONDS", str(DEFAULT_FALLBACK_INTERVAL)))
        return value if value > 0 else DEFAULT_FALLBACK_INTERVAL
    except ValueError:
        return DEFAULT_FALLBACK_INTERVAL


def workflow_outbox_wakeup_channel() -> str:
    return _wakeup_channel(WORKFLOW_WAKEUP_TOPIC)


def publish_workflow_outbox_wakeup(*, wakeup: Optional[RedisWakeup] = None, channel: Optional[str] = None) -> bool:
    """Publish a best-effort workflow wake-up after a PostgreSQL commit.

    Wake-ups are advisory; callers must never depend on Redis availability for
    durable delivery. Failures are swallowed so commits cannot fail because of
    notification handling.
    """
    wk = wakeup or get_default_wakeup()
    target = channel or workflow_outbox_wakeup_channel()
    try:
        if hasattr(wk, "publish"):
            return bool(wk.publish(target, "1"))
        if hasattr(wk, "publish_local"):
            return bool(wk.publish_local(target, "1"))
        if hasattr(wk, "wake"):
            wk.wake()
            return True
    except Exception as exc:
        logger.warning("Workflow outbox wake-up publish failed; fallback polling remains active (%s)", type(exc).__name__)
    return False


class OutboxDispatcher:
    """Dispatches durable outbox events to Inngest asynchronously with bounded retry backoff."""

    def __init__(
        self,
        repository: Any,
        event_key: Optional[str] = None,
        app_id: Optional[str] = None,
        base_url: str = "https://inn.gs/e/",
        poll_interval: Optional[float] = None,
        batch_size: int = 20,
        max_retries: int = 5,
        backoff_base: float = 1.0,
        backoff_max: float = 30.0,
        *,
        wakeup: Optional[RedisWakeup] = None,
        wakeup_channel: Optional[str] = None,
        fallback_interval: Optional[float] = None,
    ):
        self.repository = repository
        creds = _find_inngest_credentials()
        self.event_key = event_key or creds.get("event_key", "")
        self.app_id = app_id or creds.get("app_id", "stockpulse-pro")
        self.base_url = base_url.rstrip("/") + "/"
        # poll_interval is retained for backward compatibility as the idle fallback timeout.
        if fallback_interval is not None:
            self.poll_interval = float(fallback_interval)
        elif poll_interval is not None:
            self.poll_interval = float(poll_interval)
        else:
            self.poll_interval = _default_fallback_interval()
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.wakeup = wakeup
        self.wakeup_channel = wakeup_channel or workflow_outbox_wakeup_channel()

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def is_enabled(self) -> bool:
        """Returns True if an Inngest event key is configured."""
        return bool(self.event_key)

    def dispatch_single_event(self, event: Dict[str, Any]) -> bool:
        """Attempt to deliver a single outbox event to Inngest."""
        if not self.is_enabled():
            return False

        event_id = event["id"]
        event_name = event["event_name"]
        idempotency_key = event["idempotency_key"]
        payload_data = event.get("payload")
        if not isinstance(payload_data, dict):
            try:
                payload_data = json.loads(event["payload_json"])
            except Exception:
                payload_data = {}

        clean_payload = sanitize_storage_data(payload_data)
        now_ms = int(time.time() * 1000)

        inngest_event = {
            "name": event_name,
            "data": clean_payload,
            "user": {"id": "trader"},
            "ts": now_ms,
            "id": idempotency_key,
        }

        url = f"{self.base_url}{self.event_key}"
        body_bytes = json.dumps(inngest_event).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={
                "Content-Type": "application/json",
                "User-Agent": f"{self.app_id}/1.0",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status in (200, 201, 202):
                    claim_token = event.get("claim_token")
                    if claim_token is None:
                        self.repository.mark_dispatched(event_id)
                    else:
                        self.repository.mark_dispatched(event_id, claim_token=claim_token)
                    logger.debug("Successfully dispatched outbox event %s (%s)", event_id, event_name)
                    return True
                error_msg = f"Inngest returned HTTP {resp.status}"
                logger.warning(error_msg)
                self._mark_failed(event, error_msg, self.max_retries)
                return False
        except urllib.error.HTTPError as he:
            if 400 <= he.code < 500 and he.code != 429:
                err = f"HTTP {he.code}: {he.reason}"
                logger.error("Non-retryable Inngest HTTP error for %s: %s", event_name, err)
                self._mark_failed(event, err, 0)
            else:
                err = f"HTTP {he.code}: {he.reason}"
                logger.warning("Retryable Inngest HTTP error for %s: %s", event_name, err)
                self._mark_failed(event, err, self.max_retries)
            return False
        except Exception as exc:
            err = f"Network or dispatch error: {exc}"
            logger.warning("Inngest dispatch error for %s: %s", event_name, err)
            self._mark_failed(event, err, self.max_retries)
            return False

    def _mark_failed(self, event: dict, error: str, max_retries: int) -> None:
        claim_token = event.get("claim_token")
        if claim_token is None:
            self.repository.mark_failed(event["id"], error, max_retries=max_retries)
        else:
            self.repository.mark_failed(
                event["id"], error, max_retries=max_retries, claim_token=claim_token,
            )

    def dispatch_pending(self, batch_size: Optional[int] = None) -> int:
        """Poll pending outbox rows and dispatch them."""
        if not self.is_enabled():
            return 0

        limit = batch_size or self.batch_size
        claim = getattr(self.repository, "claim", None)
        if callable(claim):
            events = claim(limit=limit)
        else:
            events = self.repository.fetch_pending(limit=limit)
        if not events:
            return 0

        dispatched_count = 0
        for ev in events:
            if self._stop_event.is_set():
                break
            success = self.dispatch_single_event(ev)
            if success:
                dispatched_count += 1
            else:
                retries = ev.get("retry_count", 0) + 1
                backoff = min(self.backoff_max, self.backoff_base * (2 ** min(retries, 6)))
                logger.debug("Dispatch failure, backing off for %.1fs", backoff)
                if not self._stop_event.is_set():
                    self._stop_event.wait(min(backoff, 1.0))

        return dispatched_count

    def wake(self) -> None:
        """Nudge local and Redis listeners to drain the outbox immediately."""
        publish_workflow_outbox_wakeup(wakeup=self.wakeup, channel=self.wakeup_channel)

    def _wait_for_work(self) -> bool:
        """Wait for a Redis wake-up up to ``poll_interval`` (long fallback timeout)."""
        timeout = max(0.0, float(self.poll_interval))
        if self._stop_event.is_set():
            return False
        if timeout > 0:
            wk = self.wakeup or get_default_wakeup()
            try:
                return bool(wk.wait(self.wakeup_channel, timeout, stop_event=self._stop_event))
            except TypeError:
                try:
                    return bool(wk.wait(self.wakeup_channel, timeout))
                except Exception as exc:
                    logger.warning("Outbox wake-up wait failed; using fallback timeout (%s)", type(exc).__name__)
            except Exception as exc:
                logger.warning("Outbox wake-up wait failed; using fallback timeout (%s)", type(exc).__name__)
        self._stop_event.wait(timeout)
        return False

    def _worker_loop(self) -> None:
        """Background worker thread loop waking on notifications or long fallback."""
        logger.info("OutboxDispatcher background daemon thread started.")
        while not self._stop_event.is_set():
            try:
                self.dispatch_pending()
            except Exception as e:
                logger.warning("Unexpected error in OutboxDispatcher loop: %s", e)
            if self._stop_event.is_set():
                break
            self._wait_for_work()
        logger.info("OutboxDispatcher background daemon thread stopped.")

    def start(self) -> None:
        """Start background daemon thread."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._worker_loop, daemon=True, name="OutboxDispatcher")
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop background daemon thread cleanly."""
        with self._lock:
            if self._thread is None:
                return
            self._stop_event.set()
            try:
                self.wake()
            except Exception:
                pass
            self._thread.join(timeout=timeout)
            self._thread = None
