"""
@date        2026-07-05
@area        tests
@reason      Cobertura de backend/analytics/live_price.py
@author      DataAxis
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.analytics.live_price import get_latest_price, get_price_at


def _mock_session(status, payload):
    resp = AsyncMock()
    resp.status = status
    resp.json = AsyncMock(return_value=payload)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=resp)
    cm.__aexit__  = AsyncMock(return_value=False)
    session = MagicMock()
    session.get = MagicMock(return_value=cm)
    return session


@pytest.mark.asyncio
async def test_get_latest_price_parses_response():
    session = _mock_session(200, {"price": "62741.00", "symbol": "BTCUSDT"})
    assert await get_latest_price(session, "BTCUSDT") == 62741.00


@pytest.mark.asyncio
async def test_get_latest_price_returns_none_on_error():
    session = _mock_session(500, {})
    assert await get_latest_price(session, "BTCUSDT") is None


@pytest.mark.asyncio
async def test_get_price_at_takes_open_of_first_candle():
    payload = [[1783281000000, "62700.50", "62710.0", "62690.0", "62705.0", "10.5"]]
    session = _mock_session(200, payload)
    assert await get_price_at(session, "BTCUSDT", 1783281000000) == 62700.50


@pytest.mark.asyncio
async def test_get_price_at_returns_none_when_empty():
    session = _mock_session(200, [])
    assert await get_price_at(session, "BTCUSDT", 1783281000000) is None


@pytest.mark.asyncio
async def test_get_price_at_returns_none_on_error():
    session = _mock_session(400, {})
    assert await get_price_at(session, "BTCUSDT", 1783281000000) is None
