"""
@date        2026-06-28
@area        bot
@reason      Auditoría completa de cada orden ejecutada (real o simulada) por un bot
@summary     Trade — una fila por orden ejecutada; signals_json guarda las señales que la originaron
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, JSON, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class Trade(Base):
    __tablename__ = "trades"

    id:           Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    bot_id:       Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("bots.id"), nullable=False, index=True)
    symbol:       Mapped[str]       = mapped_column(String(50),  nullable=False)
    side:         Mapped[str]       = mapped_column(String(10),  nullable=False)   # BUY | SELL
    quantity:     Mapped[float]     = mapped_column(Float, nullable=False)
    price:        Mapped[float]     = mapped_column(Float, nullable=False)
    order_id:     Mapped[str]       = mapped_column(String(100), nullable=False)
    order_type:   Mapped[str]       = mapped_column(String(20),  nullable=False)
    mode:         Mapped[str]       = mapped_column(String(20),  nullable=False)   # REAL | SIMULATED
    signals_json: Mapped[dict]      = mapped_column(JSON, nullable=False)          # señales que dispararon la orden
    executed_at:  Mapped[datetime]  = mapped_column(DateTime(timezone=True), server_default=func.now())
