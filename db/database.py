"""Database configuration and session management for PostgreSQL (Neon)."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import MetaData, create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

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

def _strip_asyncpg_params(url: str) -> str:
    """Remove query parameters not supported by asyncpg."""
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)
    # Remove parameters that asyncpg doesn't support
    unsupported = {"channel_binding", "sslmode"}  # sslmode handled by asyncpg internally
    filtered = {k: v for k, v in query_params.items() if k not in unsupported}
    new_query = urlencode(filtered, doseq=True)
    return urlunparse(parsed._replace(query=new_query))

if DATABASE_URL.startswith("postgresql://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
elif DATABASE_URL.startswith("postgres://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+asyncpg://", 1)
else:
    ASYNC_DATABASE_URL = DATABASE_URL

# Strip unsupported params for asyncpg
ASYNC_DATABASE_URL = _strip_asyncpg_params(ASYNC_DATABASE_URL)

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
# Async engine for FastAPI request lifecycle
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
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
            await conn.execute("SELECT 1")
        return True
    except Exception:
        return False