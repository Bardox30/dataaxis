"""
@date        2026-06-28
@area        connector
@reason      Gestionar el ciclo de vida de todos los conectores activos en memoria
@summary     registry.py — mapa platform→clase y mapa account_db_id→instancia activa
@author      DataAxis
"""
from typing import Optional, Type

from .base import BaseConnector, ConnectorInfo
from .binance import BinanceConnector
from .polymarket import PolymarketConnector

# ── Plataformas soportadas ────────────────────────────────────────────────────
# Para agregar una nueva: importar la clase y añadir la entrada aquí.

_PLATFORMS: dict[str, Type[BaseConnector]] = {
    "binance":    BinanceConnector,
    "polymarket": PolymarketConnector,
    # Phase 2:
    # "kraken":     KrakenConnector,
    # "tradingview": TradingViewConnector,
}

# ── Instancias activas en runtime ─────────────────────────────────────────────
_instances: dict[str, BaseConnector] = {}   # account_db_id → conector


def supported_platforms() -> list[str]:
    return list(_PLATFORMS.keys())


def get_class(platform: str) -> Type[BaseConnector]:
    cls = _PLATFORMS.get(platform)
    if not cls:
        raise ValueError(
            f"Plataforma '{platform}' no soportada. Disponibles: {supported_platforms()}"
        )
    return cls


def get(account_db_id: str) -> Optional[BaseConnector]:
    return _instances.get(account_db_id)


async def activate(
    account_db_id: str,
    platform:      str,
    account_id:    str,
    api_key:       str,
    api_secret:    str,
    is_testnet:    bool = False,
    api_passphrase: str | None = None,
) -> BaseConnector:
    """
    Crea y conecta un conector para la cuenta indicada.
    Si ya existía una instancia activa para ese account_db_id, la desconecta primero.
    """
    if account_db_id in _instances:
        await _instances[account_db_id].disconnect()

    cls    = get_class(platform)
    kwargs = {"account_id": account_id, "api_key": api_key, "api_secret": api_secret}
    if platform == "binance":
        kwargs["testnet"] = is_testnet
    elif platform == "polymarket":
        kwargs["api_passphrase"] = api_passphrase
    connector = cls(**kwargs)
    await connector.connect()
    _instances[account_db_id] = connector
    return connector


async def deactivate(account_db_id: str) -> None:
    connector = _instances.pop(account_db_id, None)
    if connector:
        await connector.disconnect()


def get_by_platform(platform: str) -> Optional[BaseConnector]:
    """Retorna el primer conector conectado de la plataforma indicada."""
    from .base import ConnectorStatus
    for connector in _instances.values():
        if connector.platform == platform and connector.status == ConnectorStatus.CONNECTED:
            return connector
    return None


def list_all() -> list[ConnectorInfo]:
    return [c.info for c in _instances.values()]
