"""
btc_02_rsi_ema.py
-----------------
Estrategia : RSI + EMA 50
Mercado    : BTC/USDT Futuros
API        : Binance Futures
Lógica     : EMA 50 filtra tendencia. RSI identifica retrocesos.
             Precio > EMA50 y RSI 35-50 girando arriba → LONG
             Precio < EMA50 y RSI 50-65 girando abajo  → SHORT
"""

import aiohttp
from dataclasses import dataclass
from typing import Optional

BINANCE_API  = "https://fapi.binance.com"
SYMBOL       = "BTCUSDT"
INTERVAL     = "15m"
LIMIT        = 100
EMA_LEN      = 50
RSI_LEN      = 14
RSI_BUY_LO   = 35
RSI_BUY_HI   = 50
RSI_SELL_LO  = 50
RSI_SELL_HI  = 65


@dataclass
class Signal:
    strategy:  str
    direction: str
    price:     float
    ema:       float
    rsi:       float
    reason:    str
    score:     float = 0.0


def _ema(values: list[float], period: int) -> list[float]:
    k = 2 / (period + 1)
    r = [values[0]]
    for v in values[1:]:
        r.append(v * k + r[-1] * (1 - k))
    return r


def _rsi(closes: list[float], period: int) -> list[float]:
    deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
    gains  = [max(d, 0) for d in deltas]
    losses = [abs(min(d, 0)) for d in deltas]
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    vals = []
    for i in range(period, len(deltas)):
        ag = (ag * (period - 1) + gains[i]) / period
        al = (al * (period - 1) + losses[i]) / period
        rs = ag / al if al else 100
        vals.append(100 - 100 / (1 + rs))
    return vals


async def _klines(session: aiohttp.ClientSession) -> list[list]:
    params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": LIMIT}
    async with session.get(f"{BINANCE_API}/fapi/v1/klines", params=params) as r:
        r.raise_for_status()
        return await r.json()


async def get_signal(session: aiohttp.ClientSession) -> Optional[Signal]:
    klines = await _klines(session)
    closes = [float(k[4]) for k in klines]

    ema_vals = _ema(closes, EMA_LEN)
    rsi_vals = _rsi(closes, RSI_LEN)

    ema      = ema_vals[-1]
    rsi      = rsi_vals[-1]
    rsi_prev = rsi_vals[-2]
    price    = closes[-1]

    long_signal  = price > ema and RSI_BUY_LO  <= rsi <= RSI_BUY_HI  and rsi > rsi_prev
    short_signal = price < ema and RSI_SELL_LO <= rsi <= RSI_SELL_HI and rsi < rsi_prev

    direction = "LONG" if long_signal else "SHORT" if short_signal else "NONE"
    reason = (
        f"Precio {'>' if price > ema else '<'} EMA{EMA_LEN}={ema:.1f} | "
        f"RSI={rsi:.1f} {'↑' if rsi > rsi_prev else '↓'}"
    )

    # Score: RSI más centrado en zona + separación precio/EMA = más confiable
    if direction != "NONE":
        rsi_center   = 1.0 - abs(rsi - 42.5) / 15.0 if long_signal else 1.0 - abs(rsi - 57.5) / 15.0
        price_gap    = abs(price - ema) / ema * 100
        score = round(min(50 + rsi_center * 30 + price_gap * 5, 95), 1)
    else:
        score = 0.0

    return Signal(
        strategy  = "BTC-02 RSI + EMA",
        direction = direction,
        price     = round(price, 2),
        ema       = round(ema, 2),
        rsi       = round(rsi, 2),
        reason    = reason,
        score     = score,
    )
