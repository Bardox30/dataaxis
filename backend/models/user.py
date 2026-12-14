"""
@date        2026-06-29
@area        auth
@reason      Persistir usuarios con contraseña hasheada
@summary     User — tabla de autenticación local
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class User(Base):
    __tablename__ = "users"

    id:              Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email:           Mapped[str]       = mapped_column(String(254), nullable=False, unique=True, index=True)
    hashed_password: Mapped[str]       = mapped_column(String(256), nullable=False)
    is_active:       Mapped[bool]      = mapped_column(Boolean, nullable=False, server_default="true")
    created_at:      Mapped[datetime]  = mapped_column(DateTime(timezone=True), server_default=func.now())
