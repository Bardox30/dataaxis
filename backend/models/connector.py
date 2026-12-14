"""
@date        2026-06-28
@area        connector
@reason      Persistir cuentas de conectores con credenciales cifradas y estado de conexión
@summary     ConnectorAccount — una fila por cuenta de plataforma por usuario
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class ConnectorAccount(Base):
    __tablename__ = "connector_accounts"

    id:             Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id:        Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    platform:       Mapped[str]       = mapped_column(String(50),  nullable=False)
    account_label:  Mapped[str]       = mapped_column(String(200), nullable=False)
    account_id:     Mapped[str]       = mapped_column(String(200), nullable=False)
    api_key_enc:    Mapped[str]       = mapped_column(Text, nullable=False)     # AES-256-GCM
    api_secret_enc: Mapped[str]       = mapped_column(Text, nullable=False)     # AES-256-GCM
    api_passphrase_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # AES-256-GCM (Polymarket)
    is_testnet:     Mapped[bool]      = mapped_column(Boolean, default=False)
    is_active:      Mapped[bool]      = mapped_column(Boolean, default=True)
    status:         Mapped[str]       = mapped_column(String(20), default="disconnected")
    error_msg:      Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at:     Mapped[datetime]  = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at:     Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())
