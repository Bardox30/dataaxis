"""
btc_01_ema_cross.py
-------------------
Estrategia : EMA Cross (EMA 9 / EMA 21)
Mercado    : BTC/USDT Futuros
API        : Binance Futures
Lógica     : EMA9 cruza arriba EMA21 → LONG | EMA9 cruza abajo EMA21 → SHORT
"""

import aiohttp
from dataclasses import dataclass, field
from typing import Optional

BINANCE_API = "https://fapi.binance.com"
SYMBOL      = "BTCUSDT"
INTERVAL    = "15m"
LIMIT       = 50
EMA_FAST    = 9
EMA_SLOW    = 21


@dataclass
class Signal:
    strategy:  str
    direction: str
    price:     float
    ema_fast:  float
    ema_slow:  float
    reason:    str
    score:     float = 0.0


def _ema(values: list[float], period: int) -> list[float]:
    k = 2 / (period + 1)
    r = [values[0]]
    for v in values[1:]:
        r.append(v * k + r[-1] * (1 - k))
    return r


async def _klines(session: aiohttp.ClientSession) -> list[list]:
    params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": LIMIT}
    async with session.get(f"{BINANCE_API}/fapi/v1/klines", params=params) as r:
        r.raise_for_status()
        return await r.json()


async def get_signal(session: aiohttp.ClientSession) -> Optional[Signal]:
    klines = await _klines(session)
    closes = [float(k[4]) for k in klines]

    fast = _ema(closes, EMA_FAST)
    slow = _ema(closes, EMA_SLOW)

    cross_up   = fast[-2] < slow[-2] and fast[-1] > slow[-1]
    cross_down = fast[-2] > slow[-2] and fast[-1] < slow[-1]

    direction = "LONG" if cross_up else "SHORT" if cross_down else "NONE"
    reason    = f"EMA{EMA_FAST}={fast[-1]:.1f} {'cruzó ↑' if cross_up else 'cruzó ↓' if cross_down else '→'} EMA{EMA_SLOW}={slow[-1]:.1f}"

    # Score: basado en separación entre EMAs (cruce más amplio = más confiable)
    gap   = abs(fast[-1] - slow[-1]) / slow[-1] * 100
    score = round(min(60 + gap * 10, 95), 1) if direction != "NONE" else 0.0

    return Signal(
        strategy  = "BTC-01 EMA Cross",
        direction = direction,
        price     = round(closes[-1], 2),
        ema_fast  = round(fast[-1], 2),
        ema_slow  = round(slow[-1], 2),
        reason    = reason,
        score     = score,
    )
