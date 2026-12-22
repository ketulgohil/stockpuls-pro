import sqlite3

import pytest

from core.strategy_lab import LabError, Store


@pytest.mark.parametrize("url", [
    "http://instagram.com/p/A", "https://instagram.com.evil/p/A",
    "https://instagram.com@evil/p/A", "https://instagram.com:443/p/A",
    "https://l.instagram.com/?u=x", "https://instagram.com/reel/A?next=x",
    "https://instagram.com/p/A/?%75=url", "https://instagram.com/p/A/?redirect_uri=x",
    "https://instagram.com/p/A/extra", "https://instagram.com/p/%2f",
    "https://instagram.com/p/A\n", "https://instagram.com/p/A#redirect=x",
])
def test_bad_url(tmp_path, url):
    with pytest.raises(LabError, match="invalid_url"):
        Store(tmp_path).add_reference(url)


def test_canonical_reference(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path))
    result = Store().add_reference("https://instagram.com/reel/Ab-_?igsh=abc==&utm_source=copy")
    assert result.pop("duplicate") is False
    assert result["label"] == "https://www.instagram.com/reel/Ab-_/"
    assert Store().add_reference(result["label"])["duplicate"]
    assert Store().list() == [result]
    with pytest.raises(LabError, match="not_found"):
        Store().get("absent")


def test_private_and_reversible(tmp_path):
    root = tmp_path / "private"
    store = Store(root)
    assert root.stat().st_mode & 0o777 == 0o700
    assert store.path.stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(store.path) as db:
        assert db.execute("PRAGMA application_id").fetchone()[0] != 0
    store.rollback()
    with sqlite3.connect(store.path) as db:
        assert db.execute("PRAGMA application_id").fetchone() == (0,)
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert not db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    Store(root).add_reference("https://instagram.com/p/A")
    with pytest.raises(LabError, match="not_empty"):
        store.rollback()


@pytest.mark.parametrize("change", [
    "PRAGMA application_id=0",
    "PRAGMA application_id=123",
    "ALTER TABLE jobs ADD COLUMN unrelated TEXT",
    "CREATE TABLE unrelated (id INTEGER)",
])
def test_foreign_or_changed_database_is_preserved(tmp_path, change):
    store = Store(tmp_path)
    with sqlite3.connect(store.path) as db:
        db.execute(change)
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        before = list(db.iterdump())
    for operation in (store.rollback, store.cleanup, store.list, lambda: Store(tmp_path)):
        with pytest.raises(LabError, match="unsafe_storage"):
            operation()
    with sqlite3.connect(store.path) as db:
        assert list(db.iterdump()) == before


def test_links(tmp_path):
    root = tmp_path / "lab"
    path = Store(root).path
    link = tmp_path / "link"
    link.symlink_to(root)
    with pytest.raises(LabError):
        Store(link / "child")
    target = tmp_path / "target"
    target.write_bytes(b"keep")
    path.unlink()
    path.symlink_to(target)
    with pytest.raises(LabError):
        Store(root)
    assert target.read_bytes() == b"keep"
