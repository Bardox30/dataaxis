"""
@date        2026-06-29
@area        backtesting
@reason      Las estrategias hacen HTTP calls reales; en backtest deben recibir datos históricos sin look-ahead
@summary     HistoricalSession — drop-in de aiohttp.ClientSession que sirve slices de candles hasta current_idx
@author      DataAxis
"""


class _Response:
    """Simula la respuesta de aiohttp para el motor de backtesting."""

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


class HistoricalSession:
    """
    Intercepta GET a /klines y retorna la porción histórica de candles
    hasta current_idx (inclusive), respetando el parámetro 'limit' de la request.

    Cualquier otra URL recibe una lista vacía (no error) para no romper
    estrategias que consulten endpoints secundarios.
    """

    def __init__(self, candles: list[list], current_idx: int):
        self._candles     = candles
        self._current_idx = current_idx

    def get(self, url: str, params=None, **kwargs):
        p     = params or {}
        limit = int(p.get("limit", 500))
        start = max(0, self._current_idx - limit + 1)
        data  = self._candles[start: self._current_idx + 1]
        return _Response(data)

    def post(self, *args, **kwargs):
        return _Response({})

    async def close(self):
        pass
