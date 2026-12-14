"""
@date        2026-06-28
@area        tests
@reason      Fixtures compartidas entre todos los tests
@author      DataAxis
"""
import pytest
from unittest.mock import AsyncMock, MagicMock

from backend.connectors.base import ConnectorStatus, OHLCV, OrderResult, Balance
from backend.connectors.binance import BinanceConnector
from backend.utils.rate_limiter import RateLimiter

MOCK_KLINES = [
    [
        1717776000000, "67000.0", "68000.0", "66500.0", "67500.0", "150.5",
        1717776899999, "10100000.0", 500, "80.0", "5380000.0", "0"
    ]
]

MOCK_ACCOUNT = {
    "totalWalletBalance": "1000",
    "availableBalance": "1000",
    "assets": [],
    "positions": [],
}

MOCK_BALANCE = [
    {"asset": "USDT", "balance": "1000.0", "availableBalance": "950.0"},
]


@pytest.fixture
def fast_rate_limiter():
    return RateLimiter(capacity=100, refill_rate=100)


@pytest.fixture
def binance(fast_rate_limiter):
    return BinanceConnector(
        account_id   = "test_account",
        api_key      = "test_api_key",
        api_secret   = "test_api_secret_32chars_padding!!",
        rate_limiter = fast_rate_limiter,
    )


@pytest.fixture
def mock_get_response():
    def _make(data):
        resp = AsyncMock()
        resp.json = AsyncMock(return_value=data)
        resp.raise_for_status = MagicMock()
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=resp)
        cm.__aexit__  = AsyncMock(return_value=False)
        return cm
    return _make
