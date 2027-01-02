"""Validated, provider-aware deployment configuration for cloud, self-hosted & hybrid modes.

Environment variables (all optional; defaults preserve existing Railway/Neon/Upstash behavior):
- HOSTING_PROVIDER: ``railway`` | ``self_hosted`` (default: ``railway``)
- DATABASE_PROVIDER: ``neon`` | ``local`` | ``postgres`` (default: ``neon`` for railway, ``local`` for self_hosted)
- REDIS_PROVIDER: ``upstash`` | ``local`` | ``redis`` (default: ``upstash`` for railway, ``local`` for self_hosted)

Never logs credentials, connection strings, or API keys.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any

VALID_HOSTING_PROVIDERS = frozenset({"railway", "self_hosted"})
VALID_DATABASE_PROVIDERS = frozenset({"neon", "local"})
VALID_REDIS_PROVIDERS = frozenset({"upstash", "local"})

_DB_ALIASES = {"postgres": "local", "postgresql": "local", "self_hosted": "local"}
_REDIS_ALIASES = {"redis": "local", "self_hosted": "local"}


class ProviderConfigError(ValueError):
    """Raised when provider environment variables contain invalid values."""


@dataclass(frozen=True)
class ProviderConfig:
    hosting_provider: str = "railway"
    database_provider: str = "neon"
    redis_provider: str = "upstash"

    @property
    def is_railway(self) -> bool:
        return self.hosting_provider == "railway"

    @property
    def is_self_hosted(self) -> bool:
        return self.hosting_provider == "self_hosted"

    @property
    def uses_neon(self) -> bool:
        return self.database_provider == "neon"

    @property
    def uses_local_db(self) -> bool:
        return self.database_provider == "local"

    @property
    def uses_upstash(self) -> bool:
        return self.redis_provider == "upstash"

    @property
    def uses_local_redis(self) -> bool:
        return self.redis_provider == "local"

    @property
    def mode(self) -> str:
        if self.hosting_provider == "railway" and self.uses_neon and self.uses_upstash:
            return "cloud"
        if self.is_self_hosted and self.uses_local_db and self.uses_local_redis:
            return "self_hosted"
        return "hybrid"

    def is_resource_applicable(self, resource: str) -> bool:
        if resource in {"neon_transfer", "neon_compute", "neon_storage"}:
            return self.uses_neon
        if resource == "upstash_redis":
            return self.uses_upstash
        if resource == "railway":
            return self.is_railway
        if resource == "inngest":
            return os.getenv("INNGEST_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "hosting_provider": self.hosting_provider,
            "database_provider": self.database_provider,
            "redis_provider": self.redis_provider,
            "mode": self.mode,
            "uses_neon": self.uses_neon,
            "uses_local_db": self.uses_local_db,
            "uses_upstash": self.uses_upstash,
            "uses_local_redis": self.uses_local_redis,
            "is_railway": self.is_railway,
            "is_self_hosted": self.is_self_hosted,
        }


def load_provider_config() -> ProviderConfig:
    """Read and strictly validate hosting, database, and Redis provider settings."""
    raw_hosting = os.getenv("HOSTING_PROVIDER", "").strip().lower()
    if not raw_hosting:
        hosting = "railway"
    elif raw_hosting in VALID_HOSTING_PROVIDERS:
        hosting = raw_hosting
    else:
        raise ProviderConfigError(
            f"Invalid HOSTING_PROVIDER '{raw_hosting}'. Expected one of: {sorted(VALID_HOSTING_PROVIDERS)}"
        )

    default_db = "neon" if hosting == "railway" else "local"
    raw_db = os.getenv("DATABASE_PROVIDER", "").strip().lower()
    db_norm = _DB_ALIASES.get(raw_db, raw_db) if raw_db else default_db
    if db_norm not in VALID_DATABASE_PROVIDERS:
        raise ProviderConfigError(
            f"Invalid DATABASE_PROVIDER '{raw_db}'. Expected one of: {sorted(VALID_DATABASE_PROVIDERS)}"
        )

    default_redis = "upstash" if hosting == "railway" else "local"
    raw_redis = os.getenv("REDIS_PROVIDER", "").strip().lower()
    redis_norm = _REDIS_ALIASES.get(raw_redis, raw_redis) if raw_redis else default_redis
    if redis_norm not in VALID_REDIS_PROVIDERS:
        raise ProviderConfigError(
            f"Invalid REDIS_PROVIDER '{raw_redis}'. Expected one of: {sorted(VALID_REDIS_PROVIDERS)}"
        )

    return ProviderConfig(
        hosting_provider=hosting,
        database_provider=db_norm,
        redis_provider=redis_norm,
    )
