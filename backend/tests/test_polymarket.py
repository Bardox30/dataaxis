"""
@date        2026-07-05
@area        tests
@reason      Cobertura del conector Polymarket: lectura pública + trading autenticado
@author      DataAxis
"""
import asyncio

import aiohttp
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.connectors.base import ConnectorStatus
from backend.connectors.polymarket import PolymarketConnector, _fidelity_minutes


async def _async_iter(items):
    for item in items:
        yield item


@pytest.fixture
def readonly_connector():
    return PolymarketConnector(
        account_id = "0x1111111111111111111111111111111111111111",
        api_key    = "k",
        api_secret = "s",
    )


@pytest.fixture
def trading_connector():
    return PolymarketConnector(
        account_id     = "0x1111111111111111111111111111111111111111",
        api_key        = "k",
        api_secret     = "s",
        api_passphrase = "p",
        private_key    = "0x" + "11" * 32,
    )


def test_fidelity_minutes_mapping():
    assert _fidelity_minutes("1m")  == 1
    assert _fidelity_minutes("15m") == 15
    assert _fidelity_minutes("1h")  == 60
    assert _fidelity_minutes("1d")  == 1440
    assert _fidelity_minutes("desconocido") == 60


@pytest.mark.asyncio
async def test_connect_readonly_pings_public_api(readonly_connector, mock_get_response):
    with patch("aiohttp.ClientSession") as MockSession:
        session = MagicMock()
        session.get = MagicMock(return_value=mock_get_response({}))
        MockSession.return_value = session

        await readonly_connector.connect()

    assert readonly_connector.status == ConnectorStatus.CONNECTED
    assert readonly_connector._client is None


@pytest.mark.asyncio
async def test_connect_with_credentials_builds_clob_client(trading_connector):
    with patch("aiohttp.ClientSession") as MockSession, \
         patch("backend.connectors.polymarket.ClobClient.get_api_keys", return_value={"apiKeys": []}):
        MockSession.return_value = MagicMock()
        await trading_connector.connect()

    assert trading_connector.status == ConnectorStatus.CONNECTED
    assert trading_connector._client is not None


@pytest.mark.asyncio
async def test_connect_error_sets_status(trading_connector):
    with patch("aiohttp.ClientSession") as MockSession, \
         patch("backend.connectors.polymarket.ClobClient.get_api_keys", side_effect=Exception("401 unauthorized")):
        session = MagicMock()
        session.close = AsyncMock()
        MockSession.return_value = session

        with pytest.raises(Exception, match="401"):
            await trading_connector.connect()

    assert trading_connector.status == ConnectorStatus.ERROR


@pytest.mark.asyncio
async def test_fetch_data_parses_prices_history(readonly_connector, mock_get_response):
    history = {"history": [{"t": 1783180804, "p": 0.515}, {"t": 1783184404, "p": 0.52}]}
    readonly_connector._http = MagicMock()
    readonly_connector._http.get = MagicMock(return_value=mock_get_response(history))

    candles = await readonly_connector.fetch_data("some_token_id", "1h", limit=10)

    assert len(candles) == 2
    assert candles[0].timestamp == 1783180804 * 1000
    assert candles[0].open == candles[0].high == candles[0].low == candles[0].close == 0.515
    assert candles[0].volume == 0.0
    assert candles[1].close == 0.52


@pytest.mark.asyncio
async def test_fetch_data_sin_rango_manda_interval_max(readonly_connector, mock_get_response):
    """Regresión: sin from_ts/to_ts, Polymarket rechaza la petición (400) si falta 'interval' o startTs/endTs."""
    readonly_connector._http = MagicMock()
    readonly_connector._http.get = MagicMock(return_value=mock_get_response({"history": []}))

    await readonly_connector.fetch_data("token", "1h")

    _, kwargs = readonly_connector._http.get.call_args
    assert kwargs["params"]["interval"] == "max"
    assert "startTs" not in kwargs["params"]


@pytest.mark.asyncio
async def test_fetch_data_respects_limit(readonly_connector, mock_get_response):
    history = {"history": [{"t": i, "p": 0.5} for i in range(5)]}
    readonly_connector._http = MagicMock()
    readonly_connector._http.get = MagicMock(return_value=mock_get_response(history))

    candles = await readonly_connector.fetch_data("token", "1h", limit=2)

    assert len(candles) == 2


@pytest.mark.asyncio
async def test_get_balance_requires_client(readonly_connector):
    with pytest.raises(RuntimeError, match="solo lectura"):
        await readonly_connector.get_balance()


@pytest.mark.asyncio
async def test_get_balance_parses_usdc(trading_connector):
    trading_connector._client = MagicMock()
    trading_connector._client.get_balance_allowance = MagicMock(return_value={"balance": "5000000"})

    balances = await trading_connector.get_balance()

    assert len(balances) == 1
    assert balances[0].asset == "USDC"
    assert balances[0].free == 5.0


@pytest.mark.asyncio
async def test_place_order_requires_client(readonly_connector):
    with pytest.raises(RuntimeError, match="solo lectura"):
        await readonly_connector.place_order("token", "BUY", 10.0)


