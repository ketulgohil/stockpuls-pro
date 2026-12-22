"""Tests for Phase 3 creator profiles and monitoring."""

import ast
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from core import auth
from core.strategy_lab import LabError, Store
from core.strategy_lab import SCHEMA
from core.strategy_lab.creator import (
    CheckResult,
    CreatorProfile,
    check_profile,
    cleanup_profiles,
    create_profile,
    get_profile,
    list_profiles,
    profile_status,
    retry_profile,
    rollback_profile,
    update_profile,
)

pytestmark = pytest.mark.anyio
KEY = {"X-API-Key": "test-only"}
T0 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "lab")


@pytest.fixture
def transport(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "inbox"))
    monkeypatch.setattr(auth, "_API_KEY", KEY["X-API-Key"])
    from api.creator_monitoring import router

    app = FastAPI()
    app.include_router(router)
    return httpx.ASGITransport(app=app)


def client(transport, headers=KEY):
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://test/api/creator-monitoring/",
        headers=headers,
    )


async def test_profile_lifecycle_and_duplicate_prevention(store):
    created = create_profile(store, "creator_one", check_interval=60)
    assert created["duplicate"] is False
    assert created["username"] == "creator_one"
    assert created["status"] == "active"
    assert created["enabled"] is True
    assert created["failed_streak"] == 0
    assert created["restricted_media"] is False
    assert created["last_checked"] is None
    assert created["last_successful_check"] is None
    assert created["check_interval"] == 60

    duplicate = create_profile(store, "creator_one", check_interval=999)
    assert duplicate["duplicate"] is True
    assert duplicate["check_interval"] == 60
    assert len(list_profiles(store)) == 1

    fetched = get_profile(store, "creator_one")
    assert fetched["username"] == "creator_one"

    with pytest.raises(LabError, match="invalid_username"):
        create_profile(store, "bad name!")
    with pytest.raises(LabError, match="invalid_interval"):
        create_profile(store, "creator_two", check_interval=0)
    with pytest.raises(LabError, match="not_found"):
        get_profile(store, "missing")


async def test_profile_update_and_enabled_state(store):
    create_profile(store, "creator_on", check_interval=60)
    paused = update_profile(store, "creator_on", status="paused")
    assert paused["status"] == "paused"
    assert paused["enabled"] is False
    assert profile_status(store, "creator_on")["enabled"] is False
    assert "paused" in profile_status(store, "creator_on")["status_text"].lower()

    active = update_profile(store, "creator_on", status="active", check_interval=3600)
    assert active["status"] == "active"
    assert active["enabled"] is True
    assert active["check_interval"] == 3600

    with pytest.raises(LabError, match="invalid_status"):
        update_profile(store, "creator_on", status="deleted")
    with pytest.raises(LabError, match="invalid_interval"):
        update_profile(store, "creator_on", check_interval=-1)
    with pytest.raises(LabError, match="invalid_input"):
        update_profile(store, "creator_on", restricted_media="yes")


async def test_check_unavailable_authorization_and_manual_fallback(store):
    create_profile(store, "creator_one", check_interval=60)
    result = check_profile(store, "creator_one", now=T0)

    assert result["username"] == "creator_one"
    assert result["status"] == "unavailable"
    assert result["error"] == "authorization_unavailable"
    assert result["retryable"] is True
    assert result["manual_fallback"] is True
    assert "manual fallback" in result["evidence_summary"].lower()

    profile = get_profile(store, "creator_one")
    assert profile["last_checked"] is not None
    assert profile["last_successful_check"] is None
    assert profile["failed_streak"] == 0
    assert profile["last_check"]["status"] == "unavailable"


async def test_rate_limit_blocks_immediate_recheck(store):
    create_profile(store, "creator_one", check_interval=3600)
    first = check_profile(store, "creator_one", now=T0)
    assert first["error"] == "authorization_unavailable"

    blocked = check_profile(store, "creator_one", now=T0 + timedelta(seconds=10))
    assert blocked["status"] == "unavailable"
    assert blocked["error"] == "rate_limited"
    assert blocked["retryable"] is True

    later = check_profile(store, "creator_one", now=T0 + timedelta(seconds=3601))
    assert later["error"] == "authorization_unavailable"


