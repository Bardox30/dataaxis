"""
@date        2026-06-28
@area        api
@reason      Centralizar la conexión asyncpg / SQLAlchemy 2.0 async
@summary     engine, AsyncSessionLocal y Base para todos los modelos
@author      DataAxis
"""
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import settings

engine = create_async_engine(settings.database_url, echo=settings.debug)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session
