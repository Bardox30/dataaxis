"""
@date        2026-07-05
@area        api
@reason      Panel de Observabilidad — actividad de Polymarket (compras/ventas, ballenas),
             resultados de mercados UP/DOWN, y predicciones simuladas de Joel sobre esas rondas
@summary     GET /observability/trades, /updown, /updown/summary, /updown/current, /price
             POST/GET /observability/predictions
@author      DataAxis
"""
import time
import uuid
from datetime import datetime, timezone

import aiohttp
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...analytics import live_price as live_price_mod
from ...analytics import predictions as predictions_mod
from ...analytics import trades as trades_mod
from ...analytics import updown as updown_mod
from ...analytics.live_tracker import tracker as live_round_tracker
from ...connectors import registry
from ...db import get_db
from ...models.prediction import Prediction
from ...models.user import User
from ..deps import get_current_user

router = APIRouter()

_ASSET_TO_BINANCE_SYMBOL = {
    "btc": "BTCUSDT", "eth": "ETHUSDT", "xrp": "XRPUSDT", "doge": "DOGEUSDT",
}


def _interval_for_range(minutes: int) -> str:
    if minutes <= 60:
        return "1m"
    if minutes <= 240:
        return "5m"
    if minutes <= 1440:
        return "15m"
    return "1h"


@router.get("/trades")
async def list_trades(
    minutes: int             = Query(60, ge=1, le=10080, description="Ventana de tiempo hacia atrás"),
    market:  str | None      = Query(None, description="condition_id de un mercado específico"),
    side:    str | None      = Query(None, description="BUY | SELL"),
    min_usd: float | None    = Query(None, ge=0, description="Solo trades con valor USD >= este monto (ballenas)"),
    limit:   int             = Query(200, ge=1, le=1000),
    _user:   User            = Depends(get_current_user),
):
    if side and side.upper() not in ("BUY", "SELL"):
        raise HTTPException(400, "side debe ser BUY o SELL")

    since_ts = int(time.time()) - minutes * 60

    async with aiohttp.ClientSession() as session:
        raw = await trades_mod.fetch_trades(
            session, market=market, side=side, min_usd=min_usd, limit=limit,
        )

    recent = trades_mod.filter_since(raw, since_ts)
    return [trades_mod.to_feed_item(t) for t in recent]


@router.get("/updown")
async def list_updown_results(
    asset:   str  = Query("btc", description="btc, eth, xrp, doge — o varios separados por coma"),
    minutes: int  = Query(60, ge=1, le=updown_mod.MAX_RANGE_MINUTES),
    _user:   User = Depends(get_current_user),
):
    assets = [a.strip() for a in asset.split(",") if a.strip()]
    if not assets:
        raise HTTPException(400, "asset vacío")

    since_ts = int(time.time()) - minutes * 60

    async with aiohttp.ClientSession() as session:
        all_results = []
        for a in assets:
            all_results += await updown_mod.get_updown_results(session, a, since_ts)

    all_results.sort(key=lambda r: r["resolve_ts"])
    return all_results


@router.get("/updown/summary")
async def updown_summary(
    asset:   str  = Query("btc"),
    minutes: int  = Query(60, ge=1, le=updown_mod.MAX_RANGE_MINUTES),
    _user:   User = Depends(get_current_user),
):
    assets = [a.strip() for a in asset.split(",") if a.strip()]
    since_ts = int(time.time()) - minutes * 60

    async with aiohttp.ClientSession() as session:
        by_asset = {}
        for a in assets:
            results = await updown_mod.get_updown_results(session, a, since_ts)
            by_asset[a.upper()] = updown_mod.summarize(results)

    return by_asset


@router.get("/updown/current")
async def get_current_round(
    asset: str  = Query("btc", description="btc, eth, xrp o doge"),
    _user: User = Depends(get_current_user),
):
    slug = updown_mod.current_round_slug(asset)
    async with aiohttp.ClientSession() as session:
        round_info = await updown_mod.fetch_round(session, slug)

    if round_info is None:
        raise HTTPException(404, f"No se encontró la ronda activa de {asset.upper()} (¿slug cambió?)")
    return {**round_info, "asset": asset.upper()}


