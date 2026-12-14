"""
@date        2026-06-29
@area        bot
@reason      Persistir la configuración de cada bot y sus estrategias asignadas
@summary     Bot + BotStrategy (many-to-many bots↔estrategias)
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class Bot(Base):
    __tablename__ = "bots"

    id:               Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id:          Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name:             Mapped[str]       = mapped_column(String(200), nullable=False)
    platform:         Mapped[str]       = mapped_column(String(50),  nullable=False)
    symbol:           Mapped[str]       = mapped_column(String(50),  nullable=False)
    mode:             Mapped[str]       = mapped_column(String(20),  nullable=False)   # REAL | SIMULATED
    aggregation_mode: Mapped[str]       = mapped_column(String(20),  nullable=False)   # CONSENSUS | ANY | WEIGHTED
    weighted_threshold: Mapped[float]   = mapped_column(Float, default=65.0)
    max_daily_loss:   Mapped[float | None] = mapped_column(Float, nullable=True)
    max_ops_per_hour: Mapped[int | None]   = mapped_column(Integer, nullable=True)

    # Qué cuenta usar para órdenes. Si None, usa el primer conector activo de la plataforma.
    connector_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("connector_accounts.id", ondelete="SET NULL"),
        nullable=True,
    )

    tick_interval_sec: Mapped[int]   = mapped_column(Integer, default=60)
    quantity:          Mapped[float] = mapped_column(Float,   default=0.001)

    status:    Mapped[str]      = mapped_column(String(20), default="stopped")   # active|paused|stopped|error
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BotStrategy(Base):
    __tablename__ = "bot_strategies"

    bot_id:      Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("bots.id", ondelete="CASCADE"), primary_key=True)
    strategy_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("strategy_registry.id"), primary_key=True)
    is_active:   Mapped[bool]      = mapped_column(Boolean, default=True)
