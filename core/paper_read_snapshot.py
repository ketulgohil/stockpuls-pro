"""Verified, display-only mirrors of committed paper account payloads."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from core.intraday.paper_trading import validate_paper_account


def _path(path):
    path = Path(path)
    return path.with_name(path.name + ".verified.json")


def _digest(account_id, revision, generation, payload):
    value = json.dumps(
        [account_id, revision, generation, payload],
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate_payload(payload):
    validate_paper_account(payload)
    for position in payload["positions"]:
        if position["status"] == "OPEN":
            mark = position.get("current_price")
            if mark is None or not math.isfinite(float(mark)) or float(mark) <= 0:
                raise ValueError("Open position has no usable mark")


@contextmanager
def _locked(path):
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def read_verified_snapshot(account_id, path):
    """Reject legacy, corrupt, mismatched and partial mirrors."""
    try:
        envelope = json.loads(_path(path).read_text())
        payload = envelope["payload"]
        revision = envelope["revision"]
        generation = envelope["reset_generation"]
        if (envelope["schema"] != 1 or envelope["account_id"] != account_id
                or type(revision) is not int or revision < 0
                or type(generation) is not int or generation < 0
                or type(payload) is not dict
                or int(payload["reset_generation"]) != generation
                or int(payload["_revision" if account_id == "auto_trial" else "version"]) != revision
                or envelope["sha256"] != _digest(account_id, revision, generation, payload)):
            return None
        _validate_payload(payload)
        return envelope
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        return None


def write_verified_snapshot(account_id, path, payload, revision, generation):
    """Mirror only a caller-confirmed committed payload; never downgrade it."""
    origin = path
    path = _path(path)
    temp_path = None
    try:
        revision, generation = int(revision), int(generation)
        if (revision < 0 or generation < 0
                or int(payload["reset_generation"]) != generation
                or int(payload["_revision" if account_id == "auto_trial" else "version"]) != revision):
            return False
        _validate_payload(payload)
        with _locked(path):
            previous = read_verified_snapshot(account_id, origin)
            if previous and (generation, revision) < (
                previous["reset_generation"], previous["revision"]
            ):
                return False
            envelope = {
                "schema": 1, "account_id": account_id,
                "revision": revision, "reset_generation": generation,
                "snapshot_at": datetime.now(timezone.utc).isoformat(),
                "payload": payload,
                "sha256": _digest(account_id, revision, generation, payload),
            }
            with tempfile.NamedTemporaryFile(
                "w", dir=path.parent, prefix=f".{path.name}.",
                encoding="utf-8", delete=False,
            ) as handle:
                temp_path = handle.name
                json.dump(envelope, handle, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        return True
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        return False
    finally:
        if temp_path is not None and os.path.exists(temp_path):
            os.unlink(temp_path)