@pytest.mark.asyncio
async def test_place_order_uses_midpoint_when_no_price(trading_connector):
    trading_connector._client = MagicMock()
    trading_connector._client.create_and_post_order = MagicMock(
        return_value={"orderID": "abc123", "status": "matched"}
    )
    trading_connector._midpoint = AsyncMock(return_value=0.63)

    result = await trading_connector.place_order("token", "BUY", 10.0)

    trading_connector._midpoint.assert_awaited_once_with("token")
    assert result.order_id == "abc123"
    assert result.price == 0.63
    assert result.status == "matched"


@pytest.mark.asyncio
async def test_cancel_order_requires_client(readonly_connector):
    with pytest.raises(RuntimeError, match="solo lectura"):
        await readonly_connector.cancel_order("token", "order123")


@pytest.mark.asyncio
async def test_cancel_order_delegates_to_client(trading_connector):
    trading_connector._client = MagicMock()
    trading_connector._client.cancel = MagicMock(return_value={"canceled": ["order123"]})

    ok = await trading_connector.cancel_order("token", "order123")

    assert ok is True
    trading_connector._client.cancel.assert_called_once_with("order123")


@pytest.mark.asyncio
async def test_subscribe_and_unsubscribe_clear_ws_tasks(readonly_connector):
    _fake_ws, _fake_session, session_cm = _make_fake_ws([])

    with patch("aiohttp.ClientSession", return_value=session_cm):
        await readonly_connector.subscribe("token", AsyncMock())
        assert "token" in readonly_connector._ws_tasks

        await readonly_connector.unsubscribe("token")
        assert "token" not in readonly_connector._ws_tasks


def _make_fake_ws(messages):
    fake_ws = MagicMock()
    fake_ws.send_json = AsyncMock()
    fake_ws.__aiter__ = MagicMock(return_value=_async_iter(messages))

    ws_cm = MagicMock()
    ws_cm.__aenter__ = AsyncMock(return_value=fake_ws)
    ws_cm.__aexit__  = AsyncMock(return_value=False)

    fake_session = MagicMock()
    fake_session.ws_connect = MagicMock(return_value=ws_cm)

    session_cm = MagicMock()
    session_cm.__aenter__ = AsyncMock(return_value=fake_session)
    session_cm.__aexit__  = AsyncMock(return_value=False)
    return fake_ws, fake_session, session_cm


def _text_msg(payload):
    msg = MagicMock()
    msg.type = aiohttp.WSMsgType.TEXT
    msg.json = MagicMock(return_value=payload)
    return msg


@pytest.mark.asyncio
async def test_subscribe_dispatches_last_trade_price(readonly_connector):
    received = []

    async def callback(ohlcv):
        received.append(ohlcv)

    payload = {
        "event_type": "last_trade_price", "asset_id": "token", "price": "0.62",
        "size": "15.5", "timestamp": "1783260000000",
    }
    _fake_ws, _fake_session, session_cm = _make_fake_ws([_text_msg(payload)])

    with patch("aiohttp.ClientSession", return_value=session_cm):
        await readonly_connector.subscribe("token", callback)
        await asyncio.sleep(0.05)
        await readonly_connector.unsubscribe("token")

    assert len(received) == 1
    assert received[0].close == 0.62
    assert received[0].volume == 15.5
    assert received[0].timestamp == 1783260000000


@pytest.mark.asyncio
async def test_subscribe_ignores_other_events_and_assets(readonly_connector):
    received = []

    async def callback(ohlcv):
        received.append(ohlcv)

    messages = [
        _text_msg({"event_type": "book", "asset_id": "token"}),
        _text_msg({"event_type": "last_trade_price", "asset_id": "otro_token", "price": "0.1", "timestamp": "1"}),
    ]
    _fake_ws, _fake_session, session_cm = _make_fake_ws(messages)

    with patch("aiohttp.ClientSession", return_value=session_cm):
        await readonly_connector.subscribe("token", callback)
        await asyncio.sleep(0.05)
        await readonly_connector.unsubscribe("token")

    assert received == []


@pytest.mark.asyncio
async def test_subscribe_is_idempotent(readonly_connector):
    _fake_ws, _fake_session, session_cm = _make_fake_ws([])

    with patch("aiohttp.ClientSession", return_value=session_cm):
        await readonly_connector.subscribe("token", AsyncMock())
        first_task = readonly_connector._ws_tasks["token"]
        await readonly_connector.subscribe("token", AsyncMock())

        assert readonly_connector._ws_tasks["token"] is first_task
        await readonly_connector.unsubscribe("token")


@pytest.mark.asyncio
async def test_unsubscribe_without_subscription_is_noop(readonly_connector):
    await readonly_connector.unsubscribe("nunca_suscrito")  # no debe lanzar


@pytest.mark.asyncio
async def test_disconnect_clears_client(trading_connector):
    trading_connector._http = AsyncMock()
    trading_connector._client = MagicMock()

    await trading_connector.disconnect()

    assert trading_connector._client is None
    assert trading_connector.status == ConnectorStatus.DISCONNECTED
