"""
@date        2026-07-05
@area        connector
@reason      Implementa BaseConnector para Polymarket (CLOB API — mercados de predicción sobre Polygon)
@summary     Lectura de mercados/precios pública (sin credenciales) + trading real vía py-clob-client (EIP-712)
@author      DataAxis
"""
import asyncio
import time
from typing import Awaitable, Callable, Optional

import aiohttp
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds, AssetType, BalanceAllowanceParams, OrderArgs

from ..config import settings
from .base import Balance, BaseConnector, ConnectorStatus, OHLCV, OrderResult

CLOB_API = "https://clob.polymarket.com"
CLOB_WS  = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
CHAIN_ID = 137  # Polygon


class PolymarketConnector(BaseConnector):
    """
    Polymarket (mercados de predicción, CLOB sobre Polygon).

    Lectura de mercados/precios: pública, no requiere credenciales.
    Trading real: requiere API keys L2 (api_key/secret/passphrase, derivadas de la wallet
    con scripts/derive_polymarket_creds.py) + la clave privada de la wallet, tomada de la
    variable de entorno POLYMARKET_PRIVATE_KEY — nunca se guarda en base de datos.
    """

    platform = "polymarket"

    def __init__(
        self,
        account_id:     str,             # wallet address (0x...)
        api_key:        str,
        api_secret:     str,
        api_passphrase: Optional[str] = None,
        private_key:    Optional[str] = None,
        signature_type: int = 0,          # 0 = EOA (wallet directa)
    ):
        super().__init__(account_id, api_key, api_secret)
        self._passphrase    = api_passphrase
        self._private_key   = private_key or settings.polymarket_private_key or None
        self._signature_type = signature_type
        self._http:   Optional[aiohttp.ClientSession] = None
        self._client: Optional[ClobClient] = None
        self._ws_tasks: dict[str, asyncio.Task] = {}   # token_id → Task

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        self._http = aiohttp.ClientSession()
        try:
            if self._private_key and self._passphrase:
                creds = ApiCreds(
                    api_key        = self._api_key,
                    api_secret     = self._api_secret,
                    api_passphrase = self._passphrase,
                )
                self._client = ClobClient(
                    CLOB_API, chain_id=CHAIN_ID, key=self._private_key,
                    creds=creds, funder=self.account_id, signature_type=self._signature_type,
                )
                await asyncio.to_thread(self._client.get_api_keys)
            else:
                # Sin credenciales de trading: solo lectura — verificar que la API pública responde
                async with self._http.get(f"{CLOB_API}/") as r:
                    r.raise_for_status()
            self._status    = ConnectorStatus.CONNECTED
            self._error_msg = None
        except Exception as exc:
            self._status    = ConnectorStatus.ERROR
            self._error_msg = str(exc)
            await self._http.close()
            self._http = None
            raise

    async def disconnect(self) -> None:
        for task in self._ws_tasks.values():
            task.cancel()
        await asyncio.gather(*self._ws_tasks.values(), return_exceptions=True)
        self._ws_tasks.clear()
        if self._http:
            await self._http.close()
            self._http = None
        self._client = None
        self._status = ConnectorStatus.DISCONNECTED

    # ── Datos de mercado (público, sin auth) ────────────────────────────────────

    async def fetch_data(
        self,
        symbol:   str,             # token_id del outcome (CLOB token id)
        interval: str,             # se traduce a "fidelity" (minutos por punto)
        limit:    int = 100,
        from_ts:  Optional[int] = None,
        to_ts:    Optional[int] = None,
    ) -> list[OHLCV]:
        params: dict = {"market": symbol, "fidelity": _fidelity_minutes(interval)}
        if from_ts is not None or to_ts is not None:
            if from_ts is not None:
                params["startTs"] = from_ts // 1000
            if to_ts is not None:
                params["endTs"] = to_ts // 1000
        else:
            # Polymarket exige "interval" o startTs/endTs — sin rango explícito, traer todo
            params["interval"] = "max"

        async with self._http.get(f"{CLOB_API}/prices-history", params=params) as r:
            r.raise_for_status()
            data = await r.json()

        points = data.get("history", [])
        if limit:
            points = points[-limit:]

        # prices-history da solo precio puntual (sin O/H/L/C real ni volumen)
        return [
            OHLCV(
                timestamp = int(p["t"]) * 1000,
                open      = float(p["p"]),
                high      = float(p["p"]),
                low       = float(p["p"]),
                close     = float(p["p"]),
                volume    = 0.0,
            )
            for p in points
        ]

    # ── Órdenes (requieren credenciales de trading) ─────────────────────────────

    async def place_order(
        self,
        symbol:     str,            # token_id
        side:       str,            # "BUY" | "SELL"
        quantity:   float,          # shares
        order_type: str = "MARKET",
        price:      Optional[float] = None,
    ) -> OrderResult:
        if not self._client:
            raise RuntimeError("Conector sin credenciales de trading (modo solo lectura)")
        if price is None:
            price = await self._midpoint(symbol)

        order_args = OrderArgs(token_id=symbol, price=price, size=quantity, side=side)
        resp = await asyncio.to_thread(self._client.create_and_post_order, order_args)
        return OrderResult(
            order_id  = str(resp.get("orderID", "")),
            symbol    = symbol,
            side      = side,
            quantity  = quantity,
            price     = price,
            status    = str(resp.get("status", "UNKNOWN")),
            timestamp = int(time.time() * 1000),
        )

    async def cancel_order(self, symbol: str, order_id: str) -> bool:
        if not self._client:
            raise RuntimeError("Conector sin credenciales de trading (modo solo lectura)")
        resp = await asyncio.to_thread(self._client.cancel, order_id)
        return bool(resp)

    # ── Cuenta ────────────────────────────────────────────────────────────────

    async def get_balance(self) -> list[Balance]:
        if not self._client:
            raise RuntimeError("Conector sin credenciales de trading (modo solo lectura)")
        result = await asyncio.to_thread(
            self._client.get_balance_allowance,
            BalanceAllowanceParams(asset_type=AssetType.COLLATERAL),
        )
        balance_usdc = float(result.get("balance", 0)) / 1_000_000  # USDC = 6 decimales
        return [Balance(asset="USDC", free=balance_usdc, locked=0.0)]

    # ── WebSocket streaming (canal "market", público — sin auth) ────────────────

    async def subscribe(
        self,
        symbol:   str,                                   # token_id del outcome
        callback: Callable[[OHLCV], Awaitable[None]],
    ) -> None:
        if symbol in self._ws_tasks:
            return
        self._ws_tasks[symbol] = asyncio.create_task(self._listen(symbol, callback))

    async def unsubscribe(self, symbol: str) -> None:
        task = self._ws_tasks.pop(symbol, None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _listen(
        self,
        symbol:   str,
        callback: Callable[[OHLCV], Awaitable[None]],
    ) -> None:
        # heartbeat=10 → aiohttp manda un ping de protocolo WS cada 10s (lo que pide Polymarket)
        async with aiohttp.ClientSession() as ws_sess:
            async with ws_sess.ws_connect(CLOB_WS, heartbeat=10) as ws:
                await ws.send_json({
                    "assets_ids": [symbol], "type": "market", "custom_feature_enabled": True,
                })
                async for msg in ws:
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        continue
                    data = msg.json()
                    events = data if isinstance(data, list) else [data]
                    for ev in events:
                        if ev.get("event_type") != "last_trade_price":
                            continue
                        if ev.get("asset_id") != symbol:
                            continue
                        price = float(ev["price"])
                        await callback(OHLCV(
                            timestamp = int(ev["timestamp"]),
                            open      = price,
                            high      = price,
                            low       = price,
                            close     = price,
                            volume    = float(ev.get("size", 0)),
                        ))

    # ── Helpers internos ──────────────────────────────────────────────────────

    async def _midpoint(self, token_id: str) -> float:
        async with self._http.get(f"{CLOB_API}/midpoint", params={"token_id": token_id}) as r:
            r.raise_for_status()
            data = await r.json()
        return float(data["mid"])


def _fidelity_minutes(interval: str) -> int:
    return {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}.get(interval, 60)
