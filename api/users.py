"""Multi-user authentication & session endpoints.

Coexists with the single-operator APP_API_KEY auth so existing local workflows
and automated tests remain unaffected.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from core.auth import SESSION_COOKIE_NAME, is_production_env, rate_limiter
from core.users import (
    SESSION_TTL_HOURS,
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from db.database import async_session_factory
from db.models import User, UserSession

router = APIRouter(prefix="/api/users", tags=["users"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: Optional[str] = Field(None, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


async def resolve_user_from_token(raw: str) -> Optional[User]:
    """Validate a raw session token against the hashed ``UserSession`` table."""
    if not raw:
        return None
    token_hash = hash_session_token(raw)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    async with async_session_factory() as session:
        result = await session.execute(
            select(User, UserSession)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == token_hash)
        )
        row = result.first()
        if not row:
            return None
        user, user_session = row
        if not user.is_active or user_session.expires_at < now:
            await session.execute(delete(UserSession).where(UserSession.id == user_session.id))
            await session.commit()
            return None
        return user


def _set_session_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=is_production_env(),
        max_age=SESSION_TTL_HOURS * 3600,
        path="/",
    )


async def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(None),
) -> User:
    raw = _extract_bearer(authorization) or request.cookies.get(SESSION_COOKIE_NAME)
    if not raw:
        raise HTTPException(status_code=401, detail="Bearer session token required")
    user = await resolve_user_from_token(raw)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session token")
    request.state.auth_identity = f"user:{user.id}"
    return user


@router.post("/register")
async def register_user(req: RegisterRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"register:{client_ip}", limit=10, window_seconds=60)
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    async with async_session_factory() as session:
        existing = await session.execute(select(User).where(User.email == email))
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=409, detail="Email already registered")
        user = User(
            email=email,
            display_name=(req.display_name or email.split("@")[0]).strip(),
            password_hash=hash_password(req.password),
            role="user",
            is_active=True,
        )
        session.add(user)
        await session.flush()
        raw_token, token_hash, expires_at = generate_session_token()
        session.add(UserSession(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
        await session.commit()
        _set_session_cookie(response, raw_token)
        return {
            "status": "success",
            "user": {"id": user.id, "email": user.email, "display_name": user.display_name, "role": user.role},
            "token": raw_token,
            "expires_at": expires_at.isoformat() + "Z",
        }


@router.post("/login")
async def login_user(req: LoginRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"
    email = req.email.strip().lower()
    rate_limiter.check(f"login:{client_ip}:{email}", limit=10, window_seconds=60)
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if not user or not user.is_active or not verify_password(req.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        raw_token, token_hash, expires_at = generate_session_token()
        session.add(UserSession(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
        await session.commit()
        _set_session_cookie(response, raw_token)
        return {
            "status": "success",
            "user": {"id": user.id, "email": user.email, "display_name": user.display_name, "role": user.role},
            "token": raw_token,
            "expires_at": expires_at.isoformat() + "Z",
        }


@router.post("/logout")
async def logout_user(request: Request, response: Response, authorization: Optional[str] = Header(None)):
    raw = _extract_bearer(authorization) or request.cookies.get(SESSION_COOKIE_NAME)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    if not raw:
        return {"status": "success", "revoked": False}
    token_hash = hash_session_token(raw)
    async with async_session_factory() as session:
        await session.execute(delete(UserSession).where(UserSession.token_hash == token_hash))
        await session.commit()
    return {"status": "success", "revoked": True}


@router.get("/me")
async def get_me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "created_at": user.created_at.isoformat() + "Z",
    }
