"""Database configuration and session management for PostgreSQL (Neon)."""
from __future__ import annotations

import os
import ssl
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Dict, Tuple

from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL or POSTGRES_URL environment variable not set. "
        "Configure your Neon/PostgreSQL connection string in .env"
    )

# Ensure async driver (asyncpg) is used
# Strip unsupported query parameters for asyncpg (e.g., channel_binding)
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode

def build_asyncpg_connect_args(url: str) -> Tuple[str, Dict[str, Any]]:
    """Strip DSN params unsupported by asyncpg while preserving explicit SSL policy.

    Maps PostgreSQL ``sslmode`` values explicitly to ``connect_args['ssl']`` so
    stripping ``sslmode`` from the URL never silently weakens TLS verification.
    """
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)
    sslmode_vals = query_params.get("sslmode")
    sslmode = sslmode_vals[0].strip().lower() if sslmode_vals else None

    connect_args: Dict[str, Any] = {}
    if sslmode == "disable":
        connect_args["ssl"] = False
    elif sslmode == "require":
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ctx
    elif sslmode == "verify-ca":
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_REQUIRED
        connect_args["ssl"] = ctx
    elif sslmode == "verify-full":
        connect_args["ssl"] = ssl.create_default_context()

    unsupported = {"channel_binding", "sslmode"}
    filtered = {k: v for k, v in query_params.items() if k not in unsupported}
    new_query = urlencode(filtered, doseq=True)
    return urlunparse(parsed._replace(query=new_query)), connect_args


def _strip_asyncpg_params(url: str) -> str:
    """Remove query parameters not supported by asyncpg."""
    cleaned_url, _ = build_asyncpg_connect_args(url)
    return cleaned_url


if DATABASE_URL.startswith("postgresql://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
elif DATABASE_URL.startswith("postgres://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+asyncpg://", 1)
else:
    ASYNC_DATABASE_URL = DATABASE_URL

# Strip unsupported params for asyncpg while preserving explicit SSL connect_args
ASYNC_DATABASE_URL, ASYNC_CONNECT_ARGS = build_asyncpg_connect_args(ASYNC_DATABASE_URL)

# ---------------------------------------------------------------------------
# SQLAlchemy Base & Metadata
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


# ---------------------------------------------------------------------------
# Engines & Session Factories
# ---------------------------------------------------------------------------
def _int_env(name: str, default: int, *, min_value: int = 1, max_value: int = 50) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return max(min_value, min(max_value, value))
    except (TypeError, ValueError):
        return default


# Async engine for FastAPI request lifecycle (bounded for Neon efficiency)
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    **({
        "poolclass": NullPool,
    } if os.getenv("TESTING") == "1" else {
        "pool_size": _int_env("DB_ASYNC_POOL_SIZE", 5),
        "max_overflow": _int_env("DB_ASYNC_MAX_OVERFLOW", 10, min_value=0),
        "pool_recycle": _int_env("DB_POOL_RECYCLE_SECONDS", 300, min_value=30, max_value=3600),
        "pool_timeout": _int_env("DB_POOL_TIMEOUT_SECONDS", 10, min_value=1, max_value=60),
    }),
    connect_args=ASYNC_CONNECT_ARGS,
)

async_session_factory = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

# Sync engine for Alembic migrations & one-off scripts
sync_url = DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
if "postgresql://" in sync_url and "postgresql+psycopg2://" not in sync_url:
    sync_url = sync_url.replace("postgresql://", "postgresql+psycopg2://", 1)
sync_engine = create_engine(
    sync_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=_int_env("DB_SYNC_POOL_SIZE", 3),
    max_overflow=_int_env("DB_SYNC_MAX_OVERFLOW", 5, min_value=0),
    pool_recycle=_int_env("DB_POOL_RECYCLE_SECONDS", 300, min_value=30, max_value=3600),
    pool_timeout=_int_env("DB_POOL_TIMEOUT_SECONDS", 10, min_value=1, max_value=60),
)

sync_session_factory = sessionmaker(sync_engine, expire_on_commit=False)


# ---------------------------------------------------------------------------
# Session Dependencies
# ---------------------------------------------------------------------------
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for async database session."""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


@asynccontextmanager
async def get_async_session_context() -> AsyncGenerator[AsyncSession, None]:
    """Context manager for async session outside FastAPI (e.g., background tasks)."""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


def get_sync_session():
    """Sync session for Alembic migrations and CLI scripts."""
    return sync_session_factory()


# ---------------------------------------------------------------------------
# Init / Health Check
# ---------------------------------------------------------------------------
async def init_db() -> None:
    """Create all tables (used in tests or initial setup; prefer Alembic in prod)."""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """Dispose engine connections on shutdown."""
    await async_engine.dispose()
    sync_engine.dispose()


async def health_check() -> bool:
    """Verify database connectivity."""
    try:
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
