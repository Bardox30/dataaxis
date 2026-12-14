"""
@date        2026-06-28
@area        strategy
@reason      Registrar cada estrategia subida con su metadata y versionado
@summary     StrategyRecord — una fila por versión de estrategia
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class StrategyRecord(Base):
    __tablename__ = "strategy_registry"

    id:             Mapped[uuid.UUID]    = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id:        Mapped[uuid.UUID]    = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name:           Mapped[str]          = mapped_column(String(200), nullable=False)
    filename:       Mapped[str]          = mapped_column(String(200), nullable=False)
    filepath:       Mapped[str]          = mapped_column(Text, nullable=False)
    entry_function: Mapped[str]          = mapped_column(String(20), nullable=False)   # get_signal | get_signals
    direction_type: Mapped[str]          = mapped_column(String(20), nullable=False)   # LONG_SHORT | YES_NO
    markets:        Mapped[list]         = mapped_column(JSON, nullable=False)
    has_score:      Mapped[bool]         = mapped_column(Boolean, default=False)
    version:        Mapped[int]          = mapped_column(Integer, default=1)
    parent_id:      Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    is_active:      Mapped[bool]         = mapped_column(Boolean, default=True)
    uploaded_at:    Mapped[datetime]     = mapped_column(DateTime(timezone=True), server_default=func.now())
