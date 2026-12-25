"""Tests for SP-04 paper_portfolio upgrade, data reconciliation, and downgrade rehearsal."""

from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def _alembic_config(db_path: Path) -> Config:
    repo_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _snapshot(engine):
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT symbol, quantity, avg_price, current_price, unrealized_pnl, realized_pnl "
                "FROM paper_portfolio ORDER BY symbol ASC"
            )
        ).fetchall()
    return [tuple(r) for r in rows]


def test_paper_portfolio_upgrade_reconciles_and_downgrades_cleanly(tmp_path: Path):
    db_path = tmp_path / "paper_mig.sqlite3"
    cfg = _alembic_config(db_path)

    # Start at initial legacy revision (paper_portfolio.id PK, missing users/sessions/app_state)
    command.upgrade(cfg, "7c2bb074d77f")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert inspect(engine).get_pk_constraint("paper_portfolio")["constrained_columns"] == ["id"]
        now = datetime(2026, 12, 20, 10, 0, 0).isoformat(sep=" ")
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO paper_portfolio "
                    "(symbol, quantity, avg_price, current_price, unrealized_pnl, realized_pnl, updated_at) "
                    "VALUES "
                    "('RELIANCE', 10.0, 2500.0, 2550.0, 500.0, 120.0, :ts), "
                    "('TCS', 5.0, 4000.0, 3980.0, -100.0, 0.0, :ts)"
                ),
                {"ts": now},
            )
        before = _snapshot(engine)
    finally:
        engine.dispose()

    # Upgrade to head -> symbol PK + new tables, exact data preserved
    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        insp = inspect(engine)
        assert insp.get_pk_constraint("paper_portfolio")["constrained_columns"] == ["symbol"]
        assert {"users", "user_sessions", "app_state_records"}.issubset(set(insp.get_table_names()))
        after = _snapshot(engine)
        assert after == before
    finally:
        engine.dispose()

    # Rehearse rollback back to initial revision -> id PK restored, exact data preserved
    command.downgrade(cfg, "7c2bb074d77f")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        insp = inspect(engine)
        assert insp.get_pk_constraint("paper_portfolio")["constrained_columns"] == ["id"]
        assert "users" not in set(insp.get_table_names())
        assert "user_sessions" not in set(insp.get_table_names())
        assert "app_state_records" not in set(insp.get_table_names())
        after_rollback = _snapshot(engine)
        assert after_rollback == before
    finally:
        engine.dispose()


def test_downgrade_refuses_to_drop_populated_users_table(tmp_path: Path):
    import pytest

    db_path = tmp_path / "guarded_mig.sqlite3"
    cfg = _alembic_config(db_path)
    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (email, display_name, password_hash, role, is_active, created_at) "
                    "VALUES ('op@example.com', 'Op', 'scrypt$00$00', 'operator', 1, '2026-12-25 00:00:00')"
                )
            )
    finally:
        engine.dispose()

    with pytest.raises(RuntimeError, match="Refusing downgrade: table 'users' contains 1 row"):
        command.downgrade(cfg, "7c2bb074d77f")