@router.get("/updown/live")
async def get_live_round(
    asset: str  = Query("btc", description="btc, eth, xrp o doge"),
    _user: User = Depends(get_current_user),
):
    """
    Precio objetivo (al inicio de la ronda) + precio actual en vivo (Binance),
    para seguir la ronda activa igual que el gráfico de Polymarket.
    """
    symbol = _ASSET_TO_BINANCE_SYMBOL.get(asset.strip().lower())
    if not symbol:
        raise HTTPException(400, f"asset '{asset}' no soportado")

    slug          = updown_mod.current_round_slug(asset)
    resolve_ts    = updown_mod.current_window_ts()
    start_ts_ms   = (resolve_ts - updown_mod.WINDOW_SEC) * 1000

    async with aiohttp.ClientSession() as session:
        round_info    = await updown_mod.fetch_round(session, slug)
        strike_price  = await live_price_mod.get_price_at(session, symbol, start_ts_ms)
        current_price = await live_price_mod.get_latest_price(session, symbol)

    return {
        "asset":         asset.upper(),
        "slug":          slug,
        "question":      round_info["question"] if round_info else slug,
        "resolve_ts":    resolve_ts * 1000,
        "start_ts":      start_ts_ms,
        "strike_price":  strike_price,
        "current_price": current_price,
        "up_price":      round_info["up_price"]   if round_info else None,
        "down_price":    round_info["down_price"] if round_info else None,
    }


@router.get("/updown/live/history")
async def get_live_round_history(
    asset: str  = Query("btc", description="btc, eth, xrp o doge"),
    _user: User = Depends(get_current_user),
):
    """
    Puntos de precio acumulados de la ronda activa desde que arrancó (no solo desde que
    Joel abrió la página) — el `LiveRoundTracker` los junta en segundo plano cada 2s.
    """
    if asset.strip().lower() not in _ASSET_TO_BINANCE_SYMBOL:
        raise HTTPException(400, f"asset '{asset}' no soportado")
    return live_round_tracker.get_history(asset)


@router.get("/price")
async def get_price_series(
    asset:   str  = Query("btc", description="btc, eth, xrp o doge"),
    minutes: int  = Query(60, ge=1, le=10080),
    _user:   User = Depends(get_current_user),
):
    symbol = _ASSET_TO_BINANCE_SYMBOL.get(asset.strip().lower())
    if not symbol:
        raise HTTPException(400, f"asset '{asset}' no soportado para gráfico de precio")

    connector = registry.get_by_platform("binance")
    if connector is None:
        raise HTTPException(400, "No hay conector de Binance activo — conecta una cuenta primero")

    interval = _interval_for_range(minutes)
    to_ts    = int(time.time() * 1000)
    from_ts  = to_ts - minutes * 60 * 1000

    candles = await connector.fetch_data(symbol, interval, limit=1000, from_ts=from_ts, to_ts=to_ts)
    return {
        "symbol":   symbol,
        "interval": interval,
        "candles": [
            {
                "timestamp": c.timestamp, "open": c.open, "high": c.high,
                "low": c.low, "close": c.close, "volume": c.volume,
            }
            for c in candles
        ],
    }


# ── Predicciones simuladas ────────────────────────────────────────────────────
# Joel predice UP/DOWN sobre una ronda activa con un monto ficticio; se resuelve
# sola (sin bot, sin dinero real) usando las cuotas reales del mercado al momento
# de predecir. Ver backend/analytics/predictions.py para el cálculo de payout.

class PredictionCreate(BaseModel):
    asset:      str
    round_slug: str
    direction:  str            # UP | DOWN
    amount_usd: float = Field(..., gt=0)


