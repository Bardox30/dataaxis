"""
@date        2026-06-29
@area        api
@reason      Punto de entrada de la aplicación FastAPI
@summary     App + CORS + routers v1 + lifespan: reanudar bots activos al iniciar
@author      DataAxis
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from .config import settings
from .api.v1 import auth, connectors, strategies, bots, backtesting, observability

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup: reanudar todos los bots que estaban activos antes del último apagado
    from .bots.executor import executor
    from .db import AsyncSessionLocal
    from .models.bot import Bot

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Bot).where(Bot.status == "active"))
        active_bots = result.scalars().all()

    for bot in active_bots:
        try:
            await executor.start(str(bot.id))
            logger.info("bot=%s reanudado al iniciar la app", str(bot.id)[:8])
        except Exception as exc:
            logger.warning("bot=%s no se pudo reanudar: %s", str(bot.id)[:8], exc)

    # rastreador en vivo de las rondas Up/Down — corre siempre, no solo con la página abierta
    from .analytics.live_tracker import tracker as live_round_tracker
    live_round_tracker.start()

    yield

    # shutdown: detener bots y cerrar conectores
    for bot_id in list(executor.list_running()):
        await executor.stop(bot_id)

    from .connectors.registry import _instances
    for connector in list(_instances.values()):
        await connector.disconnect()

    await live_round_tracker.stop()


app = FastAPI(
    title       = settings.app_name,
    version     = "0.1.0",
    description = "Sistema de trading y predicción de mercados — Phase 1",
    lifespan    = lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins     = ["*"],
    allow_credentials = False,   # True requiere orígenes explícitos — activar con JWT
    allow_methods     = ["*"],
    allow_headers     = ["*"],
)

app.include_router(auth.router,        prefix="/api/v1/auth",        tags=["auth"])
app.include_router(connectors.router,  prefix="/api/v1/connectors",  tags=["connectors"])
app.include_router(strategies.router,  prefix="/api/v1/strategies",   tags=["strategies"])
app.include_router(bots.router,        prefix="/api/v1/bots",         tags=["bots"])
app.include_router(backtesting.router, prefix="/api/v1/backtesting",  tags=["backtesting"])
app.include_router(observability.router, prefix="/api/v1/observability", tags=["observability"])


@app.get("/health", tags=["system"])
async def health():
    return {"status": "ok", "version": "0.1.0"}
