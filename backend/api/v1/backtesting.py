"""
@date        2026-06-29
@area        backtesting
@reason      Exponer endpoints para lanzar backtests, consultar resultados y comparar estrategias
@summary     POST /run, GET /runs, GET /runs/{id}, DELETE /runs/{id}, GET /runs/compare
@author      DataAxis
"""
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...backtesting.engine import BacktestEngine, BacktestResult
from ...db import get_db
from ...models.backtest import BacktestRun
from ...models.user import User
from ..deps import get_current_user

router  = APIRouter()
_engine = BacktestEngine()


# ── Schemas ───────────────────────────────────────────────────────────────────

class RunRequest(BaseModel):
    strategy_id:          str
    symbol:               str   = "BTCUSDT"
    interval:             str   = "15m"
    from_ts:              int   = Field(..., description="Unix ms — inicio del período")
    to_ts:                int   = Field(..., description="Unix ms — fin del período")
    connector_account_id: Optional[str] = None
    initial_capital:      float = 10_000.0
    quantity:             float = 0.001


class RunSummary(BaseModel):
    id:              uuid.UUID
    strategy_id:     uuid.UUID
    symbol:          str
    interval:        str
    from_ts:         int
    to_ts:           int
    total_trades:    int
    win_rate:        float
    total_return:    float
    profit_factor:   float
    max_drawdown:    float
    sharpe_ratio:    float
    candles_used:    int
    ran_at:          datetime

    model_config = {"from_attributes": True}


class CompareResponse(BaseModel):
    run_a: dict
    run_b: dict
    delta: dict


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/run", response_model=dict, status_code=201)
async def run_backtest(
    body:  RunRequest,
    _user: User = Depends(get_current_user),
):
    """
    Lanza un backtest y retorna el resultado completo (síncrono).
    Requiere un conector activo para la plataforma de la estrategia.
    """
    if body.from_ts >= body.to_ts:
        raise HTTPException(400, "from_ts debe ser menor que to_ts")

    try:
        result: BacktestResult = await _engine.run(
            strategy_id          = body.strategy_id,
            symbol               = body.symbol.upper(),
            interval             = body.interval,
            from_ts              = body.from_ts,
            to_ts                = body.to_ts,
            connector_account_id = body.connector_account_id,
            initial_capital      = body.initial_capital,
            quantity             = body.quantity,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    # Convertir dataclass → dict para el response
    from dataclasses import asdict
    return asdict(result)


@router.get("/runs", response_model=list[RunSummary])
async def list_runs(
    strategy_id: Optional[str] = Query(None),
    db:    AsyncSession = Depends(get_db),
    _user: User         = Depends(get_current_user),
):
    """Lista todos los backtests ejecutados, opcionalmente filtrados por estrategia."""
    q = select(BacktestRun).order_by(BacktestRun.ran_at.desc())
    if strategy_id:
        q = q.where(BacktestRun.strategy_id == uuid.UUID(strategy_id))
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/runs/compare", response_model=CompareResponse)
async def compare_runs(
    a:     str          = Query(..., description="UUID del primer backtest"),
    b:     str          = Query(..., description="UUID del segundo backtest"),
    db:    AsyncSession = Depends(get_db),
    _user: User         = Depends(get_current_user),
):
    """Compara dos backtests de la misma estrategia o diferentes."""
    run_a = await db.get(BacktestRun, uuid.UUID(a))
    run_b = await db.get(BacktestRun, uuid.UUID(b))
    if not run_a or not run_b:
        raise HTTPException(404, "Uno o ambos backtests no encontrados")

    METRICS = ["win_rate", "total_return", "profit_factor", "max_drawdown", "sharpe_ratio", "total_trades"]

    def _summary(r: BacktestRun) -> dict:
        return {m: getattr(r, m) for m in METRICS} | {
            "id": str(r.id), "symbol": r.symbol, "interval": r.interval,
        }

    summary_a = _summary(run_a)
    summary_b = _summary(run_b)
    delta     = {m: round(summary_b[m] - summary_a[m], 4) for m in METRICS}

    return CompareResponse(run_a=summary_a, run_b=summary_b, delta=delta)


@router.get("/runs/{run_id}", response_model=dict)
async def get_run(
    run_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    _user:  User         = Depends(get_current_user),
):
    """Retorna un backtest completo con equity_curve y trades."""
    record = await db.get(BacktestRun, run_id)
    if not record:
        raise HTTPException(404, "Backtest no encontrado")
    return {
        "id":              str(record.id),
        "strategy_id":     str(record.strategy_id),
        "symbol":          record.symbol,
        "interval":        record.interval,
        "from_ts":         record.from_ts,
        "to_ts":           record.to_ts,
        "initial_capital": record.initial_capital,
        "quantity":        record.quantity,
        "candles_used":    record.candles_used,
        "total_trades":    record.total_trades,
        "winning_trades":  record.winning_trades,
        "losing_trades":   record.losing_trades,
        "win_rate":        record.win_rate,
        "loss_rate":       record.loss_rate,
        "total_return":    record.total_return,
        "profit_factor":   record.profit_factor,
        "max_drawdown":    record.max_drawdown,
        "sharpe_ratio":    record.sharpe_ratio,
        "avg_trade_pnl":   record.avg_trade_pnl,
        "equity_curve":    record.equity_curve,
        "trades":          record.trades_json,
        "ran_at":          record.ran_at.isoformat() if record.ran_at else None,
    }


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(
    run_id: uuid.UUID,
    db:     AsyncSession = Depends(get_db),
    _user:  User         = Depends(get_current_user),
):
    record = await db.get(BacktestRun, run_id)
    if not record:
        raise HTTPException(404, "Backtest no encontrado")
    await db.delete(record)
    await db.commit()