class PredictionResponse(BaseModel):
    id:          uuid.UUID
    asset:       str
    round_slug:  str
    question:    str
    direction:   str
    amount_usd:  float
    entry_price: float
    resolved:    bool
    winner:      str | None
    profit_usd:  float | None
    created_at:  datetime
    resolved_at: datetime | None

    model_config = {"from_attributes": True}


@router.post("/predictions", response_model=PredictionResponse, status_code=201)
async def create_prediction(
    body: PredictionCreate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    if body.direction not in ("UP", "DOWN"):
        raise HTTPException(400, "direction debe ser UP o DOWN")

    async with aiohttp.ClientSession() as session:
        round_info = await updown_mod.fetch_round(session, body.round_slug)

    if round_info is None:
        raise HTTPException(404, "No se encontró esa ronda en Polymarket")
    if round_info["closed"]:
        raise HTTPException(400, "Esa ronda ya cerró — elegí la ronda activa de nuevo")

    entry_price = round_info["up_price"] if body.direction == "UP" else round_info["down_price"]
    if entry_price is None:
        raise HTTPException(400, "No se pudo leer el precio actual de esa ronda, probá de nuevo")

    prediction = Prediction(
        user_id     = user.id,
        asset       = body.asset.lower(),
        round_slug  = body.round_slug,
        question    = round_info["question"],
        direction   = body.direction,
        amount_usd  = body.amount_usd,
        entry_price = entry_price,
    )
    db.add(prediction)
    await db.commit()
    await db.refresh(prediction)
    return prediction


@router.get("/predictions")
async def list_predictions(
    minutes: int             = Query(1440, ge=1, le=10080),
    asset:   str | None      = Query(None),
    db:      AsyncSession    = Depends(get_db),
    user:    User            = Depends(get_current_user),
):
    since_ts = datetime.now(timezone.utc).timestamp() - minutes * 60
    since_dt = datetime.fromtimestamp(since_ts, tz=timezone.utc)

    q = select(Prediction).where(
        Prediction.user_id == user.id, Prediction.created_at >= since_dt,
    )
    if asset:
        q = q.where(Prediction.asset == asset.lower())
    q = q.order_by(Prediction.created_at.desc())

    rows = (await db.execute(q)).scalars().all()

    # Resolver en el momento las que ya cerraron (una consulta por ronda distinta, no por fila)
    pending_slugs = {r.round_slug for r in rows if not r.resolved}
    if pending_slugs:
        async with aiohttp.ClientSession() as session:
            round_infos = {
                slug: await updown_mod.fetch_round(session, slug) for slug in pending_slugs
            }
        for r in rows:
            if r.resolved:
                continue
            info = round_infos.get(r.round_slug)
            if info and info["closed"] and info["winner"]:
                r.winner      = info["winner"]
                r.resolved    = True
                r.profit_usd  = predictions_mod.compute_profit(
                    r.direction, r.entry_price, r.amount_usd, info["winner"],
                )
                r.resolved_at = datetime.now(timezone.utc)
        await db.commit()

    total_profit = sum(r.profit_usd for r in rows if r.profit_usd is not None)
    wins    = sum(1 for r in rows if r.resolved and r.winner == r.direction)
    losses  = sum(1 for r in rows if r.resolved and r.winner != r.direction)
    pending = sum(1 for r in rows if not r.resolved)

    return {
        "predictions": [PredictionResponse.model_validate(r) for r in rows],
        "summary": {
            "total_profit_usd": round(total_profit, 4),
            "wins": wins, "losses": losses, "pending": pending, "total": len(rows),
        },
    }


@router.delete("/predictions/{prediction_id}", status_code=204)
async def delete_prediction(
    prediction_id: uuid.UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Solo se puede borrar una predicción pendiente — las resueltas quedan como historial."""
    pred = await db.get(Prediction, prediction_id)
    if not pred or pred.user_id != user.id:
        raise HTTPException(404, "Predicción no encontrada")
    if pred.resolved:
        raise HTTPException(409, "No se puede borrar una predicción ya resuelta (queda como historial)")
    await db.delete(pred)
    await db.commit()
