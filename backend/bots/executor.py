"""
@date        2026-06-29
@area        bot
@reason      Orquestar el ciclo de vida de cada bot: tick loop, safety limits, paper/real trading
@summary     BotExecutor singleton — start/pause/resume/stop + _tick completo
             Flujo tick: load bot+strategies → run strategies ∥ → aggregate → safety → order → Trade
@author      DataAxis
"""
import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Optional

import aiohttp
from sqlalchemy import select

from ..connectors import registry
from ..connectors.base import OrderResult
from ..db import AsyncSessionLocal
from ..models.bot import Bot, BotStrategy
from ..models.strategy import StrategyRecord
from ..models.trade import Trade
from ..strategies.engine.aggregator import StrategyAggregator
from ..strategies.engine.runner import StrategyRunner
from .safety import SafetyGuard

logger = logging.getLogger(__name__)


class BotFatalError(Exception):
    """Error que detiene permanentemente el bot (estado → 'error')."""


@dataclass
class TickResult:
    action:   str             # "LONG" | "SHORT" | "YES" | "NO" | "NONE"
    reason:   str
    trade_id: Optional[str] = None


class BotExecutor:
    """
    Singleton que gestiona todos los bots activos en runtime.
    Cada bot corre en su propio asyncio.Task con un loop:
      while not stop:
        if not paused: await _tick()
        await stop.wait(timeout=interval)   ← responsivo a stop inmediato
    """

    def __init__(self):
        self._tasks:        dict[str, asyncio.Task]  = {}
        self._stop_events:  dict[str, asyncio.Event] = {}
        self._pause_events: dict[str, asyncio.Event] = {}

    # ── API pública ───────────────────────────────────────────────────────────

    async def start(self, bot_id: str) -> None:
        """Arranca el loop del bot. Idempotente si ya está corriendo."""
        if self.is_running(bot_id):
            return

        async with AsyncSessionLocal() as db:
            bot = await db.get(Bot, uuid.UUID(bot_id))
            if not bot:
                raise BotFatalError(f"Bot {bot_id} no encontrado en la BD")

        # Confirmar el estado en BD antes de programar el loop: si la tarea
        # arrancara primero, su primer tick podría leer el "stopped" viejo
        # (aún no commiteado) y abortarse solo como si fuera un error fatal.
        await self._set_status(bot_id, "active")

        stop   = asyncio.Event()
        paused = asyncio.Event()
        self._stop_events[bot_id]  = stop
        self._pause_events[bot_id] = paused

        task = asyncio.create_task(
            self._run_loop(bot_id, stop, paused),
            name=f"bot-{bot_id[:8]}",
        )
        self._tasks[bot_id] = task
        task.add_done_callback(lambda _: self._cleanup(bot_id))

        logger.info("bot=%s started", bot_id[:8])

    async def pause(self, bot_id: str) -> None:
        self._require_running(bot_id)
        self._pause_events[bot_id].set()
        await self._set_status(bot_id, "paused")

    async def resume(self, bot_id: str) -> None:
        self._require_running(bot_id)
        self._pause_events[bot_id].clear()
        await self._set_status(bot_id, "active")

    async def stop(self, bot_id: str) -> None:
        stop = self._stop_events.get(bot_id)
        if stop:
            stop.set()
        task = self._tasks.get(bot_id)
        if task:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=5.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        await self._set_status(bot_id, "stopped")

    async def run_once(self, bot_id: str) -> TickResult:
        """Ejecuta un solo tick sin iniciar el loop. Útil para tests y debug."""
        async with aiohttp.ClientSession() as session:
            return await self._tick(bot_id, session)

    def is_running(self, bot_id: str) -> bool:
        task = self._tasks.get(bot_id)
        return task is not None and not task.done()

    def list_running(self) -> list[str]:
        return [bid for bid, task in self._tasks.items() if not task.done()]

    # ── Loop interno ──────────────────────────────────────────────────────────

    async def _run_loop(
        self,
        bot_id: str,
        stop:   asyncio.Event,
        paused: asyncio.Event,
    ) -> None:
        async with aiohttp.ClientSession() as http_session:
            while not stop.is_set():
                if not paused.is_set():
                    try:
                        result = await self._tick(bot_id, http_session)
                        logger.info(
                            "bot=%s tick action=%s trade=%s reason=%s",
                            bot_id[:8], result.action, result.trade_id, result.reason,
                        )
                    except BotFatalError as exc:
                        logger.error("bot=%s fatal: %s", bot_id[:8], exc)
                        await self._set_status(bot_id, "error", str(exc))
                        return
                    except Exception as exc:
                        logger.warning("bot=%s tick non-fatal: %s", bot_id[:8], exc)

                interval = await self._get_interval(bot_id)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=interval)
                    break       # stop fue señalizado
                except asyncio.TimeoutError:
                    pass        # tick normal, continuar

    # ── Tick ──────────────────────────────────────────────────────────────────

    async def _tick(self, bot_id: str, http_session: aiohttp.ClientSession) -> TickResult:
        # 1. Cargar bot y estrategias activas -----------------------------------
        async with AsyncSessionLocal() as db:
            bot = await db.get(Bot, uuid.UUID(bot_id))
            if not bot:
                raise BotFatalError(f"Bot {bot_id} eliminado de la BD")
            if bot.status in ("stopped", "error"):
                raise BotFatalError(
                    f"Bot {bot_id} en estado '{bot.status}', deteniendo loop"
                )

            rows = (await db.execute(
                select(BotStrategy, StrategyRecord)
                .join(StrategyRecord, BotStrategy.strategy_id == StrategyRecord.id)
                .where(BotStrategy.bot_id == bot.id)
                .where(BotStrategy.is_active == True)
                .where(StrategyRecord.is_active == True)
            )).all()

            can_trade, safety_reason = await SafetyGuard.check(bot, db)

            # Capturar valores que necesitamos fuera del contexto de la sesión
            bot_platform         = bot.platform
            bot_symbol           = bot.symbol
            bot_mode             = bot.mode
            bot_aggregation_mode = bot.aggregation_mode
            bot_threshold        = bot.weighted_threshold
            bot_quantity         = bot.quantity
            bot_connector_id     = bot.connector_account_id

        if not rows:
            return TickResult("NONE", "Sin estrategias activas asignadas al bot")

        # 2. Ejecutar estrategias en paralelo ----------------------------------
        strategy_tasks = [
            StrategyRunner.run(sr.filepath, sr.entry_function, http_session)
            for _, sr in rows
        ]
        results = await asyncio.gather(*strategy_tasks, return_exceptions=True)

        all_signals: list[dict] = []
        for i, res in enumerate(results):
            if isinstance(res, Exception):
                logger.warning(
                    "bot=%s strategy='%s' error: %s",
                    bot_id[:8], rows[i][1].name, res,
                )
            else:
                all_signals.extend(res)

        if not all_signals:
            return TickResult("NONE", "Todas las estrategias fallaron o retornaron vacío")

        # 3. Agregar señales ---------------------------------------------------
        aggregated = StrategyAggregator.aggregate(
            signals   = all_signals,
            mode      = bot_aggregation_mode,
            threshold = bot_threshold,
        )

        if aggregated.action == "NONE":
            return TickResult("NONE", aggregated.reason)

        # 4. Safety limits -----------------------------------------------------
        if not can_trade:
            return TickResult("NONE", f"[safety] {safety_reason}")

        # 5. Resolver conector -------------------------------------------------
        connector = (
            registry.get(str(bot_connector_id)) if bot_connector_id
            else registry.get_by_platform(bot_platform)
        )
        if connector is None:
            raise BotFatalError(
                f"No hay conector activo para plataforma '{bot_platform}'. "
                "Conecta una cuenta antes de iniciar el bot."
            )

        # 6. Side y quantity ---------------------------------------------------
        side = "BUY" if aggregated.action in ("LONG", "YES") else "SELL"

        # 7. Ejecutar o simular -----------------------------------------------
        if bot_mode == "REAL":
            order = await connector.place_order(
                symbol   = bot_symbol,
                side     = side,
                quantity = bot_quantity,
            )
        else:
            # Paper trade: precio de mercado sin ejecutar orden real
            ohlcvs       = await connector.fetch_data(bot_symbol, "1m", 1)
            market_price = ohlcvs[-1].close if ohlcvs else 0.0
            order = OrderResult(
                order_id  = f"sim_{uuid.uuid4().hex[:8]}",
                symbol    = bot_symbol,
                side      = side,
                quantity  = bot_quantity,
                price     = market_price,
                status    = "FILLED",
                timestamp = int(time.time() * 1000),
            )

        # 8. Persistir Trade --------------------------------------------------
        async with AsyncSessionLocal() as db:
            trade = Trade(
                bot_id       = uuid.UUID(bot_id),
                symbol       = order.symbol,
                side         = order.side,
                quantity     = order.quantity,
                price        = order.price,
                order_id     = order.order_id,
                order_type   = "MARKET",
                mode         = bot_mode,
                signals_json = {
                    "action":  aggregated.action,
                    "score":   aggregated.score,
                    "reason":  aggregated.reason,
                    "signals": aggregated.signals,
                },
            )
            db.add(trade)
            await db.commit()
            trade_id = str(trade.id)

        return TickResult(aggregated.action, aggregated.reason, trade_id)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _require_running(self, bot_id: str) -> None:
        if not self.is_running(bot_id):
            raise RuntimeError(f"Bot {bot_id} no está activo")

    def _cleanup(self, bot_id: str) -> None:
        self._tasks.pop(bot_id, None)
        self._stop_events.pop(bot_id, None)
        self._pause_events.pop(bot_id, None)

    async def _get_interval(self, bot_id: str) -> int:
        async with AsyncSessionLocal() as db:
            bot = await db.get(Bot, uuid.UUID(bot_id))
            return bot.tick_interval_sec if bot else 60

    async def _set_status(
        self,
        bot_id:    str,
        status:    str,
        error_msg: Optional[str] = None,
    ) -> None:
        async with AsyncSessionLocal() as db:
            bot = await db.get(Bot, uuid.UUID(bot_id))
            if bot:
                bot.status    = status
                bot.error_msg = error_msg
                await db.commit()


# Singleton compartido por toda la app
executor = BotExecutor()
