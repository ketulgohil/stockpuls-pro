"""Unit tests for multi-user password/session helpers and JSON-to-DB migration discovery."""

from pathlib import Path

from fastapi.testclient import TestClient

from core.users import (
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from main import app
from scripts.migrate_json_to_db import discover_state_files


def test_password_hashing_and_verification():
    pw_hash = hash_password("StrongPass123!")
    assert pw_hash.startswith("scrypt$")
    assert verify_password("StrongPass123!", pw_hash) is True
    assert verify_password("WrongPassword!", pw_hash) is False
    assert verify_password("StrongPass123!", "invalid-format") is False


def test_session_token_generation_and_hashing():
    raw, hashed, expires = generate_session_token()
    assert len(raw) >= 32
    assert len(hashed) == 64
    assert hashed == hash_session_token(raw)
    assert expires is not None


def test_migrate_script_excludes_secrets(tmp_path: Path):
    (tmp_path / "watchlist.json").write_text("[]", encoding="utf-8")
    (tmp_path / "auth_config.json").write_text("{}", encoding="utf-8")
    (tmp_path / "telegram_config.json").write_text("{}", encoding="utf-8")
    (tmp_path / "gemini_config.json").write_text("{}", encoding="utf-8")
    (tmp_path / "upstox_instruments.json").write_text("{}", encoding="utf-8")

    found = [p.name for p in discover_state_files(tmp_path)]
    assert found == ["watchlist.json"]


def test_user_routes_registered_and_me_requires_bearer():
    client = TestClient(app)
    paths = set(client.get("/openapi.json").json()["paths"].keys())
    for route in ("/api/users/register", "/api/users/login", "/api/users/logout", "/api/users/me"):
        assert route in paths
    assert client.get("/api/users/me").status_code == 401
