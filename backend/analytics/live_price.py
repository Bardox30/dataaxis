"""
@date        2026-07-05
@area        analytics
@reason      Panel de Observabilidad — precio en vivo de Binance para seguir la ronda UP/DOWN activa,
             igual que el gráfico que muestra Polymarket en su propia página de cada ronda
@summary     Endpoints públicos de fapi.binance.com (sin auth, no dependen del conector conectado)
@author      DataAxis
"""
from typing import Optional

import aiohttp

FAPI = "https://fapi.binance.com"


async def get_latest_price(session: aiohttp.ClientSession, symbol: str) -> Optional[float]:
    """Último precio de trade — se actualiza en vivo (probado: cambia entre llamadas de ~2s)."""
    async with session.get(f"{FAPI}/fapi/v1/ticker/price", params={"symbol": symbol}) as r:
        if r.status != 200:
            return None
        data = await r.json()
        return float(data["price"])


async def get_price_at(session: aiohttp.ClientSession, symbol: str, at_ms: int) -> Optional[float]:
    """Precio de apertura de la vela de 1m que contiene el instante `at_ms` (aprox. al precio en ese momento)."""
    async with session.get(f"{FAPI}/fapi/v1/klines", params={
        "symbol": symbol, "interval": "1m", "startTime": at_ms, "limit": 1,
    }) as r:
        if r.status != 200:
            return None
        data = await r.json()
        if not data:
            return None
        return float(data[0][1])  # [1] = open
