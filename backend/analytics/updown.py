"""
@date        2026-07-05
@area        analytics
@reason      Panel de Observabilidad — determinar quién ganó (UP/DOWN) en los mercados
             de 5 minutos de Polymarket dentro de un rango de tiempo
@summary     Slug pattern {asset}-updown-5m-{unix_ts} (confirmado con Polymarket real);
             GET /events?slug=... en Gamma API da el resultado vía outcomePrices
@author      DataAxis
"""
import asyncio
import json
import math
import time
from typing import Optional

import aiohttp

GAMMA_API = "https://gamma-api.polymarket.com"
WINDOW_SEC = 300  # cada ronda dura 5 minutos

MAX_RANGE_MINUTES = 1440  # 24h — tope para no saturar la Gamma API con demasiadas ventanas
_CONCURRENCY = 15


def current_window_ts(now: Optional[float] = None) -> int:
    """Timestamp del límite superior de la ventana de 5 min actual."""
    t = now if now is not None else time.time()
    return int(t // WINDOW_SEC + 1) * WINDOW_SEC


def candidate_slugs(asset: str, since_ts: int, until_ts: int) -> list[tuple[int, str]]:
    """Slugs candidatos {asset}-updown-5m-{ts} para todas las ventanas de 5 min en [since_ts, until_ts]."""
    asset = asset.lower()
    first_window = int(since_ts // WINDOW_SEC + 1) * WINDOW_SEC
    result = []
    ts = first_window
    while ts <= until_ts:
        result.append((ts, f"{asset}-updown-5m-{ts}"))
        ts += WINDOW_SEC
    return result


def parse_resolution(event: dict) -> Optional[str]:
    """Determina el ganador de un evento de la Gamma API.

    Retorna "UP" | "DOWN" | None (cerrado pero no resuelto de forma clara, o aún no cerrado).
    """
    if not event or not event.get("closed"):
        return None

    markets = event.get("markets", [])
    if not markets:
        return None

    prices = _parse_prices(markets[0].get("outcomePrices", []))
    if prices is None:
        return None
    up_price, dn_price = prices

    total = up_price + dn_price
    if not (0.95 <= total <= 1.05):
        return None

    if up_price >= 0.99:
        return "UP"
    if dn_price >= 0.99:
        return "DOWN"
    return None


def _parse_prices(prices) -> Optional[tuple[float, float]]:
    """Normaliza outcomePrices (a veces viene como string JSON) a (up_price, down_price)."""
    if isinstance(prices, str):
        try:
            prices = json.loads(prices)
        except (json.JSONDecodeError, TypeError):
            return None
    if len(prices) < 2:
        return None
    try:
        up_price, dn_price = float(prices[0]), float(prices[1])
    except (ValueError, TypeError):
        return None
    if not (math.isfinite(up_price) and math.isfinite(dn_price)):
        return None
    return up_price, dn_price


async def _fetch_event(session: aiohttp.ClientSession, slug: str, sem: asyncio.Semaphore) -> Optional[dict]:
    async with sem:
        try:
            async with session.get(f"{GAMMA_API}/events", params={"slug": slug}) as r:
                if r.status != 200:
                    return None
                data = await r.json()
                return data[0] if data else None
        except aiohttp.ClientError:
            return None


def current_round_slug(asset: str, now: Optional[float] = None) -> str:
    """Slug de la ronda de 5 min que está corriendo en este momento (aún sin cerrar)."""
    return f"{asset.lower()}-updown-5m-{current_window_ts(now)}"


async def fetch_round(session: aiohttp.ClientSession, slug: str) -> Optional[dict]:
    """
    Trae una ronda puntual por su slug — sirve tanto para mostrar la ronda activa
    (con sus precios en vivo) como para chequear si una ronda vieja ya resolvió
    (predicciones de Joel).
    """
    event = await _fetch_event(session, slug, asyncio.Semaphore(1))
    if event is None:
        return None

    markets = event.get("markets", [])
    prices = _parse_prices(markets[0].get("outcomePrices", [])) if markets else None

    return {
        "slug":       slug,
        "question":   event.get("title", slug),
        "closed":     bool(event.get("closed")),
        "winner":     parse_resolution(event),
        "up_price":   prices[0] if prices else None,
        "down_price": prices[1] if prices else None,
    }


async def get_updown_results(
    session:  aiohttp.ClientSession,
    asset:    str,
    since_ts: int,
    until_ts: Optional[int] = None,
) -> list[dict]:
    """
    Lista de rondas UP/DOWN de `asset` entre since_ts y until_ts (default: ahora).
    Cada item: {slug, question, resolve_ts, winner: "UP"|"DOWN"|None, closed: bool}
    """
    until_ts = until_ts if until_ts is not None else int(time.time())
    slugs = candidate_slugs(asset, since_ts, until_ts)

    sem = asyncio.Semaphore(_CONCURRENCY)
    events = await asyncio.gather(*[_fetch_event(session, slug, sem) for _, slug in slugs])

    results = []
    for (ts, slug), event in zip(slugs, events):
        if event is None:
            continue
        results.append({
            "slug":       slug,
            "asset":      asset.upper(),
            "question":   event.get("title", slug),
            "resolve_ts": ts * 1000,
            "closed":     bool(event.get("closed")),
            "winner":     parse_resolution(event),
        })

    results.sort(key=lambda r: r["resolve_ts"])
    return results


def summarize(results: list[dict]) -> dict:
    up = sum(1 for r in results if r["winner"] == "UP")
    down = sum(1 for r in results if r["winner"] == "DOWN")
    pending = sum(1 for r in results if r["winner"] is None)
    return {"up_wins": up, "down_wins": down, "pending": pending, "total": len(results)}
