"""reconcile schema with ORM models (users, sessions, app_state, paper_portfolio PK)

Revision ID: a9f3e21b4c8d
Revises: 7c2bb074d77f
Create Date: 2026-12-25 09:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a9f3e21b4c8d"
down_revision: Union[str, Sequence[str], None] = "7c2bb074d77f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _portfolio_totals(conn, table_name: str) -> tuple:
    row = conn.execute(
        sa.text(
            f"SELECT COUNT(*), "
            f"COALESCE(SUM(quantity), 0.0), "
            f"COALESCE(SUM(quantity * avg_price), 0.0), "
            f"COALESCE(SUM(unrealized_pnl), 0.0), "
            f"COALESCE(SUM(realized_pnl), 0.0) "
            f"FROM {table_name}"
        )
    ).fetchone()
    return (
        int(row[0]),
        round(float(row[1]), 8),
        round(float(row[2]), 8),
        round(float(row[3]), 8),
        round(float(row[4]), 8),
    )


def upgrade() -> None:
    """Apply additive schema reconciliation with zero data loss."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    # 1. Create missing multi-user auth & migrated state tables additively.
    if "users" not in tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("display_name", sa.String(length=128), nullable=True),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("role", sa.String(length=32), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        )
        op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    if "user_sessions" not in tables:
        op.create_table(
            "user_sessions",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name=op.f("fk_user_sessions_user_id_users"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        )
        op.create_index(op.f("ix_user_sessions_expires_at"), "user_sessions", ["expires_at"], unique=False)
        op.create_index(op.f("ix_user_sessions_token_hash"), "user_sessions", ["token_hash"], unique=True)
        op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)

    if "app_state_records" not in tables:
        op.create_table(
            "app_state_records",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("namespace", sa.String(length=64), nullable=False),
            sa.Column("key", sa.String(length=128), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_app_state_records")),
            sa.UniqueConstraint("namespace", "key", name="uq_app_state_namespace_key"),
        )
        op.create_index(op.f("ix_app_state_records_namespace"), "app_state_records", ["namespace"], unique=False)

    # 2. Reconcile paper_portfolio from legacy id PK -> symbol PK with full data check.
    if "paper_portfolio" in tables:
        pk_cols = inspector.get_pk_constraint("paper_portfolio").get("constrained_columns") or []
        if pk_cols != ["symbol"]:
            before_totals = _portfolio_totals(bind, "paper_portfolio")
            dup = bind.execute(
                sa.text(
                    "SELECT symbol, COUNT(*) FROM paper_portfolio "
                    "GROUP BY symbol HAVING COUNT(*) > 1 LIMIT 1"
                )
            ).fetchone()
            if dup is not None:
                raise RuntimeError(
                    f"Cannot reconcile paper_portfolio PK: duplicate symbol {dup[0]!r} detected."
                )

            op.create_table(
                "paper_portfolio_new",
                sa.Column("symbol", sa.String(length=32), nullable=False),
                sa.Column("quantity", sa.Float(), nullable=False),
                sa.Column("avg_price", sa.Float(), nullable=False),
                sa.Column("current_price", sa.Float(), nullable=True),
                sa.Column("unrealized_pnl", sa.Float(), nullable=False),
                sa.Column("realized_pnl", sa.Float(), nullable=False),
                sa.Column("updated_at", sa.DateTime(), nullable=False),
                sa.PrimaryKeyConstraint("symbol", name="pk_paper_portfolio_new"),
            )
            bind.execute(
                sa.text(
                    "INSERT INTO paper_portfolio_new "
                    "(symbol, quantity, avg_price, current_price, unrealized_pnl, realized_pnl, updated_at) "
                    "SELECT symbol, quantity, avg_price, current_price, unrealized_pnl, realized_pnl, updated_at "
                    "FROM paper_portfolio"
                )
            )
            after_totals = _portfolio_totals(bind, "paper_portfolio_new")
            if before_totals != after_totals:
                raise RuntimeError(
                    f"paper_portfolio reconciliation mismatch: before={before_totals} after={after_totals}"
                )

            existing_indexes = {idx["name"] for idx in inspector.get_indexes("paper_portfolio")}
            if "ix_paper_portfolio_symbol" in existing_indexes:
                op.drop_index("ix_paper_portfolio_symbol", table_name="paper_portfolio")
            op.drop_table("paper_portfolio")
            op.rename_table("paper_portfolio_new", "paper_portfolio")
            if bind.dialect.name == "postgresql":
                bind.execute(
                    sa.text(
                        "ALTER TABLE paper_portfolio "
                        "RENAME CONSTRAINT pk_paper_portfolio_new TO pk_paper_portfolio"
                    )
                )


def downgrade() -> None:
    """Reverse reconciliation safely back to 7c2bb074d77f with exact row preservation."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    # Refuse destructive downgrade if newly introduced tables contain data.
    for guarded_table in ("app_state_records", "user_sessions", "users"):
        if guarded_table in tables:
            count = bind.execute(sa.text(f"SELECT COUNT(*) FROM {guarded_table}")).scalar() or 0
            if int(count) > 0:
                raise RuntimeError(
                    f"Refusing downgrade: table {guarded_table!r} contains {count} row(s). "
                    "Back up and explicitly clear before downgrading."
                )

    if "paper_portfolio" in tables:
        pk_cols = inspector.get_pk_constraint("paper_portfolio").get("constrained_columns") or []
        if pk_cols == ["symbol"]:
            before_totals = _portfolio_totals(bind, "paper_portfolio")
            op.create_table(
                "paper_portfolio_old",
                sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
                sa.Column("symbol", sa.String(length=32), nullable=False),
                sa.Column("quantity", sa.Float(), nullable=False),
                sa.Column("avg_price", sa.Float(), nullable=False),
                sa.Column("current_price", sa.Float(), nullable=True),
                sa.Column("unrealized_pnl", sa.Float(), nullable=False),
                sa.Column("realized_pnl", sa.Float(), nullable=False),
                sa.Column("updated_at", sa.DateTime(), nullable=False),
                sa.PrimaryKeyConstraint("id", name="pk_paper_portfolio_old"),
                sa.UniqueConstraint("symbol", name="uq_paper_portfolio_symbol_old"),
            )
            bind.execute(
                sa.text(
                    "INSERT INTO paper_portfolio_old "
                    "(symbol, quantity, avg_price, current_price, unrealized_pnl, realized_pnl, updated_at) "
                    "SELECT symbol, quantity, avg_price, current_price, unrealized_pnl, realized_pnl, updated_at "
                    "FROM paper_portfolio"
                )
            )
            after_totals = _portfolio_totals(bind, "paper_portfolio_old")
            if before_totals != after_totals:
                raise RuntimeError(
                    f"paper_portfolio downgrade mismatch: before={before_totals} after={after_totals}"
                )
            op.drop_table("paper_portfolio")
            op.rename_table("paper_portfolio_old", "paper_portfolio")
            if bind.dialect.name == "postgresql":
                bind.execute(
                    sa.text(
                        "ALTER TABLE paper_portfolio "
                        "RENAME CONSTRAINT pk_paper_portfolio_old TO pk_paper_portfolio"
                    )
                )
                bind.execute(
                    sa.text(
                        "ALTER TABLE paper_portfolio "
                        "RENAME CONSTRAINT uq_paper_portfolio_symbol_old TO uq_paper_portfolio_symbol"
                    )
                )
            op.create_index(op.f("ix_paper_portfolio_symbol"), "paper_portfolio", ["symbol"], unique=False)

    if "app_state_records" in tables:
        op.drop_index(op.f("ix_app_state_records_namespace"), table_name="app_state_records")
        op.drop_table("app_state_records")
    if "user_sessions" in tables:
        op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
        op.drop_index(op.f("ix_user_sessions_token_hash"), table_name="user_sessions")
        op.drop_index(op.f("ix_user_sessions_expires_at"), table_name="user_sessions")
        op.drop_table("user_sessions")
    if "users" in tables:
        op.drop_index(op.f("ix_users_email"), table_name="users")
        op.drop_table("users")
