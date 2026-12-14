"""
@date        2026-06-29
@area        bot
@reason      CRUD de bots + control de estado en tiempo real
@summary     POST/GET/DELETE /bots, start/pause/resume/stop, GET trades, GET runtime status
@author      DataAxis
"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...bots.executor import BotFatalError, executor
from ...db import get_db
from ...models.bot import Bot, BotStrategy
from ...models.trade import Trade
from ...models.user import User
from ..deps import get_current_user

router = APIRouter()


async def _get_owned_bot(bot_id: uuid.UUID, db: AsyncSession, user: User) -> Bot:
    """Carga el bot y verifica pertenencia. 404 en ambos casos (no revela existencia)."""
    bot = await db.get(Bot, bot_id)
    if not bot or bot.user_id != user.id:
        raise HTTPException(404, "Bot no encontrado")
    return bot


# ── Schemas ───────────────────────────────────────────────────────────────────

class BotCreate(BaseModel):
    name:                str
    platform:            str
    symbol:              str
    mode:                str = "SIMULATED"          # REAL | SIMULATED
    aggregation_mode:    str = "ANY"                # CONSENSUS | ANY | WEIGHTED
    weighted_threshold:  float = 65.0
    max_daily_loss:      Optional[float] = None
    max_ops_per_hour:    Optional[int]   = None
    connector_account_id: Optional[uuid.UUID] = None
    tick_interval_sec:   int   = 60
    quantity:            float = 0.001
    strategy_ids:        list[uuid.UUID] = Field(default_factory=list)


class BotResponse(BaseModel):
    id:                  uuid.UUID
    name:                str
    platform:            str
    symbol:              str
    mode:                str
    aggregation_mode:    str
    weighted_threshold:  float
    max_daily_loss:      Optional[float]
    max_ops_per_hour:    Optional[int]
    connector_account_id: Optional[uuid.UUID]
    tick_interval_sec:   int
    quantity:            float
    status:              str
    error_msg:           Optional[str]
    is_running:          bool = False

    model_config = {"from_attributes": True}


class TradeResponse(BaseModel):
    id:           uuid.UUID
    symbol:       str
    side:         str
    quantity:     float
    price:        float
    order_id:     str
    mode:         str
    signals_json: dict
    executed_at:  datetime

    model_config = {"from_attributes": True}


# ── CRUD ──────────────────────────────────────────────────────────────────────

@router.post("", response_model=BotResponse, status_code=201)
async def create_bot(
    body: BotCreate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    if body.mode not in ("REAL", "SIMULATED"):
        raise HTTPException(400, "mode debe ser REAL o SIMULATED")
    if body.aggregation_mode not in ("CONSENSUS", "ANY", "WEIGHTED"):
        raise HTTPException(400, "aggregation_mode debe ser CONSENSUS, ANY o WEIGHTED")

    bot = Bot(
        user_id              = user.id,
        name                 = body.name,
        platform             = body.platform,
        symbol               = body.symbol.upper(),
        mode                 = body.mode,
        aggregation_mode     = body.aggregation_mode,
        weighted_threshold   = body.weighted_threshold,
        max_daily_loss       = body.max_daily_loss,
        max_ops_per_hour     = body.max_ops_per_hour,
        connector_account_id = body.connector_account_id,
        tick_interval_sec    = body.tick_interval_sec,
        quantity             = body.quantity,
    )
    db.add(bot)
    await db.flush()   # genera el ID antes de insertar BotStrategy

    for strategy_id in body.strategy_ids:
        db.add(BotStrategy(bot_id=bot.id, strategy_id=strategy_id))

    await db.commit()
    await db.refresh(bot)
    return {**bot.__dict__, "is_running": False}


@router.get("", response_model=list[BotResponse])
async def list_bots(
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    result = await db.execute(select(Bot).where(Bot.user_id == user.id))
    bots   = result.scalars().all()
    return [
        {**b.__dict__, "is_running": executor.is_running(str(b.id))}
        for b in bots
    ]


@router.get("/{bot_id}", response_model=BotResponse)
async def get_bot(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    return {**bot.__dict__, "is_running": executor.is_running(str(bot_id))}


@router.delete("/{bot_id}", status_code=204)
async def delete_bot(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    if executor.is_running(str(bot_id)):
        await executor.stop(str(bot_id))
    await db.delete(bot)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409, "No se puede borrar un bot con historial de trades (registro de auditoría)."
        )


# ── Asignar/quitar estrategias ────────────────────────────────────────────────

@router.post("/{bot_id}/strategies/{strategy_id}", status_code=201)
async def add_strategy(
    bot_id:      uuid.UUID,
    strategy_id: uuid.UUID,
    db:    AsyncSession = Depends(get_db),
    user:  User         = Depends(get_current_user),
):
    await _get_owned_bot(bot_id, db, user)
    db.add(BotStrategy(bot_id=bot_id, strategy_id=strategy_id))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(404, "Estrategia no encontrada")
    return {"detail": "Estrategia asignada"}


@router.delete("/{bot_id}/strategies/{strategy_id}", status_code=204)
async def remove_strategy(
    bot_id:      uuid.UUID,
    strategy_id: uuid.UUID,
    db:    AsyncSession = Depends(get_db),
    user:  User         = Depends(get_current_user),
):
    await _get_owned_bot(bot_id, db, user)
    row = await db.get(BotStrategy, (bot_id, strategy_id))
    if row:
        await db.delete(row)
        await db.commit()


# ── Control de estado ─────────────────────────────────────────────────────────

@router.post("/{bot_id}/start")
async def start_bot(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    try:
        await executor.start(str(bot_id))
    except BotFatalError as exc:
        raise HTTPException(400, str(exc))
    await db.refresh(bot)
    return {"status": bot.status, "bot_id": str(bot_id)}


@router.post("/{bot_id}/pause")
async def pause_bot(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    try:
        await executor.pause(str(bot_id))
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))
    await db.refresh(bot)
    return {"status": bot.status, "bot_id": str(bot_id)}


@router.post("/{bot_id}/resume")
async def resume_bot(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    try:
        await executor.resume(str(bot_id))
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))
    await db.refresh(bot)
    return {"status": bot.status, "bot_id": str(bot_id)}


@router.post("/{bot_id}/stop")
async def stop_bot(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    await executor.stop(str(bot_id))
    await db.refresh(bot)
    return {"status": bot.status, "bot_id": str(bot_id)}


# ── Trades y estado runtime ───────────────────────────────────────────────────

@router.get("/{bot_id}/trades", response_model=list[TradeResponse])
async def list_trades(
    bot_id: uuid.UUID,
    limit:  int          = Query(50, ge=1, le=500),
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    await _get_owned_bot(bot_id, db, user)
    result = await db.execute(
        select(Trade)
        .where(Trade.bot_id == bot_id)
        .order_by(Trade.executed_at.desc())
        .limit(limit)
    )
    return result.scalars().all()


@router.get("/{bot_id}/status")
async def bot_status(
    bot_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    user:   User         = Depends(get_current_user),
):
    bot = await _get_owned_bot(bot_id, db, user)
    return {
        "bot_id":     str(bot_id),
        "db_status":  bot.status,
        "is_running": executor.is_running(str(bot_id)),
        "error_msg":  bot.error_msg,
    }
