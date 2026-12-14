"""
@date        2026-07-05
@area        analytics
@reason      Panel de Observabilidad — feed de compras/ventas y detección de ballenas en Polymarket
@summary     data-api.polymarket.com/trades — endpoint público (sin auth), soporta filtro
             server-side por lado (BUY/SELL) y monto (filterType=CASH&filterAmount=N)
@author      DataAxis
"""
import time
from typing import Optional

import aiohttp

DATA_API = "https://data-api.polymarket.com"


async def fetch_trades(
    session: aiohttp.ClientSession,
    market:  Optional[str]   = None,   # condition_id; None = feed global (todos los mercados)
    side:    Optional[str]   = None,   # "BUY" | "SELL"
    min_usd: Optional[float] = None,   # ballenas: monto mínimo en USD (cash)
    limit:   int = 200,
) -> list[dict]:
    params: dict = {"limit": limit, "takerOnly": "true"}
    if market:
        params["market"] = market
    if side:
        params["side"] = side.upper()
    if min_usd is not None:
        params["filterType"] = "CASH"
        params["filterAmount"] = min_usd

    async with session.get(f"{DATA_API}/trades", params=params) as r:
        r.raise_for_status()
        return await r.json()


def filter_since(trades: list[dict], since_ts: int) -> list[dict]:
    """El endpoint no soporta rango de tiempo — se filtra acá (timestamp en segundos Unix)."""
    return [t for t in trades if t.get("timestamp", 0) >= since_ts]


def to_feed_item(trade: dict) -> dict:
    """Normaliza un trade crudo de la API al shape que consume el frontend."""
    size  = float(trade.get("size", 0) or 0)
    price = float(trade.get("price", 0) or 0)
    return {
        "timestamp":    int(trade.get("timestamp", 0)) * 1000,
        "side":         trade.get("side"),
        "market_title": trade.get("title"),
        "event_slug":   trade.get("eventSlug") or trade.get("slug"),
        "outcome":      trade.get("outcome"),
        "size":         size,
        "price":        price,
        "usd_value":    round(size * price, 2),
        "wallet":       trade.get("proxyWallet"),
        "trader_name":  trade.get("pseudonym") or trade.get("name"),
        "slug":         trade.get("slug"),
        "tx_hash":      trade.get("transactionHash"),
    }
