import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

import imageio_ffmpeg
import pytest

from core.strategy_lab import LabError, Store


def clip(tmp_path, ext, source="color=s=32x32"):
    path = tmp_path / f"fixture.{ext}"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi",
                    "-i", source, "-t", "0.2", str(path)], check=True, timeout=10)
    return path.read_bytes()


@pytest.mark.parametrize("ext", ["mp4", "mov", "avi"])
def test_real_video(tmp_path, ext):
    data = clip(tmp_path, ext)
    root = tmp_path / "lab"
    result = Store(root).add_upload(f"clip.{ext}", data)
    assert result.pop("duplicate") is False
    assert result["status"] == "ready" and result["evidence"]
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    assert result["size_bytes"] == len(data)
    assert str(tmp_path) not in json.dumps(result)
    assert Store(root).get(result["id"]) == result
    assert Store(root).add_upload(f"copy.{ext}", data)["duplicate"]


@pytest.mark.parametrize("filename,data", [
    ("a.mp4", b""), ("a.mov", b"<html>"), ("a.mp4", b"\0\0\0\x18ftypisom" + bytes(100)),
    ("a.avi", b"RIFF\0\0\0\0AVI " + bytes(100)), ("a.exe", b"video"),
    ("../a.mp4", b"video"), ("a\n.mp4", b"video"),
])
def test_rejected(tmp_path, filename, data):
    store = Store(tmp_path)
    with pytest.raises(LabError):
        store.add_upload(filename, data)
    assert store.list() == []


def test_audio_and_wrong_container(tmp_path):
    store = Store(tmp_path / "lab")
    for data in (clip(tmp_path, "mp4", "sine"), clip(tmp_path, "avi")):
        with pytest.raises(LabError, match="invalid_video"):
            store.add_upload("a.mp4", data)


def test_size_before_hash(tmp_path, monkeypatch):
    store = Store(tmp_path)
    monkeypatch.setattr(hashlib, "sha256", lambda *_: pytest.fail("hashed oversized input"))
    with pytest.raises(LabError, match="too_large"):
        store.add_upload("a.mp4", bytes(64 * 1024**2 + 1))


def test_timeout_retry_concurrent(tmp_path, monkeypatch):
    data = clip(tmp_path, "mp4")
    root = tmp_path / "lab"

    def timeout(cmd, **kwargs):
        assert cmd[cmd.index("-protocol_whitelist") + 1] == "fd"
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    with monkeypatch.context() as m:
        m.setattr(subprocess, "run", timeout)
        failed = Store(root).add_upload("x.mp4", data)
    assert failed["status"] == "failed" and failed["retryable"]
    ready = Store(root).retry(failed["id"])
    assert ready["status"] == "ready" and not ready["duplicate"]
    assert ready["id"] == failed["id"] and not ready["retryable"]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: Store(tmp_path / "other").add_upload("x.mp4", data), range(4)))
    assert len({r["id"] for r in results}) == 1
    assert sum(r["duplicate"] for r in results) == 3
