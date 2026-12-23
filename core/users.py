"""Password hashing and hashed session-token helpers using Python stdlib only."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

SESSION_TTL_HOURS = 24 * 7  # 7 days


def hash_password(password: str) -> str:
    """Hash a password using salted scrypt (format: scrypt$salt_hex$digest_hex)."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash using constant-time compare."""
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def generate_session_token() -> tuple[str, str, datetime]:
    """Return (raw_token, sha256_token_hash, expires_at_utc_naive)."""
    raw = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)).replace(tzinfo=None)
    return raw, token_hash, expires_at


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