async def test_restricted_media_failure_and_not_retryable(store):
    create_profile(store, "creator_one", check_interval=60)
    update_profile(store, "creator_one", restricted_media=True)

    result = check_profile(store, "creator_one", now=T0)
    assert result["status"] == "failed"
    assert result["error"] == "restricted_media"
    assert result["retryable"] is False
    assert result["manual_fallback"] is True
    assert get_profile(store, "creator_one")["failed_streak"] == 1

    with pytest.raises(LabError, match="not_retryable"):
        retry_profile(store, "creator_one", now=T0 + timedelta(seconds=120))


async def test_fetcher_success_duplicate_posts_and_empty_check(store):
    create_profile(store, "creator_one", check_interval=60)
    fetched = [
        {"media_id": "media_001", "kind": "reel", "evidence_summary": "Chart update"},
        {"media_id": "media_002", "kind": "post", "evidence_summary": "Text post"},
    ]

    first = check_profile(
        store, "creator_one", now=T0, fetcher=lambda username: fetched
    )
    assert first["status"] == "success"
    assert first["error"] is None
    assert first["new_posts"] == 2
    assert first["duplicates"] == 0
    assert first["retryable"] is False
    assert first["manual_fallback"] is False
    profile = get_profile(store, "creator_one")
    assert profile["failed_streak"] == 0
    assert profile["last_successful_check"] is not None

    second = check_profile(
        store, "creator_one", now=T0 + timedelta(seconds=120),
        fetcher=lambda username: fetched,
    )
    assert second["status"] == "success"
    assert second["new_posts"] == 0
    assert second["duplicates"] == 2
    assert "duplicate" in second["evidence_summary"]

    empty = check_profile(
        store, "creator_one", now=T0 + timedelta(seconds=240),
        fetcher=lambda username: [],
    )
    assert empty["status"] == "success"
    assert empty["new_posts"] == 0
    assert empty["duplicates"] == 0
    assert "empty" in empty["evidence_summary"]

    with store._transaction() as db:
        media_ids = [
            row[0]
            for row in db.execute(
                "SELECT media_id FROM check_history WHERE media_id IS NOT NULL "
                "ORDER BY media_id"
            )
        ]
    assert media_ids == ["media_001", "media_002"]


async def test_fetcher_failure_retry_then_success(store):
    create_profile(store, "creator_one", check_interval=60)

    def failing(username):
        raise LabError("temporary_failure")

    first = check_profile(store, "creator_one", now=T0, fetcher=failing)
    assert first["status"] == "unavailable"
    assert first["error"] == "temporary_failure"
    assert first["retryable"] is True

    success = retry_profile(
        store, "creator_one", now=T0 + timedelta(seconds=120),
        fetcher=lambda username: [{"media_id": "media_003", "kind": "reel"}],
    )
    assert success["status"] == "success"
    assert success["new_posts"] == 1


async def test_profile_status_text_and_monitoring_available_flag(store):
    create_profile(store, "creator_one", check_interval=60)
    status = profile_status(store, "creator_one", now=T0)
    assert status["automatic_monitoring_available"] is False
    assert status["enabled"] is True
    assert "no checks" in status["status_text"].lower()

    check_profile(store, "creator_one", now=T0)
    status = profile_status(store, "creator_one", now=T0 + timedelta(seconds=30))
    assert "unavailable" in status["status_text"].lower()
    assert status["last_successful_check"] is None
    assert status["next_check_at"] is not None

    check_profile(
        store, "creator_one", now=T0 + timedelta(seconds=60),
        fetcher=lambda username: [{"media_id": "media_004", "kind": "reel"}],
    )
    status = profile_status(store, "creator_one", now=T0 + timedelta(seconds=120))
    assert status["last_successful_check"] is not None
    assert "succeeded" in status["status_text"].lower()


