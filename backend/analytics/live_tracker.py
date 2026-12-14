"""
@date        2026-07-05
@area        analytics
@reason      El gráfico en vivo de la ronda activa solo mostraba movimiento desde que Joel
             abría el panel — Polymarket ya tiene el historial completo de la ronda desde
             que arranca. Esto la registra en memoria en segundo plano, corra o no la página.
@summary     LiveRoundTracker — task de fondo que sondea Binance por asset (los 4 en paralelo,
             sin espera artificial entre pedidos) y guarda los puntos de la ronda activa;
             se reinicia solo cuando cambia el slug (ronda nueva)
@author      DataAxis

Nota sobre granularidad: se probó usar el WebSocket de trades de Binance (@aggTrade, empuja
cada trade real) para máxima densidad, pero no llegaba ningún mensaje en este entorno
(la conexión abre, pero no fluye data — probablemente un filtro de red de la sandbox).
En vez de dejar algo sin verificar que funcione, se usa REST (que sí se confirmó que
funciona) pero pidiendo los 4 assets en paralelo con `asyncio.gather` y casi sin espera
entre ciclos — medido en la práctica: ~7 ciclos/5s en este entorno (vs. 2s/ciclo antes),
y en la red real de Joel debería ser más rápido todavía (el cuello de botella acá es
la latencia de red de la sandbox, no un límite de Binance).
"""
import asyncio
import logging
import time
from typing import Optional

import aiohttp

from . import live_price as live_price_mod
from . import updown as updown_mod

logger = logging.getLogger(__name__)

_ASSET_TO_BINANCE_SYMBOL = {
    "btc": "BTCUSDT", "eth": "ETHUSDT", "xrp": "XRPUSDT", "doge": "DOGEUSDT",
}

POLL_INTERVAL_SEC = 0.3   # espera entre ciclos — los 4 pedidos del ciclo van en paralelo, no en serie
MAX_POINTS = 1500         # con más densidad, una ronda de 5 min puede tener varios cientos de puntos


class LiveRoundTracker:
    def __init__(self) -> None:
        self._history:      dict[str, list[dict]] = {}   # asset -> [{"time": ts_sec, "value": price}, ...]
        self._current_slug: dict[str, str]         = {}   # asset -> slug de la ronda que se está trackeando
        self._task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    def get_history(self, asset: str) -> list[dict]:
        return list(self._history.get(asset.lower(), []))

    async def _run(self) -> None:
        async with aiohttp.ClientSession() as session:
            while True:
                await asyncio.gather(*[
                    self._poll_one_safe(session, asset, symbol)
                    for asset, symbol in _ASSET_TO_BINANCE_SYMBOL.items()
                ])
                await asyncio.sleep(POLL_INTERVAL_SEC)

    async def _poll_one_safe(self, session: aiohttp.ClientSession, asset: str, symbol: str) -> None:
        try:
            await self._poll_one(session, asset, symbol)
        except Exception as exc:
            logger.warning("LiveRoundTracker: error en %s: %s", asset, exc)

    async def _poll_one(self, session: aiohttp.ClientSession, asset: str, symbol: str) -> None:
        slug  = updown_mod.current_round_slug(asset)
        price = await live_price_mod.get_latest_price(session, symbol)
        if price is None:
            return

        if self._current_slug.get(asset) != slug:
            self._current_slug[asset] = slug
            self._history[asset] = []

        points = self._history[asset]
        now_sec = int(time.time())

        # El eje de tiempo del gráfico es en segundos enteros — no acepta dos puntos con el
        # mismo timestamp. Si ya hay un punto para este segundo, se actualiza (último valor
        # gana) en vez de agregar uno nuevo con tiempo duplicado.
        if points and points[-1]["time"] == now_sec:
            points[-1]["value"] = price
        else:
            points.append({"time": now_sec, "value": price})
            if len(points) > MAX_POINTS:
                del points[: len(points) - MAX_POINTS]


tracker = LiveRoundTracker()
