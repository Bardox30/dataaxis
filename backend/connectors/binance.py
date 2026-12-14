"""
@date        2026-06-28
@area        connector
@reason      Implementa BaseConnector para Binance Futures (fapi.binance.com)
@summary     REST HTTP firmado con HMAC-SHA256 + WebSocket kline stream; rate-limiter 40 req/s
@author      DataAxis
"""
import asyncio
import hashlib
import hmac
import time
from typing import Awaitable, Callable, Optional
from urllib.parse import urlencode

import aiohttp

from .base import Balance, BaseConnector, ConnectorStatus, OHLCV, OrderResult
from ..utils.rate_limiter import RateLimiter

BASE_REST = "https://fapi.binance.com"
BASE_WS   = "wss://fstream.binance.com"

TESTNET_REST = "https://demo-fapi.binance.com"
TESTNET_WS   = "wss://demo-fstream.binance.com"


class BinanceConnector(BaseConnector):
    """
    Binance Futures (USDⓈ-M).
    Soporta múltiples instancias simultáneas (multi-account);
    cada instancia mantiene su propia sesión HTTP y sus suscripciones WS.
    """

    platform = "binance"

    def __init__(
        self,
        account_id:   str,
        api_key:      str,
        api_secret:   str,
        testnet:      bool = False,
        rate_limiter: Optional[RateLimiter] = None,
    ):
        super().__init__(account_id, api_key, api_secret)
        # Binance Futures: 2400 weight/min ≈ 40/s conservador
        self._rl        = rate_limiter or RateLimiter(capacity=40, refill_rate=40)
        self._session:   Optional[aiohttp.ClientSession] = None
        self._ws_tasks:  dict[str, asyncio.Task] = {}   # symbol → Task
        self._base_rest = TESTNET_REST if testnet else BASE_REST
        self._base_ws   = TESTNET_WS if testnet else BASE_WS

    # ── Firma HMAC-SHA256 ─────────────────────────────────────────────────────

    def _sign(self, params: dict) -> dict:
        params["timestamp"] = int(time.time() * 1000)
        query_string = urlencode(params)
        signature = hmac.new(
            self._api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        params["signature"] = signature
        return params

    def _headers(self) -> dict:
        return {"X-MBX-APIKEY": self._api_key}

    # ── HTTP helpers ──────────────────────────────────────────────────────────

    async def _get(
        self,
        path:   str,
        params: Optional[dict] = None,
        signed: bool = False,
        weight: float = 1.0,
    ) -> dict | list:
        await self._rl.acquire(weight)
        if signed:
            params = self._sign(params or {})
        async with self._session.get(
            f"{self._base_rest}{path}", params=params, headers=self._headers()
        ) as r:
            r.raise_for_status()
            return await r.json()

    async def _post(self, path: str, params: dict, weight: float = 1.0) -> dict:
        await self._rl.acquire(weight)
        signed_params = self._sign(params)
        async with self._session.post(
            f"{self._base_rest}{path}", params=signed_params, headers=self._headers()
        ) as r:
            r.raise_for_status()
            return await r.json()

    async def _delete(self, path: str, params: dict, weight: float = 1.0) -> dict:
        await self._rl.acquire(weight)
        signed_params = self._sign(params)
        async with self._session.delete(
            f"{self._base_rest}{path}", params=signed_params, headers=self._headers()
        ) as r:
            r.raise_for_status()
            return await r.json()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        self._session = aiohttp.ClientSession()
        try:
            await self._get("/fapi/v2/account", signed=True, weight=5)
            self._status    = ConnectorStatus.CONNECTED
            self._error_msg = None
        except Exception as exc:
            self._status    = ConnectorStatus.ERROR
            self._error_msg = str(exc)
            await self._session.close()
            self._session = None
            raise

    async def disconnect(self) -> None:
        for task in self._ws_tasks.values():
            task.cancel()
        await asyncio.gather(*self._ws_tasks.values(), return_exceptions=True)
        self._ws_tasks.clear()
        if self._session:
            await self._session.close()
            self._session = None
        self._status = ConnectorStatus.DISCONNECTED

    # ── Datos de mercado ──────────────────────────────────────────────────────

    async def fetch_data(
        self,
        symbol:   str,
        interval: str,
        limit:    int = 100,
        from_ts:  Optional[int] = None,
        to_ts:    Optional[int] = None,
    ) -> list[OHLCV]:
        params: dict = {"symbol": symbol, "interval": interval, "limit": limit}
        if from_ts is not None:
            params["startTime"] = from_ts
        if to_ts is not None:
            params["endTime"] = to_ts
        raw = await self._get("/fapi/v1/klines", params=params)
        return [
            OHLCV(
                timestamp = int(k[0]),
                open      = float(k[1]),
                high      = float(k[2]),
                low       = float(k[3]),
                close     = float(k[4]),
                volume    = float(k[5]),
            )
            for k in raw
        ]

    # ── Órdenes ───────────────────────────────────────────────────────────────

    async def place_order(
        self,
        symbol:     str,
        side:       str,
        quantity:   float,
        order_type: str = "MARKET",
        price:      Optional[float] = None,
    ) -> OrderResult:
        params: dict = {
            "symbol":   symbol,
            "side":     side,
            "type":     order_type,
            "quantity": quantity,
        }
        if order_type == "LIMIT":
            if price is None:
                raise ValueError("price es obligatorio para órdenes LIMIT")
            params["price"]       = price
            params["timeInForce"] = "GTC"

        data = await self._post("/fapi/v1/order", params)
        return OrderResult(
            order_id  = str(data["orderId"]),
            symbol    = data["symbol"],
            side      = data["side"],
            quantity  = float(data["origQty"]),
            price     = float(data.get("avgPrice") or data.get("price") or 0),
            status    = data["status"],
            timestamp = int(data["updateTime"]),
        )

    async def cancel_order(self, symbol: str, order_id: str) -> bool:
        try:
            await self._delete("/fapi/v1/order", {"symbol": symbol, "orderId": order_id})
            return True
        except aiohttp.ClientResponseError:
            return False

    # ── Cuenta ────────────────────────────────────────────────────────────────

    async def get_balance(self) -> list[Balance]:
        data = await self._get("/fapi/v2/balance", signed=True)
        return [
            Balance(
                asset  = b["asset"],
                free   = float(b["availableBalance"]),
                locked = float(b["balance"]) - float(b["availableBalance"]),
            )
            for b in data
            if float(b["balance"]) > 0
        ]

    # ── WebSocket streaming ───────────────────────────────────────────────────

    async def subscribe(
        self,
        symbol:   str,
        callback: Callable[[OHLCV], Awaitable[None]],
    ) -> None:
        if symbol in self._ws_tasks:
            return

        url = f"{self._base_ws}/ws/{symbol.lower()}@kline_1m"

        async def _listen() -> None:
            async with aiohttp.ClientSession() as ws_sess:
                async with ws_sess.ws_connect(url) as ws:
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        data = msg.json()
                        k    = data.get("k", {})
                        if k.get("x"):   # vela cerrada
                            await callback(OHLCV(
                                timestamp = int(k["t"]),
                                open      = float(k["o"]),
                                high      = float(k["h"]),
                                low       = float(k["l"]),
                                close     = float(k["c"]),
                                volume    = float(k["v"]),
                            ))

        self._ws_tasks[symbol] = asyncio.create_task(_listen())

    async def unsubscribe(self, symbol: str) -> None:
        task = self._ws_tasks.pop(symbol, None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
