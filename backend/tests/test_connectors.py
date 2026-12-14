"""
@date        2026-06-28
@area        tests
@reason      Verificar que BaseConnector, BinanceConnector y RateLimiter funcionan correctamente
@author      DataAxis
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.connectors.base import (
    Balance, BaseConnector, ConnectorStatus, OHLCV, OrderResult
)
from backend.connectors.binance import BinanceConnector
from backend.utils.rate_limiter import RateLimiter


# ── Implementación mínima para testear BaseConnector ─────────────────────────

class _MockConnector(BaseConnector):
    platform = "mock"

    async def connect(self):
        self._status = ConnectorStatus.CONNECTED

    async def disconnect(self):
        self._status = ConnectorStatus.DISCONNECTED

    async def fetch_data(self, symbol, interval, limit=100, from_ts=None, to_ts=None):
        return []

    async def place_order(self, symbol, side, quantity, order_type="MARKET", price=None):
        return OrderResult("ord_1", symbol, side, quantity, price or 0.0, "FILLED", 1000)

    async def cancel_order(self, symbol, order_id):
        return True

    async def get_balance(self):
        return [Balance("USDT", 1000.0, 0.0)]

    async def subscribe(self, symbol, callback):
        pass

    async def unsubscribe(self, symbol):
        pass


# ── BaseConnector ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_base_lifecycle():
    conn = _MockConnector("acc", "k", "s")
    assert conn.status == ConnectorStatus.DISCONNECTED
    await conn.connect()
    assert conn.status == ConnectorStatus.CONNECTED
    await conn.disconnect()
    assert conn.status == ConnectorStatus.DISCONNECTED


@pytest.mark.asyncio
async def test_base_context_manager():
    async with _MockConnector("acc", "k", "s") as conn:
        assert conn.status == ConnectorStatus.CONNECTED
    assert conn.status == ConnectorStatus.DISCONNECTED


def test_base_info():
    conn = _MockConnector("acc", "k", "s")
    info = conn.info
    assert info.platform   == "mock"
    assert info.account_id == "acc"
    assert info.status     == ConnectorStatus.DISCONNECTED


def test_balance_total():
    b = Balance("USDT", 500.0, 100.0)
    assert b.total == 600.0


# ── BinanceConnector ──────────────────────────────────────────────────────────

def test_binance_testnet_uses_testnet_urls(fast_rate_limiter):
    from backend.connectors.binance import BASE_REST, BASE_WS, TESTNET_REST, TESTNET_WS

    live = BinanceConnector(
        account_id="a", api_key="k", api_secret="s", rate_limiter=fast_rate_limiter,
    )
    testnet = BinanceConnector(
        account_id="a", api_key="k", api_secret="s", testnet=True, rate_limiter=fast_rate_limiter,
    )

    assert live._base_rest    == BASE_REST
    assert live._base_ws      == BASE_WS
    assert testnet._base_rest == TESTNET_REST
    assert testnet._base_ws   == TESTNET_WS


@pytest.mark.asyncio
async def test_binance_connect_success(binance, mock_get_response):
    with patch("aiohttp.ClientSession") as MockSession:
        session = MagicMock()
        session.get = MagicMock(return_value=mock_get_response({"totalWalletBalance": "1000"}))
        MockSession.return_value = session

        await binance.connect()

    assert binance.status == ConnectorStatus.CONNECTED


@pytest.mark.asyncio
async def test_binance_connect_error(binance):
    with patch("aiohttp.ClientSession") as MockSession:
        session = MagicMock()
        session.close = AsyncMock()   # connect() lo awaita en el except
        resp = AsyncMock()
        resp.raise_for_status = MagicMock(side_effect=Exception("401 Unauthorized"))
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=resp)
        cm.__aexit__  = AsyncMock(return_value=False)
        session.get   = MagicMock(return_value=cm)
        MockSession.return_value = session

        with pytest.raises(Exception, match="401"):
            await binance.connect()

    assert binance.status == ConnectorStatus.ERROR


@pytest.mark.asyncio
async def test_binance_fetch_data(binance, mock_get_response):
    raw = [[1717776000000, "67000.0", "68000.0", "66500.0", "67500.0", "150.5",
            1717776899999, "10100000.0", 500, "80.0", "5380000.0", "0"]]

    binance._session = MagicMock()
    binance._session.get = MagicMock(return_value=mock_get_response(raw))
    binance._status  = ConnectorStatus.CONNECTED

    ohlcvs = await binance.fetch_data("BTCUSDT", "15m", 1)

    assert len(ohlcvs)     == 1
    assert ohlcvs[0].open  == 67000.0
    assert ohlcvs[0].high  == 68000.0
    assert ohlcvs[0].close == 67500.0


@pytest.mark.asyncio
async def test_binance_get_balance(binance, mock_get_response):
    raw = [
        {"asset": "USDT", "balance": "1000.0", "availableBalance": "950.0"},
        {"asset": "BNB",  "balance": "0.0",    "availableBalance": "0.0"},
    ]
    binance._session = MagicMock()
    binance._session.get = MagicMock(return_value=mock_get_response(raw))
    binance._status  = ConnectorStatus.CONNECTED

    balances = await binance.get_balance()

    assert len(balances)     == 1   # BNB filtrado por balance=0
    assert balances[0].asset == "USDT"
    assert balances[0].free  == 950.0
    assert balances[0].total == 1000.0


# ── RateLimiter ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_rate_limiter_within_capacity():
    limiter = RateLimiter(capacity=5, refill_rate=100)
    for _ in range(5):
        await limiter.acquire()


@pytest.mark.asyncio
async def test_rate_limiter_refills():
    import asyncio
    limiter = RateLimiter(capacity=2, refill_rate=100)
    await limiter.acquire()
    await limiter.acquire()
    await asyncio.sleep(0.05)   # 5ms a 100/s → ~5 tokens recargados
    await limiter.acquire()     # no debe bloquearse
