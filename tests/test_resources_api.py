"""Tests for operator-only /api/resources/status endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

import main
from core.auth import verify_api_key


def test_resources_status_requires_auth():
    client = TestClient(main.app)
    resp = client.get("/api/resources/status")
    assert resp.status_code in (401, 403)


def test_resources_status_returns_safe_payload():
    main.app.dependency_overrides[verify_api_key] = lambda: True
    try:
        client = TestClient(main.app)
        resp = client.get("/api/resources/status")
        assert resp.status_code == 200
        body = resp.json()
        assert "providers" in body
        assert "forecasts" in body
        assert "policy" in body
        assert "postgres" in body
        assert "redis" in body
        assert "shared_sync_circuit_breaker" in body["redis"]
        assert "inngest" in body
        assert "workflows" in body["inngest"]
        assert "paper_safety" in body
        assert "runtime" in body
        assert "observability_overhead" in body
        # Never expose DSNs or credentials.
        raw = str(body).lower()
        assert "postgresql://" not in raw
        assert "rediss://" not in raw
        assert "api_key" not in raw
    finally:
        main.app.dependency_overrides.pop(verify_api_key, None)
