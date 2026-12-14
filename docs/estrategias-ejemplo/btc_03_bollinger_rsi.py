"""
btc_03_bollinger_rsi.py
-----------------------
Estrategia : Bollinger Bands + RSI
Mercado    : BTC/USDT Futuros
API        : Binance Futures
Lógica     : Precio toca banda inferior + RSI < 30 (vela previa) →
             entrada LONG cuando precio regresa dentro de bandas.
             Precio toca banda superior + RSI > 70 (vela previa) →
             entrada SHORT cuando precio regresa dentro de bandas.
"""

import aiohttp
import statistics
from dataclasses import dataclass
from typing import Optional

BINANCE_API = "https://fapi.binance.com"
SYMBOL      = "BTCUSDT"
INTERVAL    = "15m"
LIMIT       = 100
BB_LEN      = 20
BB_STD      = 2.0
RSI_LEN     = 14
RSI_OB      = 70
RSI_OS      = 30


@dataclass
class Signal:
    strategy:  str
    direction: str
    price:     float
    bb_upper:  float
    bb_mid:    float
    bb_lower:  float
    rsi:       float
    reason:    str
    score:     float = 0.0


def _bollinger(closes: list[float], period: int, mult: float):
    mids, ups, lows = [], [], []
    for i in range(period - 1, len(closes)):
        w   = closes[i - period + 1: i + 1]
        mid = sum(w) / period
        std = statistics.stdev(w)
        mids.append(mid)
        ups.append(mid + mult * std)
        lows.append(mid - mult * std)
    return mids, ups, lows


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
    lows   = [float(k[3]) for k in klines]
    highs  = [float(k[2]) for k in klines]

    mids, ups, lows_bb = _bollinger(closes, BB_LEN, BB_STD)
    rsi_vals = _rsi(closes, RSI_LEN)

    price    = closes[-1]
    rsi      = rsi_vals[-1]
    rsi_prev = rsi_vals[-2]
    bb_mid   = mids[-1]
    bb_up    = ups[-1]
    bb_low   = lows_bb[-1]

    touched_lower = lows[-2] <= lows_bb[-2] and rsi_prev < RSI_OS
    touched_upper = highs[-2] >= ups[-2]    and rsi_prev > RSI_OB

    long_signal  = touched_lower and price > bb_low
    short_signal = touched_upper and price < bb_up

    direction = "LONG" if long_signal else "SHORT" if short_signal else "NONE"
    reason = (
        f"BB[{bb_low:.0f}|{bb_mid:.0f}|{bb_up:.0f}] | RSI={rsi:.1f} | "
        f"{'Toque inferior → regresa' if long_signal else 'Toque superior → regresa' if short_signal else 'Sin señal'}"
    )

    # Score: RSI más extremo en vela previa = señal más fuerte
    if direction != "NONE":
        rsi_extreme = (RSI_OS - rsi_prev) / RSI_OS if long_signal else (rsi_prev - RSI_OB) / (100 - RSI_OB)
        score = round(min(55 + rsi_extreme * 40, 95), 1)
    else:
        score = 0.0

    return Signal(
        strategy  = "BTC-03 Bollinger + RSI",
        direction = direction,
        price     = round(price, 2),
        bb_upper  = round(bb_up, 2),
        bb_mid    = round(bb_mid, 2),
        bb_lower  = round(bb_low, 2),
        rsi       = round(rsi, 2),
        reason    = reason,
        score     = score,
    )
