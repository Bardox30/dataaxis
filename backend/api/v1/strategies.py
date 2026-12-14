"""
@date        2026-06-28
@area        strategy
@reason      Exponer endpoints para subir, listar y gestionar estrategias
@summary     POST /strategies/upload, GET /strategies, GET /{id}, DELETE /{id}
@author      DataAxis
"""
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import get_db
from ...models.strategy import StrategyRecord
from ...models.user import User
from ...strategies.engine.loader import StrategyLoader, StrategyValidationError
from ...config import settings
from ..deps import get_current_user

router = APIRouter()
_loader = StrategyLoader(
    upload_dir       = settings.strategy_upload_dir,
    sandbox_timeout  = settings.sandbox_timeout_sec,
)


@router.post("/upload", status_code=201)
async def upload_strategy(
    file: UploadFile    = File(...),
    db:   AsyncSession  = Depends(get_db),
    user: User          = Depends(get_current_user),
):
    if not file.filename.endswith(".py"):
        raise HTTPException(400, "Solo se aceptan archivos .py")

    content = await file.read()

    try:
        meta = await _loader.load(file.filename, content, str(user.id))
    except StrategyValidationError as exc:
        raise HTTPException(422, str(exc))

    record = StrategyRecord(
        user_id        = user.id,
        name           = meta.name,
        filename       = meta.filename,
        filepath       = meta.filepath,
        entry_function = meta.entry_function,
        direction_type = meta.direction_type,
        markets        = meta.markets,
        has_score      = meta.has_score,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return {"id": record.id, "name": record.name, "entry_function": record.entry_function}


@router.get("")
async def list_strategies(
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    result = await db.execute(
        select(StrategyRecord)
        .where(StrategyRecord.user_id == user.id)
        .where(StrategyRecord.is_active == True)
    )
    rows   = result.scalars().all()
    return [
        {
            "id": r.id, "name": r.name, "entry_function": r.entry_function,
            "direction_type": r.direction_type, "markets": r.markets,
            "has_score": r.has_score, "version": r.version, "uploaded_at": r.uploaded_at,
        }
        for r in rows
    ]


@router.delete("/{strategy_id}", status_code=204)
async def delete_strategy(
    strategy_id: uuid.UUID,
    db:    AsyncSession = Depends(get_db),
    _user: User         = Depends(get_current_user),
):
    record = await db.get(StrategyRecord, strategy_id)
    if not record:
        raise HTTPException(404, "Estrategia no encontrada")
    record.is_active = False
    await db.commit()
