"""Creator profile management and monitoring for Strategy Lab Phase 3.

All operations use the private Strategy Lab SQLite store. No network
requests are made by this module. Authorized profile discovery is not
configured unless a fetcher is explicitly supplied; the default check
reports that monitoring is unavailable and points to the manual fallback
(submitting a link or uploading a video).
"""

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .media import LabError
from .analysis import classify_transcript  # re-exported for compatibility

STATUSES = ("active", "paused", "blocked")
DEFAULT_CHECK_INTERVAL = 86400
USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,64}$")
MEDIA_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

PERMANENT_ERRORS = {"restricted_media", "monitoring_disabled", "invalid_response"}
RETRYABLE_ERRORS = {
    "rate_limited",
    "authorization_unavailable",
    "temporary_failure",
    "validation_timeout",
    "validator_unavailable",
}

MANUAL_FALLBACK_MESSAGE = (
    "Authorized profile discovery is unavailable. Use the Strategy Lab "
    "manual fallback: submit an Instagram permalink or upload a permitted video."
)


def _now(now: Optional[datetime] = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _validate_username(username: str) -> str:
    if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
        raise LabError("invalid_username")
    return username


def _validate_status(status: str) -> str:
    if status not in STATUSES:
        raise LabError("invalid_status")
    return status


def _validate_interval(check_interval: Any) -> int:
    if type(check_interval) is not int or check_interval < 1:
        raise LabError("invalid_interval")
    return check_interval


def _validate_media_items(items: Any) -> List[Dict[str, str]]:
    if not isinstance(items, list):
        raise LabError("invalid_response")
    validated = []
    for item in items:
        if not isinstance(item, dict):
            raise LabError("invalid_response")
        media_id = item.get("media_id")
        kind = item.get("kind", "reel")
        if not isinstance(media_id, str) or not MEDIA_ID_RE.fullmatch(media_id):
            raise LabError("invalid_response")
        if kind not in ("reel", "post"):
            raise LabError("invalid_response")
        summary = item.get("evidence_summary", "")
        if not isinstance(summary, str):
            raise LabError("invalid_response")
        validated.append({
            "media_id": media_id,
            "kind": kind,
            "evidence_summary": summary[:500],
        })
    return validated


def _last_successful_check(db, username: str) -> Optional[str]:
    row = db.execute(
        "SELECT MAX(captured_at) FROM check_history "
        "WHERE profile_username=? AND status='success'",
        (username,),
    ).fetchone()
    return row[0] if row else None


def _last_check(db, username: str) -> Optional[Dict[str, Any]]:
    row = db.execute(
        "SELECT status, error, evidence_summary, captured_at, media_id "
        "FROM check_history WHERE profile_username=? ORDER BY id DESC LIMIT 1",
        (username,),
    ).fetchone()
    return dict(row) if row else None


def _profile_dict(db, row) -> Dict[str, Any]:
    record = dict(row)
    record["restricted_media"] = bool(record["restricted_media"])
    record["enabled"] = record["status"] == "active"
    record["last_successful_check"] = _last_successful_check(db, record["username"])
    record["last_check"] = _last_check(db, record["username"])
    return record


def _result(
    username: str,
    status: str,
    error: Optional[str] = None,
    evidence_summary: str = "",
    captured_at: Optional[str] = None,
    raw_response_metadata: Optional[Dict[str, Any]] = None,
    new_posts: int = 0,
    duplicates: int = 0,
) -> "CheckResult":
    retryable = error in RETRYABLE_ERRORS
    manual_fallback = error in (
        "authorization_unavailable",
        "restricted_media",
        "monitoring_disabled",
        "rate_limited",
    )
    return CheckResult(
        username=username,
        status=status,
        error=error,
        evidence_summary=evidence_summary,
        captured_at=captured_at,
        raw_response_metadata=raw_response_metadata or {},
        retryable=retryable,
        manual_fallback=manual_fallback,
        new_posts=new_posts,
        duplicates=duplicates,
    )


def _record_check(db, username: str, result: "CheckResult",
                  media_id: Optional[str] = None) -> None:
    db.execute(
        """INSERT INTO check_history
           (profile_username, kind, status, error, evidence_summary,
            media_id, captured_at, raw_response_metadata, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            username,
            "reel",
            result.status,
            result.error,
            result.evidence_summary,
            media_id,
            result.captured_at or _iso(_now()),
            json.dumps(result.raw_response_metadata, sort_keys=True),
            _iso(_now()),
        ),
    )


def _touch_profile(db, username: str, captured_at: str, *,
                   increment_failed: bool = False, reset_failed: bool = False) -> None:
    if reset_failed:
        db.execute(
            "UPDATE creator_profiles SET last_checked=?, failed_streak=0, updated_at=? "
            "WHERE username=?",
            (captured_at, captured_at, username),
        )
    elif increment_failed:
        db.execute(
            "UPDATE creator_profiles SET last_checked=?, "
            "failed_streak=failed_streak+1, updated_at=? WHERE username=?",
            (captured_at, captured_at, username),
        )
    else:
        db.execute(
            "UPDATE creator_profiles SET last_checked=?, updated_at=? WHERE username=?",
            (captured_at, captured_at, username),
        )


def _check_impl(db, profile_row, now: datetime, fetcher) -> "CheckResult":
    profile = dict(profile_row)
    username = profile["username"]
    captured_at = _iso(now)

    if profile["status"] != "active":
        result = _result(
            username, "unavailable", "monitoring_disabled",
            "Monitoring is paused or blocked for this creator.",
            captured_at,
        )
        _record_check(db, username, result)
        return result

    if profile["restricted_media"]:
        result = _result(
            username, "failed", "restricted_media",
            "Media is restricted; use manual upload or a submitted link.",
            captured_at,
        )
        _record_check(db, username, result)
        _touch_profile(db, username, captured_at, increment_failed=True)
        return result

    check_interval = profile["check_interval"]
    last_checked = _parse_dt(profile["last_checked"])
    if last_checked is not None:
        next_allowed = last_checked + timedelta(seconds=check_interval)
        if now < next_allowed:
            result = _result(
                username, "unavailable", "rate_limited",
                f"Next check is allowed after {_iso(next_allowed)}.",
                captured_at,
            )
            _record_check(db, username, result)
            return result

    if fetcher is None:
        result = _result(
            username, "unavailable", "authorization_unavailable",
            MANUAL_FALLBACK_MESSAGE, captured_at,
        )
        _record_check(db, username, result)
        _touch_profile(db, username, captured_at)
        return result

    try:
        items = fetcher(username)
    except LabError as exc:
        code = exc.code
        if code == "restricted_media":
            result = _result(
                username, "failed", "restricted_media",
                "Media is restricted; use manual upload or a submitted link.",
                captured_at,
            )
            _record_check(db, username, result)
            _touch_profile(db, username, captured_at, increment_failed=True)
            return result
        if code in RETRYABLE_ERRORS:
            result = _result(username, "unavailable", code, code, captured_at)
            _record_check(db, username, result)
            _touch_profile(db, username, captured_at)
            return result
        result = _result(username, "failed", code, code, captured_at)
        _record_check(db, username, result)
        _touch_profile(db, username, captured_at, increment_failed=True)
        return result
    except (TimeoutError, OSError) as exc:
        result = _result(username, "unavailable", "temporary_failure", str(exc)[:200], captured_at)
        _record_check(db, username, result)
        _touch_profile(db, username, captured_at)
        return result

    if items is None:
        result = _result(
            username, "unavailable", "authorization_unavailable",
            MANUAL_FALLBACK_MESSAGE, captured_at,
        )
        _record_check(db, username, result)
        _touch_profile(db, username, captured_at)
        return result

    try:
        validated = _validate_media_items(items)
    except LabError:
        result = _result(
            username, "failed", "invalid_response",
            "Monitoring response did not match the expected format.",
            captured_at,
        )
        _record_check(db, username, result)
        _touch_profile(db, username, captured_at, increment_failed=True)
        return result

    existing_ids = {
        row[0]
        for row in db.execute(
            "SELECT media_id FROM check_history "
            "WHERE profile_username=? AND media_id IS NOT NULL",
            (username,),
        )
    }
    new_posts = 0
    duplicates = 0
    seen = set()
    for item in validated:
        media_id = item["media_id"]
        if media_id in existing_ids or media_id in seen:
            duplicates += 1
            continue
        seen.add(media_id)
        new_posts += 1
        db.execute(
            """INSERT INTO check_history
               (profile_username, kind, status, error, evidence_summary,
                media_id, captured_at, raw_response_metadata, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                username,
                item["kind"],
                "success",
                None,
                item["evidence_summary"],
                media_id,
                captured_at,
                json.dumps({"media_id": media_id}),
                captured_at,
            ),
        )

    if new_posts == 0 and duplicates == 0:
        summary = "0 new posts (successful empty check)"
    else:
        summary = f"{new_posts} new post(s), {duplicates} duplicate(s) skipped"
    metadata = {"new_posts": new_posts, "duplicates": duplicates}
    result = _result(
        username, "success", None, summary, captured_at,
        raw_response_metadata=metadata,
        new_posts=new_posts, duplicates=duplicates,
    )
    _record_check(db, username, result)
    _touch_profile(db, username, captured_at, reset_failed=True)
    return result


def create_profile(store, username: str, check_interval: int = DEFAULT_CHECK_INTERVAL,
                   status: str = "active") -> Dict[str, Any]:
    """Create a creator profile; duplicate usernames return the existing profile."""
    username = _validate_username(username)
    status = _validate_status(status)
    check_interval = _validate_interval(check_interval)
    now_iso = _iso(_now())
    with store._transaction() as db:
        row = db.execute(
            "SELECT * FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        if row is not None:
            record = _profile_dict(db, row)
            record["duplicate"] = True
            return record
        db.execute(
            """INSERT INTO creator_profiles
               (username, status, last_checked, check_interval, failed_streak,
                restricted_media, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (username, status, None, check_interval, 0, 0, now_iso, now_iso),
        )
        row = db.execute(
            "SELECT * FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        record = _profile_dict(db, row)
        record["duplicate"] = False
        return record


def get_profile(store, username: str) -> Dict[str, Any]:
    with store._transaction() as db:
        row = db.execute(
            "SELECT * FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        if row is None:
            raise LabError("not_found")
        return _profile_dict(db, row)


def list_profiles(store) -> List[Dict[str, Any]]:
    with store._transaction() as db:
        rows = db.execute(
            "SELECT * FROM creator_profiles ORDER BY created_at DESC, username ASC"
        ).fetchall()
        return [_profile_dict(db, row) for row in rows]


def update_profile(store, username: str, *, status: Optional[str] = None,
                   check_interval: Optional[int] = None,
                   restricted_media: Optional[bool] = None) -> Dict[str, Any]:
    updates = []
    params: List[Any] = []
    if status is not None:
        updates.append("status=?")
        params.append(_validate_status(status))
    if check_interval is not None:
        updates.append("check_interval=?")
        params.append(_validate_interval(check_interval))
    if restricted_media is not None:
        if not isinstance(restricted_media, bool):
            raise LabError("invalid_input")
        updates.append("restricted_media=?")
        params.append(1 if restricted_media else 0)
    with store._transaction() as db:
        row = db.execute(
            "SELECT * FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        if row is None:
            raise LabError("not_found")
        if updates:
            updates.append("updated_at=?")
            params.append(_iso(_now()))
            params.append(username)
            db.execute(
                f"UPDATE creator_profiles SET {', '.join(updates)} WHERE username=?",
                params,
            )
            row = db.execute(
                "SELECT * FROM creator_profiles WHERE username=?", (username,)
            ).fetchone()
        return _profile_dict(db, row)


def check_profile(store, username: str, *, now: Optional[datetime] = None,
                  fetcher=None) -> Dict[str, Any]:
    """Run one monitoring check cycle for a creator profile.

    With no fetcher configured, returns an explicit unavailable result
    and the manual fallback message. No network access is performed.
    """
    now_dt = _now(now)
    with store._transaction() as db:
        row = db.execute(
            "SELECT * FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        if row is None:
            raise LabError("not_found")
        return _check_impl(db, row, now_dt, fetcher).to_dict()


def retry_profile(store, username: str, *, now: Optional[datetime] = None,
                  fetcher=None) -> Dict[str, Any]:
    """Retry the latest failed/unavailable check when it is retryable."""
    with store._transaction() as db:
        row = db.execute(
            "SELECT * FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        if row is None:
            raise LabError("not_found")
        latest = db.execute(
            "SELECT status, error FROM check_history "
            "WHERE profile_username=? ORDER BY id DESC LIMIT 1",
            (username,),
        ).fetchone()
    if latest is None:
        raise LabError("not_retryable")
    if latest["status"] == "success" or latest["error"] in PERMANENT_ERRORS:
        raise LabError("not_retryable")
    return check_profile(store, username, now=now, fetcher=fetcher)


def profile_status(store, username: str, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Return a human-readable status record for UI display."""
    now_dt = _now(now)
    profile = get_profile(store, username)
    status = profile["status"]
    last_check = profile.get("last_check")
    next_check_at = None
    last_checked = _parse_dt(profile.get("last_checked"))
    if last_checked is not None:
        next_check_at = _iso(last_checked + timedelta(seconds=profile["check_interval"]))

    if status == "paused":
        status_text = "Monitoring paused. Manual link or upload fallback is available."
    elif status == "blocked":
        status_text = "Monitoring blocked. Manual link or upload fallback is available."
    elif last_check is None:
        status_text = "Monitoring active. No checks have been run yet."
    elif last_check["status"] == "success":
        status_text = f"Monitoring active. Last check succeeded: {last_check['evidence_summary']}."
    elif last_check["status"] == "failed":
        status_text = (
            f"Monitoring active. Last check failed: {last_check['error']}. "
            "Manual link or upload fallback is available."
        )
    else:
        status_text = (
            f"Monitoring active. Last check unavailable: {last_check['error']}. "
            "Manual link or upload fallback is available."
        )

    return {
        "username": username,
        "status": status,
        "enabled": status == "active",
        "status_text": status_text,
        "last_checked": profile.get("last_checked"),
        "last_successful_check": profile.get("last_successful_check"),
        "next_check_at": next_check_at,
        "failed_streak": profile["failed_streak"],
        "restricted_media": profile["restricted_media"],
        "check_interval": profile["check_interval"],
        "automatic_monitoring_available": False,
        "manual_fallback": MANUAL_FALLBACK_MESSAGE,
        "last_check": last_check,
    }


def cleanup_profiles(store, ttl_days: int = 30, *,
                     now: Optional[datetime] = None) -> int:
    """Remove old non-success check history and inactive profiles.

    Active creator profiles are always retained.
    """
    if type(ttl_days) is not int or ttl_days < 0:
        raise LabError("invalid_input")
    cutoff = _iso(_now(now) - timedelta(days=ttl_days))
    with store._transaction() as db:
        removed_profiles = db.execute(
            "DELETE FROM creator_profiles WHERE status != 'active' AND updated_at <= ?",
            (cutoff,),
        ).rowcount
        removed_history = db.execute(
            "DELETE FROM check_history WHERE status != 'success' AND created_at <= ?",
            (cutoff,),
        ).rowcount
        return removed_profiles + removed_history


def rollback_profile(store, username: str) -> bool:
    """Remove a creator profile only when it has no check history."""
    with store._transaction() as db:
        row = db.execute(
            "SELECT 1 FROM creator_profiles WHERE username=?", (username,)
        ).fetchone()
        if row is None:
            raise LabError("not_found")
        if db.execute(
            "SELECT 1 FROM check_history WHERE profile_username=? LIMIT 1", (username,)
        ).fetchone():
            raise LabError("not_empty")
        db.execute("DELETE FROM creator_profiles WHERE username=?", (username,))
        return True


class CheckResult:
    """Result of a creator monitoring check."""

    def __init__(self, status: str, error: Optional[str] = None,
                 evidence_summary: str = "", captured_at: Optional[str] = None,
                 raw_response_metadata: Optional[Dict[str, Any]] = None,
                 username: Optional[str] = None,
                 retryable: Optional[bool] = None,
                 manual_fallback: Optional[bool] = None,
                 new_posts: int = 0, duplicates: int = 0):
        self.username = username
        self.status = status
        self.error = error
        self.evidence_summary = evidence_summary or ""
        self.captured_at = captured_at
        self.raw_response_metadata = raw_response_metadata or {}
        self.retryable = bool(retryable) if retryable is not None else (error in RETRYABLE_ERRORS)
        self.manual_fallback = bool(manual_fallback) if manual_fallback is not None else False
        self.new_posts = new_posts
        self.duplicates = duplicates

    def __repr__(self):
        return f"CheckResult(status={self.status}, error={self.error})"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "username": self.username,
            "status": self.status,
            "error": self.error,
            "evidence_summary": self.evidence_summary,
            "captured_at": self.captured_at,
            "raw_response_metadata": self.raw_response_metadata,
            "retryable": self.retryable,
            "manual_fallback": self.manual_fallback,
            "new_posts": self.new_posts,
            "duplicates": self.duplicates,
        }


class CreatorProfile:
    """Creator profile record and lifecycle operations."""

    def __init__(self, username, status="active", last_checked=None,
                 check_interval=DEFAULT_CHECK_INTERVAL, failed_streak=0,
                 restricted_media=False, created_at="", updated_at=""):
        self.username = username
        self.status = status
        self.last_checked = last_checked
        self.check_interval = check_interval
        self.failed_streak = failed_streak
        self.restricted_media = bool(restricted_media)
        self.created_at = created_at
        self.updated_at = updated_at

    def __repr__(self):
        return f"CreatorProfile(username={self.username}, status={self.status})"

    def to_dict(self):
        return {
            "username": self.username,
            "status": self.status,
            "last_checked": self.last_checked,
            "check_interval": self.check_interval,
            "failed_streak": self.failed_streak,
            "restricted_media": self.restricted_media,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "enabled": self.status == "active",
        }

    @classmethod
    def create(cls, store, username, check_interval=DEFAULT_CHECK_INTERVAL):
        return create_profile(store, username, check_interval=check_interval)

    @classmethod
    def get(cls, store, username):
        return get_profile(store, username)

    @classmethod
    def list(cls, store):
        return list_profiles(store)

    @classmethod
    def update(cls, store, username, **kwargs):
        return update_profile(store, username, **kwargs)

    @classmethod
    def check_profile(cls, store, username, **kwargs):
        return check_profile(store, username, **kwargs)

    @classmethod
    def retry(cls, store, username, **kwargs):
        return retry_profile(store, username, **kwargs)

    @classmethod
    def status(cls, store, username, **kwargs):
        return profile_status(store, username, **kwargs)

    @classmethod
    def cleanup(cls, store, ttl_days=30, **kwargs):
        return cleanup_profiles(store, ttl_days=ttl_days, **kwargs)

    @classmethod
    def rollback(cls, store, username):
        return rollback_profile(store, username)
