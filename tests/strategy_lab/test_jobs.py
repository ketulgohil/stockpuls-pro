import sqlite3

import pytest

from core.strategy_lab import LabError, Store, media


def test_interrupted_insert(tmp_path):
    store = Store(tmp_path)
    url = "https://instagram.com/p/AbC/"
    with sqlite3.connect(store.path) as db:
        db.execute("CREATE TRIGGER stop BEFORE INSERT ON jobs BEGIN SELECT RAISE(ABORT,'stop'); END")
    with pytest.raises(LabError):
        store.add_reference(url)
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT count(*) FROM sources").fetchone() == (0,)
        db.execute("DROP TRIGGER stop")
    assert Store(tmp_path).add_reference(url)["duplicate"] is False


def unavailable(*_):
    raise OSError("decoder missing")


def test_invalid_after_transient_failure(tmp_path, monkeypatch):
    store = Store(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(media, "decode", unavailable)
        result = store.add_upload("bad.mp4", b"\0\0\0\x18ftypisom" + bytes(100))
    with pytest.raises(LabError, match="invalid_video"):
        store.retry(result["id"])
    failed = store.get(result["id"])
    assert failed["error"] == "invalid_video" and not failed["retryable"]


def test_cleanup_only_expired_failures(tmp_path, monkeypatch):
    store = Store(tmp_path)
    unrelated = tmp_path / "keep"
    unrelated.write_bytes(b"keep")
    ready = store.add_reference("https://instagram.com/p/A/")
    monkeypatch.setattr(media, "decode", unavailable)
    data = b"\0\0\0\x18ftypisom" + bytes(100)
    old = store.add_upload("old.mp4", data)
    assert store.cleanup() == 0
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE jobs SET updated_at='2000-01-01'")
    fresh = store.add_upload("fresh.mp4", data + b"x")
    assert store.cleanup() == 1 and store.cleanup() == 0
    cleaned = store.get(old["id"])
    assert cleaned["status"] == "cleaned" and not cleaned["retryable"]
    assert not cleaned["evidence"]
    with pytest.raises(LabError, match="not_retryable"):
        store.retry(old["id"])
    assert store.get(ready["id"])["evidence"]
    assert store.get(fresh["id"])["retryable"]
    assert unrelated.read_bytes() == b"keep"
    assert not store.add_upload("again.mp4", data)["duplicate"]