async def test_cleanup_preserves_active_profiles_and_success_history(store):
    create_profile(store, "active_creator")
    create_profile(store, "old_paused")
    create_profile(store, "old_blocked")
    update_profile(store, "old_paused", status="paused")
    update_profile(store, "old_blocked", status="blocked")
    old = "2020-01-01T00:00:00+00:00"
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    with store._transaction() as db:
        db.execute("UPDATE creator_profiles SET updated_at=? WHERE username IN ('active_creator','old_paused','old_blocked')", (old,))
        db.execute(
            """INSERT INTO check_history
               (profile_username, kind, status, error, evidence_summary,
                captured_at, raw_response_metadata, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            ("active_creator", "reel", "failed", "restricted_media", "old failure",
             old, "{}", old),
        )
        db.execute(
            """INSERT INTO check_history
               (profile_username, kind, status, error, evidence_summary,
                captured_at, raw_response_metadata, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            ("active_creator", "reel", "success", None, "old success",
             old, "{}", old),
        )

    count = cleanup_profiles(store, ttl_days=30, now=now)
    assert count >= 1
    remaining = {profile["username"] for profile in list_profiles(store)}
    assert "active_creator" in remaining
    assert "old_paused" not in remaining
    assert "old_blocked" not in remaining
    with store._transaction() as db:
        statuses = [
            row[0]
            for row in db.execute(
                "SELECT status FROM check_history WHERE profile_username='active_creator'"
            )
        ]
    assert "success" in statuses
    assert "failed" not in statuses


async def test_rollback_only_empty_profile(store):
    create_profile(store, "creator_empty")
    assert rollback_profile(store, "creator_empty") is True
    with pytest.raises(LabError, match="not_found"):
        get_profile(store, "creator_empty")

    create_profile(store, "creator_with_history")
    check_profile(store, "creator_with_history", now=T0)
    with pytest.raises(LabError, match="not_empty"):
        rollback_profile(store, "creator_with_history")


async def test_creator_schema_and_check_result():
    profile = CreatorProfile(username="testcreator", status="active")
    assert profile.to_dict()["username"] == "testcreator"
    assert profile.to_dict()["enabled"] is True
    assert profile.to_dict()["check_interval"] == 86400

    result = CheckResult(status="success", evidence_summary="test")
    payload = result.to_dict()
    assert payload["status"] == "success"
    assert payload["evidence_summary"] == "test"
    assert payload["error"] is None


async def test_migration_upgrade_and_rollback(tmp_path):
    root = tmp_path / "legacy"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    db_path = root / "imports.sqlite3"
    with sqlite3.connect(str(db_path)) as db:
        for statement in SCHEMA:
            db.execute(statement)
        db.execute("PRAGMA application_id=0x53504C42")
        db.execute("PRAGMA user_version=1")
    os.chmod(db_path, 0o600)

    store = Store(root)
    with sqlite3.connect(str(db_path)) as db:
        names = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        assert {"analysis_jobs", "transcripts", "frames", "candidates",
                "creator_profiles", "check_history", "_meta"}.issubset(names)
        ver = db.execute(
            "SELECT value FROM _meta WHERE key='schema_version'"
        ).fetchone()
        assert ver is not None and int(ver[0]) >= 3

    create_profile(store, "legacy_creator")
    with pytest.raises(LabError, match="not_empty"):
        store.rollback()

    fresh_root = tmp_path / "fresh"
    fresh = Store(fresh_root)
    fresh.rollback()
    with sqlite3.connect(str(fresh.path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert db.execute("PRAGMA application_id").fetchone() == (0,)
        assert not db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()


async def test_tampered_schema_is_rejected(tmp_path):
    store = Store(tmp_path / "tamper")
    with sqlite3.connect(str(store.path)) as db:
        db.execute("DROP TABLE creator_profiles")
    with pytest.raises(LabError, match="unsafe_storage"):
        Store(tmp_path / "tamper")
    with pytest.raises(LabError, match="unsafe_storage"):
        list_profiles(store)


async def test_creator_operations_do_not_touch_trading_state(store):
    before = set(sys.modules)
    create_profile(store, "creator_one", check_interval=60)
    check_profile(store, "creator_one", now=T0)
    profile_status(store, "creator_one", now=T0)
    update_profile(store, "creator_one", status="paused")
    cleanup_profiles(store, ttl_days=30, now=T0)
    new_modules = set(sys.modules) - before
    forbidden = (
        "core.intraday.paper_trading",
        "core.paper_trading_repo",
        "core.paper_trading_analytics",
        "core.paper_trading_migration",
        "db.models",
    )
    assert not any(module.startswith(prefix) for module in new_modules for prefix in forbidden)


async def test_python_s_import_and_creator_flow(tmp_path):
    script = """
import sys
from pathlib import Path
from core.strategy_lab import Store, CreatorProfile
store = Store(Path(sys.argv[1]))
created = CreatorProfile.create(store, "offline_creator")
assert created["duplicate"] is False and created["status"] == "active"
result = CreatorProfile.check_profile(store, "offline_creator")
assert result["status"] == "unavailable"
assert result["error"] == "authorization_unavailable"
assert result["manual_fallback"] is True
"""
    subprocess.run(
        [sys.executable, "-S", "-c", script, str(tmp_path / "lab")],
        cwd=Path(__file__).resolve().parents[2],
        check=True,
        timeout=20,
    )


async def test_api_authentication_precedes_body_and_storage(transport, tmp_path):
    async def unread():
        pytest.fail("read unauthenticated body")
        yield b""

    async with client(transport, headers={}) as api:
        assert (await api.get("creators")).status_code == 401
        assert (await api.post("creators", content=unread())).status_code == 401
        assert (await api.patch("creators/private", content=unread())).status_code == 401
        assert (await api.post("creators/private/check")).status_code == 401
        assert (await api.post("creators/private/retry")).status_code == 401
        assert (await api.post("creators/private/status")).status_code == 401
        assert (await api.post("creators/cleanup")).status_code == 401
    assert not (tmp_path / "inbox").exists()


async def test_api_creator_crud_check_retry_status_and_cleanup(transport):
    async with client(transport) as api:
        created = await api.post(
            "creators", json={"username": "api_creator", "check_interval": 60}
        )
        assert created.status_code == 200
        record = created.json()
        assert record["duplicate"] is False
        assert record["status"] == "active"

        duplicate = await api.post("creators", json={"username": "api_creator"})
        assert duplicate.status_code == 200
        assert duplicate.json()["duplicate"] is True

        invalid = await api.post("creators", json={"username": "bad name!"})
        assert invalid.status_code == 422
        assert invalid.json() == {"detail": "invalid_username"}

        bad_json = await api.post("creators", content=b"{not json")
        assert bad_json.status_code == 422
        assert bad_json.json() == {"detail": "invalid_input"}

        missing = await api.get("creators/missing")
        assert missing.status_code == 404
        assert missing.json() == {"detail": "not_found"}
        assert (await api.post("creators/missing/check")).status_code == 404

        listed = await api.get("creators")
        assert listed.status_code == 200
        assert [item["username"] for item in listed.json()] == ["api_creator"]

        got = await api.get("creators/api_creator")
        assert got.status_code == 200
        assert got.json()["username"] == "api_creator"

        paused = await api.patch("creators/api_creator", json={"status": "paused"})
        assert paused.status_code == 200
        assert paused.json()["status"] == "paused"

        invalid_status = await api.patch(
            "creators/api_creator", json={"status": "deleted"}
        )
        assert invalid_status.status_code == 422
        assert invalid_status.json() == {"detail": "invalid_status"}

        status = await api.post("creators/api_creator/status")
        assert status.status_code == 200
        body = status.json()
        assert body["enabled"] is False
        assert body["automatic_monitoring_available"] is False
        assert "paused" in body["status_text"].lower()

        await api.patch("creators/api_creator", json={"status": "active"})
        checked = await api.post("creators/api_creator/check")
        assert checked.status_code == 200
        result = checked.json()
        assert result["status"] == "unavailable"
        assert result["error"] == "authorization_unavailable"
        assert result["retryable"] is True
        assert result["manual_fallback"] is True

        await api.patch("creators/api_creator", json={"restricted_media": True})
        failed = await api.post("creators/api_creator/check")
        assert failed.status_code == 200
        assert failed.json()["error"] == "restricted_media"

        conflict = await api.post("creators/api_creator/retry")
        assert conflict.status_code == 409
        assert conflict.json() == {"detail": "not_retryable"}

        cleaned = await api.post("creators/cleanup")
        assert cleaned.status_code == 200
        assert cleaned.json()["count"] == 0


async def test_routers_are_registered_correctly():
    source = Path(__file__).resolve().parents[2] / "main.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    includes = []
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "include_router":
                includes.append(ast.unparse(node))
        if isinstance(node, ast.ImportFrom) and node.module == "api":
            imported.update(alias.name for alias in node.names)
    assert "app.include_router(strategy_lab.router)" in includes
    assert "app.include_router(strategy_lab_analysis.router)" in includes
    assert "app.include_router(creator_monitoring.router)" in includes
    assert "creator_monitoring" in imported

    from api.creator_monitoring import router
    paths = {route.path for route in router.routes}
    assert "/api/creator-monitoring/creators" in paths
    assert "/api/creator-monitoring/creators/{username}" in paths
    assert "/api/creator-monitoring/creators/{username}/check" in paths
    assert "/api/creator-monitoring/creators/{username}/retry" in paths
    assert "/api/creator-monitoring/creators/{username}/status" in paths
    assert "/api/creator-monitoring/creators/cleanup" in paths
