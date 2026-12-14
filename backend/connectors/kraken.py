"""
@date        2026-06-28
@area        connector
@reason      Stub Phase 2 — Kraken crypto spot
@summary     Clase declarada; implementación completa en Phase 2
@author      DataAxis
"""
from typing import Awaitable, Callable, Optional

from .base import Balance, BaseConnector, ConnectorStatus, OHLCV, OrderResult


class KrakenConnector(BaseConnector):
    """Phase 2. Kraken REST API v2 + WebSocket v2."""

    platform = "kraken"

    async def connect(self) -> None:
        raise NotImplementedError("Kraken connector — Phase 2")

    async def disconnect(self) -> None:
        self._status = ConnectorStatus.DISCONNECTED

    async def fetch_data(self, symbol: str, interval: str, limit: int = 100, from_ts=None, to_ts=None) -> list[OHLCV]:
        raise NotImplementedError

    async def place_order(self, symbol, side, quantity, order_type="MARKET", price=None) -> OrderResult:
        raise NotImplementedError

    async def cancel_order(self, symbol: str, order_id: str) -> bool:
        raise NotImplementedError

    async def get_balance(self) -> list[Balance]:
        raise NotImplementedError

    async def subscribe(self, symbol: str, callback: Callable[[OHLCV], Awaitable[None]]) -> None:
        raise NotImplementedError

    async def unsubscribe(self, symbol: str) -> None:
        raise NotImplementedError
