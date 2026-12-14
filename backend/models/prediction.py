"""
@date        2026-07-05
@area        analytics
@reason      Predicciones simuladas de Joel sobre rondas Up/Down de Polymarket, sin apostar real
@summary     Prediction — una fila por predicción; se resuelve sola cuando la ronda cierra
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class Prediction(Base):
    __tablename__ = "predictions"

    id:          Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id:     Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    asset:       Mapped[str]       = mapped_column(String(10),  nullable=False)   # btc | eth | xrp | doge
    round_slug:  Mapped[str]       = mapped_column(String(200), nullable=False)
    question:    Mapped[str]       = mapped_column(Text, nullable=False)
    direction:   Mapped[str]       = mapped_column(String(4),  nullable=False)    # UP | DOWN
    amount_usd:  Mapped[float]     = mapped_column(Float, nullable=False)         # monto ficticio apostado
    entry_price: Mapped[float]     = mapped_column(Float, nullable=False)         # precio de mercado al predecir (0-1)

    resolved:    Mapped[bool]      = mapped_column(Boolean, default=False)
    winner:      Mapped[str | None] = mapped_column(String(4), nullable=True)     # UP | DOWN, una vez resuelto
    profit_usd:  Mapped[float | None] = mapped_column(Float, nullable=True)       # +ganancia / -pérdida

    created_at:  Mapped[datetime]  = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
