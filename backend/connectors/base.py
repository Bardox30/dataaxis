"""
@date        2026-06-28
@area        connector
@reason      Define la interfaz común que todos los conectores de plataforma deben implementar
@summary     ABC BaseConnector + dataclasses OHLCV, OrderResult, Balance, ConnectorInfo
@author      DataAxis
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Awaitable, Callable, Optional


class ConnectorStatus(str, Enum):
    CONNECTED    = "connected"
    DISCONNECTED = "disconnected"
    ERROR        = "error"


@dataclass
class OHLCV:
    timestamp: int    # Unix ms, apertura de la vela
    open:      float
    high:      float
    low:       float
    close:     float
    volume:    float


@dataclass
class OrderResult:
    order_id:  str
    symbol:    str
    side:      str    # "BUY" | "SELL"
    quantity:  float
    price:     float  # precio promedio de ejecución
    status:    str    # "NEW" | "FILLED" | "PARTIALLY_FILLED" | "CANCELED"
    timestamp: int    # Unix ms


@dataclass
class Balance:
    asset:  str
    free:   float
    locked: float

    @property
    def total(self) -> float:
        return self.free + self.locked


@dataclass
class ConnectorInfo:
    platform:   str
    account_id: str
    status:     ConnectorStatus
    error_msg:  Optional[str] = None


class BaseConnector(ABC):
    """
    Interfaz que cada conector de plataforma debe implementar.

    Para agregar una nueva plataforma:
      1. Crear /connectors/<platform>.py
      2. Subclasear BaseConnector
      3. Implementar todos los métodos abstractos
      4. Registrar la clase en connectors/registry.py
    """

    platform: str  # debe declararse a nivel de clase en cada subclase

    def __init__(self, account_id: str, api_key: str, api_secret: str):
        self.account_id  = account_id
        self._api_key    = api_key
        self._api_secret = api_secret
        self._status: ConnectorStatus = ConnectorStatus.DISCONNECTED
        self._error_msg: Optional[str] = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    @abstractmethod
    async def connect(self) -> None:
        """Inicializa la sesión HTTP y verifica las credenciales con la plataforma."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Cierra la sesión HTTP y cancela todas las suscripciones WebSocket activas."""

    # ── Estado ────────────────────────────────────────────────────────────────

    @property
    def status(self) -> ConnectorStatus:
        return self._status

    @property
    def info(self) -> ConnectorInfo:
        return ConnectorInfo(
            platform   = self.platform,
            account_id = self.account_id,
            status     = self._status,
            error_msg  = self._error_msg,
        )

    # ── Datos de mercado ──────────────────────────────────────────────────────

    @abstractmethod
    async def fetch_data(
        self,
        symbol:   str,
        interval: str,
        limit:    int = 100,
        from_ts:  Optional[int] = None,
        to_ts:    Optional[int] = None,
    ) -> list[OHLCV]:
        """
        Retorna velas OHLCV históricas ordenadas de más antigua → más reciente.
        interval: "1m" | "5m" | "15m" | "1h" | "4h" | "1d"
        from_ts / to_ts: Unix ms (opcionales); usados por BacktestEngine para paginación.
        """

    # ── Órdenes ───────────────────────────────────────────────────────────────

    @abstractmethod
    async def place_order(
        self,
        symbol:     str,
        side:       str,             # "BUY" | "SELL"
        quantity:   float,
        order_type: str = "MARKET",  # "MARKET" | "LIMIT"
        price:      Optional[float] = None,
    ) -> OrderResult:
        """
        Coloca una orden en la plataforma.
        price solo es necesario cuando order_type="LIMIT".
        """

    @abstractmethod
    async def cancel_order(self, symbol: str, order_id: str) -> bool:
        """Cancela una orden pendiente. Retorna True si fue cancelada exitosamente."""

    # ── Cuenta ────────────────────────────────────────────────────────────────

    @abstractmethod
    async def get_balance(self) -> list[Balance]:
        """Retorna los balances disponibles en la cuenta (solo activos con saldo > 0)."""

    # ── Streaming WebSocket ───────────────────────────────────────────────────

    @abstractmethod
    async def subscribe(
        self,
        symbol:   str,
        callback: Callable[[OHLCV], Awaitable[None]],
    ) -> None:
        """
        Suscribe a actualizaciones de precio en tiempo real para symbol.
        callback es una corrutina que recibe cada OHLCV cerrado.
        """

    @abstractmethod
    async def unsubscribe(self, symbol: str) -> None:
        """Cancela la suscripción WebSocket para symbol."""

    # ── Context manager ───────────────────────────────────────────────────────

    async def __aenter__(self) -> "BaseConnector":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.disconnect()
