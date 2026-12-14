"""
@date        2026-06-28
@area        strategy
@reason      El dry-run de estrategias no debe hacer llamadas reales a APIs externas
@summary     SandboxSession — mock de aiohttp.ClientSession con datos BTC/USDT ficticios
@author      DataAxis
"""
import json


_MOCK_KLINES = [
    [1717776000000 + i * 60000,
     str(67000 + i * 10), str(67100 + i * 10), str(66900 + i * 10),
     str(67050 + i * 10), str(100 + i),
     1717776059999 + i * 60000, "0", 50, "50", "0", "0"]
    for i in range(60)
]

_MOCK_TICKER = {"price": "67500.0"}


class _MockResponse:
    def __init__(self, data):
        self._data = data

    async def json(self):
        return self._data

    def raise_for_status(self):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass


class _MockGet:
    def __init__(self, url: str, **kwargs):
        self._url = url

    def __call__(self, url: str, **kwargs):
        return _MockGet(url)

    def __enter__(self):
        return _MockResponse(_MOCK_KLINES)

    def __exit__(self, *_):
        pass

    async def __aenter__(self):
        if "ticker" in self._url or "price" in self._url:
            return _MockResponse(_MOCK_TICKER)
        return _MockResponse(_MOCK_KLINES)

    async def __aexit__(self, *_):
        pass


class SandboxSession:
    """
    Drop-in replacement de aiohttp.ClientSession para el dry-run.
    Intercepta cualquier GET y retorna datos OHLCV ficticios válidos.
    """

    def get(self, url: str, **kwargs):
        return _MockGet(url)

    def post(self, url: str, **kwargs):
        return _MockResponse({})

    async def close(self):
        pass
