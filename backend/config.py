"""
@date        2026-06-28
@area        api
@reason      Centralizar toda la configuración de la app en un único objeto
@summary     Settings con pydantic-settings; cargado desde .env
@author      DataAxis
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App
    app_name:  str  = "DataAxis"
    debug:     bool = False
    secret_key: str = "change-me-in-production"   # usado para JWT + AES-256

    # Base de datos
    database_url: str = "postgresql+asyncpg://dataaxis:dataaxis@localhost:5432/dataaxis"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # JWT
    jwt_algorithm:  str = "HS256"
    jwt_expire_min: int = 1440          # 24 h

    # Strategy sandbox
    sandbox_timeout_sec: int = 10
    strategy_upload_dir: str = "backend/strategies/uploads"

    # Polymarket — clave privada de wallet, nunca va a la base de datos
    polymarket_private_key: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
