import asyncio

import httpx
import pytest
from fastapi import FastAPI

from core import auth
from core.strategy_lab import media

pytestmark = pytest.mark.anyio
KEY = {"X-API-Key": "test-only"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def transport(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "inbox"))
    monkeypatch.setattr(auth, "_API_KEY", KEY["X-API-Key"])
    from api.strategy_lab import router

    app = FastAPI()
    app.include_router(router)
    return httpx.ASGITransport(app=app)


def client(transport, headers=KEY):
    return httpx.AsyncClient(transport=transport, base_url="http://test/api/strategy-lab/", headers=headers)


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
async def test_auth_precedes_body_and_storage(transport, tmp_path, headers):
    async def unread():
        pytest.fail("read unauthenticated body")
        yield b""

    async with client(transport, headers) as api:
        for path in ("sources", "sources/private"):
            assert (await api.get(path)).status_code == 401
        for path in ("references", "uploads", "sources/private/retry", "cleanup"):
            assert (await api.post(path, content=unread())).status_code == 401
    assert not (tmp_path / "inbox").exists()


@pytest.mark.parametrize("path,limit", [
    ("uploads?filename=clip.mp4", 64 * 1024**2),
    ("references", 16 * 1024),
])
async def test_stream_stops_at_first_excess_byte(transport, path, limit):
    async def chunks():
        chunk = bytes(limit // 64)
        for _ in range(64):
            yield chunk
        yield b"x"
        pytest.fail("read past limit")

    async with client(transport) as api:
        response = await api.post(path, content=chunks())
        assert response.status_code == 413
        assert response.json() == {"detail": "too_large"}
        assert (await api.get("sources")).json() == []


@pytest.mark.parametrize("path,body,status,code", [
    ("references", b"private", 422, "invalid_url"),
    ("references", b'["private"]', 422, "invalid_url"),
    ("references", b'{"url":{"private":0}}', 422, "invalid_url"),
    ("references", b'{"url":"https://private.example/"}', 422, "invalid_url"),
    ("references", b"[" * 2000, 422, "invalid_url"),
    ("uploads", b"private", 422, "invalid_filename"),
    ("uploads?filename=../private.mp4", b"private", 422, "invalid_filename"),
    ("uploads?filename=private.txt", b"private", 415, "unsupported_type"),
    ("uploads?filename=private.mp4", b"", 422, "empty_upload"),
    ("uploads?filename=private.mp4", b"<html>private", 422, "invalid_video"),
    ("sources/private/retry", b"", 404, "not_found"),
])
async def test_safe_errors(transport, path, body, status, code):
    async with client(transport) as api:
        response = await api.post(path, content=body)
        assert response.status_code == status
        assert response.json() == {"detail": code}
        assert (await api.get("sources")).json() == []


async def test_storage_error(transport, tmp_path):
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox").chmod(0o755)
    async with client(transport) as api:
        response = await api.get("sources")
        assert response.status_code == 503
        assert response.json() == {"detail": "unsafe_storage"}


async def test_reference_lifecycle(transport):
    async with client(transport) as api:
        url = "https://instagram.com/p/Test/"
        record = (await api.post("references", json={"url": url})).json()
        assert record.pop("duplicate") is False
        assert record["status"] == "ready"
        duplicate = await api.post("references", json={"url": url + "?igsh=private"})
        assert duplicate.json() == {**record, "duplicate": True}
        path = f"sources/{record['id']}"
        assert (await api.get(path)).json() == record
        conflict = await api.post(path + "/retry")
        assert conflict.status_code == 409
        assert conflict.json() == {"detail": "not_retryable"}
        assert (await api.post("cleanup")).json() == {"count": 0}
        assert (await api.get("sources")).json() == [record]


async def test_raw_bytes_with_json_header_and_retry(transport, monkeypatch):
    data = bytes(4) + b"ftypisom" + bytes(100)
    attempts = []

    def decode(fmt, original, root):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        attempts.append(original)
        if len(attempts) == 1:
            raise OSError("private")

    monkeypatch.setattr(media, "decode", decode)
    async with client(transport) as api:
        api.headers["Content-Type"] = "application/json"
        record = (await api.post("uploads?filename=clip.mp4", content=data)).json()
        assert record["retryable"] and record["error"] == "validator_unavailable"
        duplicate = await api.post("uploads?filename=other.mp4", content=data)
        assert duplicate.json() == {**record, "duplicate": True}
        retry = await api.post(f"sources/{record['id']}/retry")
        assert retry.json()["status"] == "ready"
        assert attempts == [data, data]
