"""
btc_05_squeeze_breakout.py
--------------------------
Estrategia : Squeeze Breakout (Bollinger + Keltner + EMA 50 + Volumen)
Mercado    : BTC/USDT Futuros
API        : Binance Futures
Lógica     : BB dentro de Keltner = squeeze (volatilidad comprimida).
             Cuando se libera con volumen expandido y precio sobre/bajo EMA50 → señal.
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
KC_LEN      = 20
KC_MULT     = 1.5
ATR_LEN     = 14
EMA_LEN     = 50
VOL_LEN     = 20
VOL_MULT    = 1.4


@dataclass
class Signal:
    strategy:         str
    direction:        str
    price:            float
    squeeze_released: bool
    ema:              float
    vol_ratio:        float
    reason:           str
    score:            float = 0.0


def _ema(values: list[float], period: int) -> list[float]:
    k = 2 / (period + 1)
    r = [values[0]]
    for v in values[1:]:
        r.append(v * k + r[-1] * (1 - k))
    return r


def _atr(highs, lows, closes, period) -> list[float]:
    trs = [highs[0] - lows[0]]
    for i in range(1, len(closes)):
        trs.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
    atrs = [sum(trs[:period]) / period]
    for i in range(period, len(trs)):
        atrs.append((atrs[-1] * (period - 1) + trs[i]) / period)
    return atrs


def _bollinger(closes, period, mult):
    ups, lows = [], []
    for i in range(period - 1, len(closes)):
        w   = closes[i - period + 1: i + 1]
        mid = sum(w) / period
        std = statistics.stdev(w)
        ups.append(mid + mult * std)
        lows.append(mid - mult * std)
    return ups, lows


def _sma(values, period) -> list[float]:
    return [sum(values[i-period+1:i+1]) / period for i in range(period-1, len(values))]


async def _klines(session: aiohttp.ClientSession) -> list[list]:
    params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": LIMIT}
    async with session.get(f"{BINANCE_API}/fapi/v1/klines", params=params) as r:
        r.raise_for_status()
        return await r.json()


async def get_signal(session: aiohttp.ClientSession) -> Optional[Signal]:
    klines  = await _klines(session)
    highs   = [float(k[2]) for k in klines]
    lows    = [float(k[3]) for k in klines]
    closes  = [float(k[4]) for k in klines]
    volumes = [float(k[5]) for k in klines]

    bb_up, bb_low = _bollinger(closes, BB_LEN, BB_STD)
    atr_vals      = _atr(highs, lows, closes, ATR_LEN)
    kc_mid        = _ema(closes, KC_LEN)
    ema50         = _ema(closes, EMA_LEN)
    vol_sma       = _sma(volumes, VOL_LEN)

    n = min(len(bb_up), len(atr_vals), len(kc_mid))
    kc_up  = [kc_mid[-n+i] + KC_MULT * atr_vals[-n+i] for i in range(n)]
    kc_low = [kc_mid[-n+i] - KC_MULT * atr_vals[-n+i] for i in range(n)]
    bb_up  = bb_up[-n:]
    bb_low = bb_low[-n:]

    sq_now  = bb_up[-1] < kc_up[-1] and bb_low[-1] > kc_low[-1]
    sq_prev = bb_up[-2] < kc_up[-2] and bb_low[-2] > kc_low[-2]
    released = sq_prev and not sq_now

    price     = closes[-1]
    ema       = ema50[-1]
    vol_ratio = volumes[-1] / vol_sma[-1] if vol_sma[-1] > 0 else 0

    long_signal  = released and price > ema and vol_ratio >= VOL_MULT
    short_signal = released and price < ema and vol_ratio >= VOL_MULT

    direction = "LONG" if long_signal else "SHORT" if short_signal else "NONE"
    reason = (
        f"Squeeze={'liberado' if released else 'activo' if sq_now else 'inactivo'} | "
        f"EMA{EMA_LEN}={ema:.1f} | Vol={vol_ratio:.1f}×"
    )

    # Score: volumen más alto + precio más alejado de EMA = breakout más fuerte
    if direction != "NONE":
        vol_score   = min((vol_ratio - VOL_MULT) / 2.0, 1.0) * 40
        price_dist  = abs(price - ema) / ema * 100
        dist_score  = min(price_dist / 1.0, 1.0) * 30
        score = round(min(30 + vol_score + dist_score, 95), 1)
    else:
        score = 0.0

    return Signal(
        strategy         = "BTC-05 Squeeze Breakout",
        direction        = direction,
        price            = round(price, 2),
        squeeze_released = released,
        ema              = round(ema, 2),
        vol_ratio        = round(vol_ratio, 2),
        reason           = reason,
        score            = score,
    )
