import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from core.strategy_lab import LabError, Store, media


def test_without_optional_validator(tmp_path):
    script = """
import sys
from pathlib import Path
from core.strategy_lab import Store
store = Store(Path(sys.argv[1]))
assert store.add_reference("https://instagram.com/p/A/")["status"] == "ready"
result = store.add_upload("clip.mp4", bytes(4) + b"ftypisom" + bytes(100))
assert result["status"] == "failed" and result["error"] == "validator_unavailable"
assert result["retryable"] and result["evidence"]
"""
    subprocess.run([sys.executable, "-S", "-c", script, str(tmp_path)],
                   cwd=Path(__file__).resolve().parents[2], check=True, timeout=10)
    assert any(row["retryable"] for row in Store(tmp_path).list())


def test_interrupted_insert(tmp_path, monkeypatch):
    store = Store(tmp_path)
    url = "https://instagram.com/p/AbC/"

    def interrupt(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(store, "_validate", interrupt)
    with pytest.raises(KeyboardInterrupt):
        store.add_reference(url)
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT count(*) FROM sources").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM evidence").fetchone() == (0,)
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
    with pytest.raises(LabError, match="invalid_video"):
        Store(tmp_path).add_upload("again.mp4", b"\0\0\0\x18ftypisom" + bytes(100))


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
