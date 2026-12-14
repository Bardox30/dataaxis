"""
@date        2026-07-05
@area        tests
@reason      Cobertura de backend/analytics/trades.py — feed de actividad de Polymarket
@author      DataAxis
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.analytics.trades import fetch_trades, filter_since, to_feed_item

RAW_TRADE = {
    "proxyWallet": "0xabc123",
    "side": "BUY",
    "asset": "12345",
    "conditionId": "0xdef456",
    "size": 100.0,
    "price": 0.65,
    "timestamp": 1783270000,
    "title": "Bitcoin Up or Down - July 5",
    "slug": "btc-updown-5m-1783270000",
    "eventSlug": "btc-updown-5m-1783270000",
    "outcome": "Up",
    "pseudonym": "Big-Whale",
    "name": "0xabc123-999",
    "transactionHash": "0xhash",
}


def test_to_feed_item_computes_usd_value():
    item = to_feed_item(RAW_TRADE)
    assert item["usd_value"] == 65.0
    assert item["side"] == "BUY"
    assert item["trader_name"] == "Big-Whale"
    assert item["timestamp"] == 1783270000 * 1000
    assert item["event_slug"] == "btc-updown-5m-1783270000"


def test_to_feed_item_falls_back_to_name_without_pseudonym():
    trade = {**RAW_TRADE}
    del trade["pseudonym"]
    item = to_feed_item(trade)
    assert item["trader_name"] == "0xabc123-999"


def test_to_feed_item_falls_back_to_slug_without_event_slug():
    trade = {**RAW_TRADE}
    del trade["eventSlug"]
    item = to_feed_item(trade)
    assert item["event_slug"] == "btc-updown-5m-1783270000"


def test_filter_since_excludes_older_trades():
    trades = [
        {"timestamp": 1000}, {"timestamp": 2000}, {"timestamp": 3000},
    ]
    assert filter_since(trades, 2000) == [{"timestamp": 2000}, {"timestamp": 3000}]


def _mock_session(response_json):
    resp = AsyncMock()
    resp.raise_for_status = MagicMock()
    resp.json = AsyncMock(return_value=response_json)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=resp)
    cm.__aexit__  = AsyncMock(return_value=False)

    session = MagicMock()
    session.get = MagicMock(return_value=cm)
    return session, cm


@pytest.mark.asyncio
async def test_fetch_trades_passes_whale_filter_params():
    session, _ = _mock_session([RAW_TRADE])

    await fetch_trades(session, market="0xdef456", side="buy", min_usd=1000, limit=50)

    _, kwargs = session.get.call_args
    params = kwargs["params"]
    assert params["market"] == "0xdef456"
    assert params["side"] == "BUY"
    assert params["filterType"] == "CASH"
    assert params["filterAmount"] == 1000
    assert params["limit"] == 50


@pytest.mark.asyncio
async def test_fetch_trades_omits_optional_filters():
    session, _ = _mock_session([])

    await fetch_trades(session)

    _, kwargs = session.get.call_args
    params = kwargs["params"]
    assert "market" not in params
    assert "side" not in params
    assert "filterType" not in params


@pytest.mark.asyncio
async def test_fetch_trades_returns_raw_json():
    session, _ = _mock_session([RAW_TRADE])
    result = await fetch_trades(session)
    assert result == [RAW_TRADE]
