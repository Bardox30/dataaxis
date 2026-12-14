"""
@date        2026-06-28
@area        connector
@reason      TradingView opera solo mediante webhooks entrantes, no mediante conexión saliente
@summary     Recibe alertas Pine Script vía POST /api/v1/webhooks/tradingview; sin REST ni WS propios
@author      DataAxis
"""
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from .base import Balance, BaseConnector, ConnectorStatus, OHLCV, OrderResult


@dataclass
class TVSignal:
    strategy: str
    ticker:   str
    action:   str    # "buy" | "sell" | "close_long" | "close_short"
    price:    float
    comment:  Optional[str] = None


class TradingViewConnector(BaseConnector):
    """
    TradingView no tiene API saliente para datos ni órdenes.
    La conexión es siempre entrante: el webhook POST llega al backend
    y se parsea con parse_webhook().
    fetch_data / place_order / subscribe no aplican a esta plataforma.
    """

    platform = "tradingview"

    async def connect(self) -> None:
        self._status = ConnectorStatus.CONNECTED

    async def disconnect(self) -> None:
        self._status = ConnectorStatus.DISCONNECTED

    async def fetch_data(self, symbol: str, interval: str, limit: int = 100, from_ts=None, to_ts=None) -> list[OHLCV]:
        raise NotImplementedError("TradingView no soporta fetch_data directo")

    async def place_order(self, symbol, side, quantity, order_type="MARKET", price=None) -> OrderResult:
        raise NotImplementedError("TradingView no soporta place_order directo")

    async def cancel_order(self, symbol: str, order_id: str) -> bool:
        raise NotImplementedError

    async def get_balance(self) -> list[Balance]:
        raise NotImplementedError

    async def subscribe(self, symbol: str, callback: Callable[[OHLCV], Awaitable[None]]) -> None:
        raise NotImplementedError("TradingView usa webhooks; registrar en POST /api/v1/webhooks/tradingview")

    async def unsubscribe(self, symbol: str) -> None:
        raise NotImplementedError

    def parse_webhook(self, payload: dict) -> TVSignal:
        """Convierte el payload JSON de una alerta Pine Script a TVSignal."""
        return TVSignal(
            strategy = payload.get("strategy", "unknown"),
            ticker   = payload.get("ticker", ""),
            action   = payload.get("action", ""),
            price    = float(payload.get("price", 0)),
            comment  = payload.get("comment"),
        )
