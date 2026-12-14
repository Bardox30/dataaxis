"""
@date        2026-06-28
@area        connector
@reason      Controlar el peso de requests para no exceder los límites de cada plataforma
@summary     Token-bucket rate limiter asyncio-safe; capacity=tokens máximos, refill_rate=tokens/seg
@author      DataAxis
"""
import asyncio
import time


class RateLimiter:
    def __init__(self, capacity: float, refill_rate: float):
        self._capacity    = capacity
        self._refill_rate = refill_rate
        self._tokens      = capacity
        self._last_refill = time.monotonic()
        self._lock        = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0) -> None:
        async with self._lock:
            now     = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens      = min(self._capacity, self._tokens + elapsed * self._refill_rate)
            self._last_refill = now

            if self._tokens >= tokens:
                self._tokens -= tokens
            else:
                wait = (tokens - self._tokens) / self._refill_rate
                self._tokens = 0.0
                await asyncio.sleep(wait)
