"""
@date        2026-06-28
@area        api
@reason      Exponer CRUD de cuentas de conectores y control de conexión en tiempo real
@summary     POST /connectors, GET /connectors, POST /{id}/connect, POST /{id}/disconnect,
             GET /{id}/balance, GET /{id}/data/{symbol}
@author      DataAxis
"""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...connectors import registry
from ...db import get_db
from ...models.connector import ConnectorAccount
from ...models.user import User
from ...utils.crypto import decrypt, encrypt
from ..deps import get_current_user

router = APIRouter()


# ── Schemas ───────────────────────────────────────────────────────────────────

class ConnectorCreate(BaseModel):
    platform:       str
    account_label:  str
    account_id:     str
    api_key:        str
    api_secret:     str
    is_testnet:     bool = False
    api_passphrase: Optional[str] = None


class ConnectorResponse(BaseModel):
    id:            uuid.UUID
    platform:      str
    account_label: str
    account_id:    str
    is_testnet:    bool
    is_active:     bool
    status:        str
    error_msg:     Optional[str] = None

    model_config = {"from_attributes": True}


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("", response_model=ConnectorResponse, status_code=201)
async def create_connector(
    body: ConnectorCreate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    if body.platform not in registry.supported_platforms():
        raise HTTPException(400, f"Plataforma '{body.platform}' no soportada")

    record = ConnectorAccount(
        user_id        = user.id,
        platform       = body.platform,
        account_label  = body.account_label,
        account_id     = body.account_id,
        api_key_enc    = encrypt(body.api_key),
        api_secret_enc = encrypt(body.api_secret),
        api_passphrase_enc = encrypt(body.api_passphrase) if body.api_passphrase else None,
        is_testnet     = body.is_testnet,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


@router.get("", response_model=list[ConnectorResponse])
async def list_connectors(
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    result = await db.execute(
        select(ConnectorAccount).where(ConnectorAccount.user_id == user.id)
    )
    return result.scalars().all()


@router.post("/{account_db_id}/connect", response_model=ConnectorResponse)
async def connect_account(
    account_db_id: uuid.UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    record = await db.get(ConnectorAccount, account_db_id)
    if not record:
        raise HTTPException(404, "Cuenta no encontrada")

    try:
        connector = await registry.activate(
            account_db_id = str(account_db_id),
            platform      = record.platform,
            account_id    = record.account_id,
            api_key       = decrypt(record.api_key_enc),
            api_secret    = decrypt(record.api_secret_enc),
            is_testnet    = record.is_testnet,
            api_passphrase = decrypt(record.api_passphrase_enc) if record.api_passphrase_enc else None,
        )
        record.status    = connector.status.value
        record.error_msg = None
    except Exception as exc:
        record.status    = "error"
        record.error_msg = str(exc)

    await db.commit()
    await db.refresh(record)
    return record


@router.post("/{account_db_id}/disconnect", response_model=ConnectorResponse)
async def disconnect_account(
    account_db_id: uuid.UUID,
    db:   AsyncSession = Depends(get_db),
    _user: User        = Depends(get_current_user),
):
    record = await db.get(ConnectorAccount, account_db_id)
    if not record:
        raise HTTPException(404, "Cuenta no encontrada")

    await registry.deactivate(str(account_db_id))
    record.status = "disconnected"
    await db.commit()
    await db.refresh(record)
    return record


@router.get("/{account_db_id}/balance")
async def get_balance(
    account_db_id: uuid.UUID,
    _user: User = Depends(get_current_user),
):
    connector = registry.get(str(account_db_id))
    if not connector:
        raise HTTPException(400, "Conector no activo")
    balances = await connector.get_balance()
    return [{"asset": b.asset, "free": b.free, "locked": b.locked, "total": b.total} for b in balances]


@router.get("/{account_db_id}/data/{symbol}")
async def fetch_data(
    account_db_id: uuid.UUID,
    symbol:        str,
    interval:      str  = Query("15m"),
    limit:         int  = Query(100, ge=1, le=1000),
    _user: User         = Depends(get_current_user),
):
    connector = registry.get(str(account_db_id))
    if not connector:
        raise HTTPException(400, "Conector no activo")
    ohlcvs = await connector.fetch_data(symbol.upper(), interval, limit)
    return [
        {
            "timestamp": o.timestamp,
            "open":  o.open,  "high":   o.high,
            "low":   o.low,   "close":  o.close,
            "volume": o.volume,
        }
        for o in ohlcvs
    ]
