"""
btc_04_vwap_ema.py
------------------
Estrategia : VWAP + EMA 9
Mercado    : BTC/USDT Futuros
API        : Binance Futures
Lógica     : VWAP como soporte/resistencia institucional.
             EMA 9 como filtro de impulso inmediato.
             Retroceso al VWAP + vela de rechazo + EMA apunta en dirección → señal.
"""

import aiohttp
from dataclasses import dataclass
from typing import Optional

BINANCE_API   = "https://fapi.binance.com"
SYMBOL        = "BTCUSDT"
INTERVAL      = "15m"
LIMIT         = 96
EMA_LEN       = 9
VWAP_ZONE_PCT = 0.0015


@dataclass
class Signal:
    strategy:  str
    direction: str
    price:     float
    vwap:      float
    ema:       float
    reason:    str
    score:     float = 0.0


def _ema(values: list[float], period: int) -> list[float]:
    k = 2 / (period + 1)
    r = [values[0]]
    for v in values[1:]:
        r.append(v * k + r[-1] * (1 - k))
    return r


def _vwap(highs, lows, closes, volumes) -> list[float]:
    cum_tp, cum_v = 0.0, 0.0
    result = []
    for h, l, c, v in zip(highs, lows, closes, volumes):
        tp = (h + l + c) / 3
        cum_tp += tp * v
        cum_v  += v
        result.append(cum_tp / cum_v if cum_v else c)
    return result


def _bull_rejection(o, h, l, c) -> bool:
    body  = abs(c - o)
    lower = o - l if c > o else c - l
    return c > o and lower > body * 0.5


def _bear_rejection(o, h, l, c) -> bool:
    body  = abs(c - o)
    upper = h - o if c < o else h - c
    return c < o and upper > body * 0.5


async def _klines(session: aiohttp.ClientSession) -> list[list]:
    params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": LIMIT}
    async with session.get(f"{BINANCE_API}/fapi/v1/klines", params=params) as r:
        r.raise_for_status()
        return await r.json()


async def get_signal(session: aiohttp.ClientSession) -> Optional[Signal]:
    klines  = await _klines(session)
    opens   = [float(k[1]) for k in klines]
    highs   = [float(k[2]) for k in klines]
    lows    = [float(k[3]) for k in klines]
    closes  = [float(k[4]) for k in klines]
    volumes = [float(k[5]) for k in klines]

    ema_vals  = _ema(closes, EMA_LEN)
    vwap_vals = _vwap(highs, lows, closes, volumes)

    price     = closes[-1]
    ema_now   = ema_vals[-1]
    ema_prev  = ema_vals[-2]
    vwap      = vwap_vals[-1]
    vwap_prev = vwap_vals[-2]

    near_prev = abs(closes[-2] - vwap_prev) / vwap_prev <= VWAP_ZONE_PCT
    ema_up    = ema_now > ema_prev
    ema_down  = ema_now < ema_prev
    bull_rej  = _bull_rejection(opens[-1], highs[-1], lows[-1], closes[-1])
    bear_rej  = _bear_rejection(opens[-1], highs[-1], lows[-1], closes[-1])

    long_signal  = price > vwap and near_prev and bull_rej and ema_up
    short_signal = price < vwap and near_prev and bear_rej and ema_down

    direction = "LONG" if long_signal else "SHORT" if short_signal else "NONE"
    reason = (
        f"VWAP={vwap:.1f} | EMA{EMA_LEN}={ema_now:.1f} {'↑' if ema_up else '↓'} | "
        f"Zona VWAP prev={'Sí' if near_prev else 'No'} | "
        f"Rechazo={'alcista' if bull_rej else 'bajista' if bear_rej else 'ninguno'}"
    )

    # Score: qué tan cerca estuvo del VWAP + fuerza de la mecha de rechazo
    if direction != "NONE":
        proximity = 1.0 - (abs(closes[-2] - vwap_prev) / vwap_prev) / VWAP_ZONE_PCT
        body      = abs(closes[-1] - opens[-1])
        wick      = (opens[-1] - lows[-1]) if long_signal else (highs[-1] - opens[-1])
        wick_ratio = min(wick / body if body > 0 else 1.0, 3.0) / 3.0
        score = round(min(50 + proximity * 25 + wick_ratio * 20, 95), 1)
    else:
        score = 0.0

    return Signal(
        strategy  = "BTC-04 VWAP + EMA",
        direction = direction,
        price     = round(price, 2),
        vwap      = round(vwap, 2),
        ema       = round(ema_now, 2),
        reason    = reason,
        score     = score,
    )
