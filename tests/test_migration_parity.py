"""Tests for SP-04 Alembic schema parity with SQLAlchemy metadata and SSL policy."""

import ssl
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from db.database import build_asyncpg_connect_args
from db.models import Base


def _alembic_config(db_path: Path) -> Config:
    repo_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def test_empty_db_migrates_to_head_matching_metadata(tmp_path: Path):
    db_path = tmp_path / "parity.sqlite3"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        inspector = inspect(engine)
        actual_tables = set(inspector.get_table_names()) - {"alembic_version"}
        expected_tables = set(Base.metadata.tables.keys())
        assert actual_tables == expected_tables

        for table_name, table in Base.metadata.tables.items():
            actual_cols = {col["name"] for col in inspector.get_columns(table_name)}
            expected_cols = {col.name for col in table.columns}
            assert actual_cols == expected_cols, f"Column drift in {table_name}"

            actual_pk = inspector.get_pk_constraint(table_name).get("constrained_columns") or []
            expected_pk = [col.name for col in table.primary_key.columns]
            assert actual_pk == expected_pk, f"Primary key drift in {table_name}"
    finally:
        engine.dispose()


def test_asyncpg_ssl_policy_preserved_explicitly():
    # sslmode=disable
    url, args = build_asyncpg_connect_args("postgresql+asyncpg://u:p@host:5432/db?sslmode=disable&channel_binding=require")
    assert "sslmode=" not in url and "channel_binding=" not in url
    assert args == {"ssl": False}

    # sslmode=require
    url, args = build_asyncpg_connect_args("postgresql+asyncpg://u:p@host:5432/db?sslmode=require")
    assert "sslmode=" not in url
    assert isinstance(args["ssl"], ssl.SSLContext)
    assert args["ssl"].verify_mode == ssl.CERT_NONE
    assert args["ssl"].check_hostname is False

    # sslmode=verify-ca
    url, args = build_asyncpg_connect_args("postgresql+asyncpg://u:p@host:5432/db?sslmode=verify-ca")
    assert "sslmode=" not in url
    assert isinstance(args["ssl"], ssl.SSLContext)
    assert args["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert args["ssl"].check_hostname is False

    # sslmode=verify-full
    url, args = build_asyncpg_connect_args("postgresql+asyncpg://u:p@host:5432/db?sslmode=verify-full")
    assert "sslmode=" not in url
    assert isinstance(args["ssl"], ssl.SSLContext)
    assert args["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert args["ssl"].check_hostname is True

    # unset
    url, args = build_asyncpg_connect_args("postgresql+asyncpg://u:p@host:5432/db")
    assert args == {}
