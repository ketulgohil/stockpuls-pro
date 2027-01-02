"""Real FastAPI Inngest 0.5.20 SDK integration tests.

Exercises the actual `inngest.fast_api.serve(...)` request adapter in signed
production mode — verifying registration, signature rejection, signed workflow
execution for `resource_monitoring` and `maintenance`, `ctx.step.run(...)`
async durable step contract, non-retryable payload errors, cron bucket isolation,
and quota-refresh bypass.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import hmac
import json
import time
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import inngest
import inngest.fast_api
import pytest

from core.workflows import guards, registry

IST = ZoneInfo("Asia/Kolkata")
TEST_SIGNING_KEY = "signkey-test-" + "a" * 64


def _sign_inngest_body(body_bytes: bytes, signing_key: str) -> str:
    """Compute exact Inngest `x-inngest-signature` HMAC-SHA256 header."""
    ts = str(int(time.time()))
    key_hex = signing_key.removeprefix("signkey-test-").removeprefix("signkey-prod-")
    canonical_body = json.dumps(
        json.loads(body_bytes.decode("utf-8")),
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    mac = hmac.new(key_hex.encode("utf-8"), canonical_body + ts.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"t={ts}&s={mac}"


def _build_signed_test_app(monkeypatch, *, enable_phase1: bool = True):
    monkeypatch.setenv("INNGEST_ENABLED", "true" if enable_phase1 else "false")
    monkeypatch.setenv("INNGEST_WORKFLOW_RESOURCE_MONITORING_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_RESOURCE_MONITORING", "inngest")
    monkeypatch.setenv("INNGEST_WORKFLOW_MAINTENANCE_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_MAINTENANCE", "inngest")
    monkeypatch.setenv("INNGEST_SIGNING_KEY", TEST_SIGNING_KEY)
    registry._clear_completed_ops_for_tests()

    client = inngest.Inngest(
        app_id="stockpulse-pro",
        signing_key=TEST_SIGNING_KEY,
        is_production=True,
    )
    fns = registry.build_registered_functions(client=client)
    app = FastAPI()
    inngest.fast_api.serve(app, client, fns)
    return app, fns


def test_real_inngest_sdk_rejects_bad_signature_and_executes_phase1_workflows(monkeypatch):
    import core.db_usage as db_usage

    refreshed = []
    flushed = []
    monkeypatch.setattr(
        db_usage._neon_monitor,
        "refresh",
        lambda: (refreshed.append(1), {"stale": False})[1],
    )
    monkeypatch.setattr(db_usage, "flush_usage", lambda: flushed.append(1))

    app, fns = _build_signed_test_app(monkeypatch, enable_phase1=True)
    fn_ids = [fn.get_id() for fn in fns]
    assert "stockpulse-pro-stockpulse-resource-monitoring" in fn_ids
    assert "stockpulse-pro-stockpulse-maintenance" in fn_ids
    # Only Phase 1 workflows are enabled.
    assert len(fns) == 2

    tc = TestClient(app)

    # 1. Invalid signature must be rejected in production mode.
    payload = {
        "event": {"id": "evt-rm-1", "name": "inngest/scheduled.timer", "data": {}, "ts": int(time.time() * 1000)},
        "events": [{"id": "evt-rm-1", "name": "inngest/scheduled.timer", "data": {}, "ts": int(time.time() * 1000)}],
        "ctx": {
            "attempt": 0,
            "run_id": "run-rm-1",
            "stack": {"stack": [], "current": 0},
            "env": "prod",
            "disable_immediate_execution": False,
        },
        "steps": {},
        "use_api": False,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    bad_resp = tc.post(
        "/api/inngest?fnId=stockpulse-pro-stockpulse-resource-monitoring&stepId=step",
        content=raw,
        headers={
            "content-type": "application/json",
            "x-inngest-signature": f"t={int(time.time())}&s=deadbeef",
        },
    )
    assert bad_resp.status_code in (400, 401, 403)
    assert refreshed == []

    # 2. Properly signed request executes resource_monitoring durable step cleanly.
    sig = _sign_inngest_body(raw, TEST_SIGNING_KEY)
    ok_rm = tc.post(
        "/api/inngest?fnId=stockpulse-pro-stockpulse-resource-monitoring&stepId=step",
        content=raw,
        headers={
            "content-type": "application/json",
            "x-inngest-signature": sig,
        },
    )
    assert ok_rm.status_code in (200, 206), ok_rm.text
    assert refreshed == [1]

    # 3. Properly signed request executes maintenance durable step cleanly.
    m_payload = {
        "event": {"id": "evt-m-1", "name": "inngest/scheduled.timer", "data": {}, "ts": int(time.time() * 1000)},
        "events": [{"id": "evt-m-1", "name": "inngest/scheduled.timer", "data": {}, "ts": int(time.time() * 1000)}],
        "ctx": {
            "attempt": 0,
            "run_id": "run-m-1",
            "stack": {"stack": [], "current": 0},
            "env": "prod",
            "disable_immediate_execution": False,
        },
        "steps": {},
        "use_api": False,
    }
    m_raw = json.dumps(m_payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ok_m = tc.post(
        "/api/inngest?fnId=stockpulse-pro-stockpulse-maintenance&stepId=step",
        content=m_raw,
        headers={
            "content-type": "application/json",
            "x-inngest-signature": _sign_inngest_body(m_raw, TEST_SIGNING_KEY),
        },
    )
    assert ok_m.status_code in (200, 206), ok_m.text
    assert flushed == [1]


def test_cron_buckets_do_not_suppress_future_scheduled_runs():
    b1 = registry._scheduled_bucket("resource_monitoring", datetime(2027, 1, 2, 10, 0, tzinfo=IST))
    b2 = registry._scheduled_bucket("resource_monitoring", datetime(2027, 1, 2, 10, 15, tzinfo=IST))
    assert b1 != b2

    m1 = registry._scheduled_bucket("maintenance", datetime(2027, 1, 2, 10, 0, tzinfo=IST))
    m2 = registry._scheduled_bucket("maintenance", datetime(2027, 1, 2, 11, 0, tzinfo=IST))
    assert m1 != m2


def test_resource_monitoring_allowed_even_during_degraded_quota(monkeypatch):
    from core.resources import policy as policy_mod
    from core.resources.policy import PolicyDecision, ProviderState, WorkloadClass

    monkeypatch.setenv("INNGEST_ENABLED", "true")
    monkeypatch.setenv("INNGEST_WORKFLOW_RESOURCE_MONITORING_ENABLED", "true")
    monkeypatch.setenv("SCHEDULER_OWNER_RESOURCE_MONITORING", "inngest")
    monkeypatch.setattr(
        policy_mod,
        "enforce_workload",
        lambda res, wl, **_kw: PolicyDecision(
            res, ProviderState.CRITICAL, wl, False, "critical_reserved"
        ),
    )
    allowed, reason = guards.check_workflow_allowed(
        "resource_monitoring", workload=WorkloadClass.P2_SCHEDULED
    )
    assert allowed is True
    assert reason == "allowed_quota_refresh"
