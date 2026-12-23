"""SQLAlchemy ORM models for StockPulse Pro (PostgreSQL/Neon)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.database import Base


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class AlertDirection(str, PyEnum):
    ABOVE = "above"
    BELOW = "below"


class AlertStatus(str, PyEnum):
    PENDING = "pending"
    TRIGGERED = "triggered"
    CANCELLED = "cancelled"


class SignalStrength(str, PyEnum):
    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"


class RecommendationAction(str, PyEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class Horizon(str, PyEnum):
    INTRADAY = "intraday"
    SWING = "swing"
    POSITIONAL = "positional"


class EvaluationStatus(str, PyEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


# ---------------------------------------------------------------------------
# Core Tables
# ---------------------------------------------------------------------------
class Watchlist(Base):
    """User watchlist of symbols."""
    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class Portfolio(Base):
    """Portfolio holdings."""
    __tablename__ = "portfolio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    buy_price: Mapped[float] = mapped_column(Float, nullable=False)
    buy_date: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class StockNote(Base):
    """User notes per symbol."""
    __tablename__ = "stock_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (Index("ix_stock_notes_symbol_created", "symbol", "created_at"),)


class AppConfig(Base):
    """Application configuration key-value store (API keys, feature flags, etc.)."""
    __tablename__ = "app_config"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# Alerts & Signals
# ---------------------------------------------------------------------------
class Alert(Base):
    """Price alerts (basic + pro + telegram unified)."""
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    direction: Mapped[AlertDirection] = mapped_column(
        String(10), nullable=False, default=AlertDirection.ABOVE
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[AlertStatus] = mapped_column(
        String(16), nullable=False, default=AlertStatus.PENDING, index=True
    )
    triggered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    triggered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    # Pro/Telegram extensions
    alert_type: Mapped[str] = mapped_column(String(32), default="price", nullable=False)
    condition_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    webhook_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    __table_args__ = (
        Index("ix_alerts_symbol_status", "symbol", "status"),
        Index("ix_alerts_created_at", "created_at"),
    )


class SignalLog(Base):
    """Technical signal history."""
    __tablename__ = "signals_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    signal_type: Mapped[str] = mapped_column(String(64), nullable=False)
    indicator: Mapped[str] = mapped_column(String(64), nullable=False)
    strength: Mapped[Optional[SignalStrength]] = mapped_column(String(16), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_signals_symbol_created", "symbol", "created_at"),)


# ---------------------------------------------------------------------------
# Sentinel / AI Analysis
# ---------------------------------------------------------------------------
class SentinelAlert(Base):
    """Sentinel-generated alerts with AI reasoning."""
    __tablename__ = "sentinel_alerts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # low/medium/high/critical
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    data_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="new", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class SentinelDigest(Base):
    """Daily/weekly market digests."""
    __tablename__ = "sentinel_digests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest_type: Mapped[str] = mapped_column(String(32), nullable=False)  # daily/weekly
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    content_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)


# ---------------------------------------------------------------------------
# Paper Trading
# ---------------------------------------------------------------------------
class PaperPortfolio(Base):
    """Paper trading portfolio state."""
    __tablename__ = "paper_portfolio"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    avg_price: Mapped[float] = mapped_column(Float, nullable=False)
    current_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unrealized_pnl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    realized_pnl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class PaperOrder(Base):
    """Paper trading order history."""
    __tablename__ = "paper_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(10), nullable=False)  # BUY/SELL
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    order_type: Mapped[str] = mapped_column(String(20), nullable=False)  # MARKET/LIMIT
    status: Mapped[str] = mapped_column(String(20), default="filled", nullable=False)
    filled_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    fees: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


# ---------------------------------------------------------------------------
# Recommendations & Evaluations
# ---------------------------------------------------------------------------
class RecScan(Base):
    """Recommendation scan metadata."""
    __tablename__ = "rec_scans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    trigger: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    holdings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scanned_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    no_data_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    not_enough_data_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_rec_scans_date_status", "trade_date", "status"),)


class RecRecommendation(Base):
    """Individual stock recommendations."""
    __tablename__ = "rec_recommendations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    trade_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(10), default="NSE", nullable=False)
    horizon: Mapped[Horizon] = mapped_column(String(16), nullable=False, index=True)
    recommendation: Mapped[RecommendationAction] = mapped_column(String(10), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    data_as_of: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    stale_data: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reference_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    buy_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sell_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    signals_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    holding_qty: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    holding_avg_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    holding_weight_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    scan_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("rec_scans.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    scan: Mapped[Optional[RecScan]] = relationship("RecScan", backref="recommendations")

    __table_args__ = (
        Index("ix_rec_rec_symbol_date", "symbol", "trade_date"),
        Index("ix_rec_rec_horizon_action", "horizon", "recommendation"),
    )


class RecEvaluation(Base):
    """Recommendation performance evaluation."""
    __tablename__ = "rec_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recommendation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("rec_recommendations.id"), nullable=False, index=True
    )
    horizon_key: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[EvaluationStatus] = mapped_column(
        String(16), default=EvaluationStatus.PENDING, nullable=False, index=True
    )
    end_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    ref_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    end_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    gross_return_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cost_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    net_return_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bench_return_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    excess_return_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mfe_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mae_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    days_used: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    recommendation: Mapped[RecRecommendation] = relationship("RecRecommendation")

    __table_args__ = (
        UniqueConstraint("recommendation_id", "horizon_key", name="uq_rec_eval_rec_horizon"),
        Index("ix_rec_eval_status_horizon", "status", "horizon_key"),
    )


# ---------------------------------------------------------------------------
# Decisions & Audit (from existing schema)
# ---------------------------------------------------------------------------
class Decision(Base):
    """Trading decisions with provenance."""
    __tablename__ = "decisions"

    decision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_decisions_symbol_created", "symbol", "created_at"),)


class OutboxEvent(Base):
    """Outbox pattern for reliable event publishing."""
    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_name: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False, index=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    dispatched_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_outbox_status_created", "status", "created_at"),)


class AuditLog(Base):
    """Immutable audit trail."""
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    symbol: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    entry_text: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_audit_log_timestamp", "timestamp"),)


# ---------------------------------------------------------------------------
# Multi-User Auth & Generic State Migration Tables
# ---------------------------------------------------------------------------
class User(Base):
    """Registered platform user for multi-user authentication."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="user", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class UserSession(Base):
    """Hashed server-side bearer session token with expiry."""
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class AppStateRecord(Base):
    """Generic PostgreSQL store for migrated JSON state files (excludes secrets)."""
    __tablename__ = "app_state_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    namespace: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (UniqueConstraint("namespace", "key", name="uq_app_state_namespace_key"),)