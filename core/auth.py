"""Authentication and authorization module for StockPulse Pro.

Supports two explicit modes:
1. Single-operator mode via ``APP_API_KEY`` (``X-API-Key`` header or ``Authorization: Bearer <key>``).
2. Multi-user mode via hashed ``UserSession`` tokens delivered in an ``HttpOnly``
   cookie (``sp_session``) or ``Authorization: Bearer <token>`` header.

Production deployments (``ENVIRONMENT=production`` or ``APP_ENV=production``)
must explicitly configure ``APP_API_KEY`` instead of generating an ephemeral key.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, Optional
from urllib.parse import urlsplit, urlunsplit

from fastapi import Depends, Header, HTTPException, Request

# ---------------------------------------------------------------------------
# Persisted configuration (data/auth_config.json, gitignored)
# ---------------------------------------------------------------------------

CONFIG_FILE = Path(__file__).resolve().parent.parent / "data" / "auth_config.json"
SESSION_COOKIE_NAME = "sp_session"


@dataclass(frozen=True)
class AuthPrincipal:
    """Authenticated caller identity with explicit role and auth mechanism."""

    id: str
    role: str
    auth_kind: str  # "operator_key" | "user_session"
    email: Optional[str] = None

    @property
    def is_operator(self) -> bool:
        return self.role in ("operator", "admin")

    @property
    def audit_identity(self) -> str:
        if self.is_operator and self.auth_kind == "operator_key":
            return "operator"
        return f"user:{self.id}"


def is_production_env() -> bool:
    env = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "").strip().lower()
    return env in ("prod", "production")


def redact_secret_url(url: Optional[str]) -> str:
    """Redact username/password credentials embedded in a connection URL."""
    if not url or not isinstance(url, str):
        return ""
    try:
        parts = urlsplit(url)
        if not parts.username and not parts.password:
            return url
        host = parts.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        netloc = f"***@{host}"
        if parts.port is not None:
            netloc = f"{netloc}:{parts.port}"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return "***"


class RateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str, *, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded. Please retry later.",
                    headers={"Retry-After": str(window_seconds)},
                )
            dq.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = RateLimiter()


def load_auth_config() -> dict:
    """Load the persisted auth configuration, or ``{}`` if absent/unreadable."""
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_auth_config(data: dict) -> None:
    """Atomically persist the auth configuration."""
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(CONFIG_FILE) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, CONFIG_FILE)


# ---------------------------------------------------------------------------
# In-memory API key (env var first, then persisted config, else generated)
# ---------------------------------------------------------------------------

_API_KEY: Optional[str] = None


def get_api_key() -> str:
    """Return the configured API key.

    In production (``ENVIRONMENT=production`` / ``APP_ENV=production``), fails
    fast if no explicit key is configured instead of minting an ephemeral key.
    """
    global _API_KEY
    if _API_KEY is None:
        configured = os.environ.get("APP_API_KEY") or load_auth_config().get("api_key")
        if not configured:
            if is_production_env():
                raise RuntimeError(
                    "APP_API_KEY must be explicitly configured in production mode."
                )
            configured = secrets.token_urlsafe(32)
            print("⚠️  No APP_API_KEY set. Generated an ephemeral API key (not logged for security).")
            print("   Set APP_API_KEY in .env to use a fixed key.")
        _API_KEY = configured
    return _API_KEY


def _constant_time_match(candidate: Optional[str], expected: str) -> bool:
    if not candidate or not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


# ---------------------------------------------------------------------------
# FastAPI security schemes (header/cookie based)
# ---------------------------------------------------------------------------

API_KEY_HEADER_NAME = "X-API-Key"


async def _extract_key(
    x_api_key: Optional[str] = Header(None, alias=API_KEY_HEADER_NAME),
    authorization: Optional[str] = Header(None),
) -> Optional[str]:
    """Extract a token from X-API-Key or Authorization: Bearer header."""
    if x_api_key:
        return x_api_key
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(None, 1)[1].strip()
    return None


def ensure_owner_or_operator(principal: AuthPrincipal, owner_user_id: Optional[str]) -> None:
    """Deny cross-user access unless caller is an explicit operator/admin."""
    if principal.is_operator:
        return
    if owner_user_id is None or str(owner_user_id) != str(principal.id):
        raise HTTPException(
            status_code=403,
            detail="Forbidden: resource is not owned by the authenticated principal.",
        )


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

async def verify_api_key(
    request: Request,
    key: Optional[str] = Depends(_extract_key),
) -> bool:
    """Require a valid operator API key. Raises 401 if missing or incorrect."""
    expected = get_api_key()
    if _constant_time_match(key, expected):
        if not getattr(request.state, "auth_identity", None):
            request.state.auth_identity = "operator"
        request.state.auth_principal = AuthPrincipal(
            id="operator", role="operator", auth_kind="operator_key"
        )
        return True
    raise HTTPException(
        status_code=401,
        detail=(
            "Authentication required. Provide the API key via the X-API-Key "
            "header or Authorization: Bearer <key> header."
        ),
        headers={"WWW-Authenticate": 'ApiKey realm="StockPulse Pro"'},
    )


async def require_principal(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias=API_KEY_HEADER_NAME),
    authorization: Optional[str] = Header(None),
) -> AuthPrincipal:
    """Authenticate either an operator API key or a hashed user session."""
    expected = get_api_key()
    candidate = x_api_key
    bearer: Optional[str] = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(None, 1)[1].strip()
        if candidate is None:
            candidate = bearer

    if _constant_time_match(candidate, expected):
        principal = AuthPrincipal(id="operator", role="operator", auth_kind="operator_key")
        request.state.auth_identity = principal.audit_identity
        request.state.auth_principal = principal
        return principal

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    session_token = bearer or cookie_token
    if session_token:
        from api.users import resolve_user_from_token

        user = await resolve_user_from_token(session_token)
        if user is not None:
            principal = AuthPrincipal(
                id=str(user.id),
                role=str(user.role),
                auth_kind="user_session",
                email=str(user.email),
            )
            request.state.auth_identity = principal.audit_identity
            request.state.auth_principal = principal
            return principal

    raise HTTPException(
        status_code=401,
        detail="Authentication required.",
        headers={"WWW-Authenticate": 'Bearer realm="StockPulse Pro"'},
    )


async def require_operator(
    principal: AuthPrincipal = Depends(require_principal),
) -> AuthPrincipal:
    """Require an operator/admin principal; reject ordinary user sessions with 403."""
    if not principal.is_operator:
        raise HTTPException(
            status_code=403,
            detail="Forbidden: operator privileges required.",
        )
    return principal


async def optional_auth(key: Optional[str] = Depends(_extract_key)) -> bool:
    """Optional authentication: returns True only if a valid key is provided."""
    expected = get_api_key()
    return _constant_time_match(key, expected)
