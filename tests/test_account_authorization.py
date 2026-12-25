"""Tests for SP-03 account ownership, principal scoping, WebSocket auth, redaction, and rate limiting."""

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core import auth
from core.auth import (
    AuthPrincipal,
    RateLimiter,
    ensure_owner_or_operator,
    redact_secret_url,
    require_principal,
)


def test_redact_secret_url_strips_credentials():
    assert redact_secret_url("redis://default:s3cr3tPass@redis.internal:6379/0") == "redis://***@redis.internal:6379/0"
    assert redact_secret_url("rediss://user:pw@cache.example.com/2") == "rediss://***@cache.example.com/2"
    assert redact_secret_url("redis://localhost:6379/0") == "redis://localhost:6379/0"
    assert redact_secret_url("") == ""
    assert redact_secret_url(None) == ""


def test_production_requires_explicit_api_key(monkeypatch, tmp_path):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("APP_API_KEY", raising=False)
    monkeypatch.setattr(auth, "CONFIG_FILE", tmp_path / "missing_auth.json")
    monkeypatch.setattr(auth, "_API_KEY", None)

    with pytest.raises(RuntimeError, match="APP_API_KEY must be explicitly configured in production mode"):
        auth.get_api_key()


def test_ensure_owner_or_operator_prevents_cross_user_access():
    user_a = AuthPrincipal(id="user-a", role="user", auth_kind="user_session", email="a@example.com")
    user_b = AuthPrincipal(id="user-b", role="user", auth_kind="user_session", email="b@example.com")
    operator = AuthPrincipal(id="operator", role="operator", auth_kind="operator_key")

    # Owner allowed
    ensure_owner_or_operator(user_a, "user-a")
    # Operator allowed for any owner
    ensure_owner_or_operator(operator, "user-a")
    ensure_owner_or_operator(operator, "user-b")
    # User A denied access to User B or unowned resource
    with pytest.raises(HTTPException) as exc_b:
        ensure_owner_or_operator(user_a, "user-b")
    assert exc_b.value.status_code == 403
    with pytest.raises(HTTPException) as exc_none:
        ensure_owner_or_operator(user_a, None)
    assert exc_none.value.status_code == 403


def test_rate_limiter_enforces_window():
    limiter = RateLimiter()
    limiter.check("login:127.0.0.1:a@example.com", limit=2, window_seconds=60)
    limiter.check("login:127.0.0.1:a@example.com", limit=2, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        limiter.check("login:127.0.0.1:a@example.com", limit=2, window_seconds=60)
    assert exc.value.status_code == 429


def test_experiment_reads_require_operator_auth(monkeypatch):
    monkeypatch.setattr(auth, "_API_KEY", "op-secret")
    from api import experiment

    app = FastAPI()
    app.include_router(experiment.router)
    client = TestClient(app)

    for endpoint in ("status", "portfolio", "today", "decisions", "performance", "controls", "export"):
        assert client.get(f"/api/experiment/{endpoint}").status_code == 401
        assert client.get(f"/api/experiment/{endpoint}", headers={"X-API-Key": "op-secret"}).status_code == 200

    # Ordinary non-operator user session MUST be rejected with 403
    from unittest.mock import AsyncMock
    fake_user = type("U", (), {"id": 42, "role": "user", "email": "viewer@example.com"})()
    monkeypatch.setattr("api.users.resolve_user_from_token", AsyncMock(return_value=fake_user))
    assert client.get("/api/experiment/portfolio", headers={"Authorization": "Bearer user-tok"}).status_code == 403
    assert client.get("/api/experiment/decisions", headers={"Authorization": "Bearer user-tok"}).status_code == 403


def test_sentinel_websocket_rejects_anonymous_query_key_and_user_session(monkeypatch):
    monkeypatch.setattr(auth, "_API_KEY", "ws-secret")
    from unittest.mock import AsyncMock
    from main import app

    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/sentinel"):
            pass
    assert exc.value.code == 4401

    # Query-string operator credential must be rejected (no URL credential leakage)
    with pytest.raises(WebSocketDisconnect) as exc_q:
        with client.websocket_connect("/ws/sentinel?api_key=ws-secret"):
            pass
    assert exc_q.value.code == 4401

    # Ordinary non-operator user session must be rejected
    fake_user = type("U", (), {"id": 99, "role": "user", "email": "viewer@example.com"})()
    monkeypatch.setattr("api.users.resolve_user_from_token", AsyncMock(return_value=fake_user))
    with pytest.raises(WebSocketDisconnect) as exc_u:
        with client.websocket_connect("/ws/sentinel", headers={"Authorization": "Bearer user-tok"}):
            pass
    assert exc_u.value.code == 4401

    # Operator header accepted
    with client.websocket_connect("/ws/sentinel", headers={"X-API-Key": "ws-secret"}) as ws:
        ws.send_text("ping")


def test_require_principal_accepts_operator_key_and_sets_audit_identity(monkeypatch):
    monkeypatch.setattr(auth, "_API_KEY", "op-key-123")
    app = FastAPI()

    @app.get("/whoami")
    async def whoami(principal: AuthPrincipal = Depends(require_principal)):
        return {
            "id": principal.id,
            "role": principal.role,
            "auth_kind": principal.auth_kind,
            "audit_identity": principal.audit_identity,
        }

    client = TestClient(app)
    assert client.get("/whoami").status_code == 401
    res = client.get("/whoami", headers={"X-API-Key": "op-key-123"})
    assert res.status_code == 200
    assert res.json() == {
        "id": "operator",
        "role": "operator",
        "auth_kind": "operator_key",
        "audit_identity": "operator",
    }
