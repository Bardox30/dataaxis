"""
@date        2026-07-05
@area        tests
@reason      Cobertura de backend/analytics/live_tracker.py — historial de la ronda en vivo
@author      DataAxis
"""
from unittest.mock import AsyncMock, patch

import pytest

from backend.analytics.live_tracker import MAX_POINTS, LiveRoundTracker


def test_get_history_empty_by_default():
    tracker = LiveRoundTracker()
    assert tracker.get_history("btc") == []


@pytest.mark.asyncio
async def test_poll_one_appends_point():
    tracker = LiveRoundTracker()
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-100"), \
         patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62000.0)), \
         patch("backend.analytics.live_tracker.time.time", return_value=1000.0):
        await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")

    history = tracker.get_history("btc")
    assert len(history) == 1
    assert history[0] == {"time": 1000, "value": 62000.0}


@pytest.mark.asyncio
async def test_poll_one_ignores_none_price():
    tracker = LiveRoundTracker()
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-100"), \
         patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=None)):
        await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")

    assert tracker.get_history("btc") == []


@pytest.mark.asyncio
async def test_poll_one_same_second_updates_last_point_instead_of_duplicating():
    """El eje de tiempo del gráfico es en segundos enteros: dos puntos con el mismo
    timestamp romperían el chart. Dos pedidos que caen en el mismo segundo deben
    actualizar el último punto, no agregar uno nuevo con tiempo duplicado."""
    tracker = LiveRoundTracker()
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-100"), \
         patch("backend.analytics.live_tracker.time.time", return_value=1000.4):
        with patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62000.0)):
            await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")
        with patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62005.0)):
            await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")

    history = tracker.get_history("btc")
    assert len(history) == 1
    assert history[0] == {"time": 1000, "value": 62005.0}   # se quedó con el último valor


@pytest.mark.asyncio
async def test_poll_one_different_second_appends_new_point():
    tracker = LiveRoundTracker()
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-100"):
        with patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62000.0)), \
             patch("backend.analytics.live_tracker.time.time", return_value=1000.0):
            await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")
        with patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62010.0)), \
             patch("backend.analytics.live_tracker.time.time", return_value=1001.0):
            await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")

    history = tracker.get_history("btc")
    assert len(history) == 2
    assert history[0]["time"] == 1000
    assert history[1]["time"] == 1001


@pytest.mark.asyncio
async def test_poll_one_resets_history_on_new_round():
    tracker = LiveRoundTracker()
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-100"), \
         patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62000.0)):
        with patch("backend.analytics.live_tracker.time.time", return_value=1000.0):
            await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")
        with patch("backend.analytics.live_tracker.time.time", return_value=1001.0):
            await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")
    assert len(tracker.get_history("btc")) == 2

    # cambia el slug (ronda nueva) -> se reinicia el historial, no se acumula con la ronda vieja
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-400"), \
         patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=62100.0)), \
         patch("backend.analytics.live_tracker.time.time", return_value=1002.0):
        await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")

    history = tracker.get_history("btc")
    assert len(history) == 1
    assert history[0]["value"] == 62100.0


@pytest.mark.asyncio
async def test_poll_one_caps_max_points():
    tracker = LiveRoundTracker()
    with patch("backend.analytics.live_tracker.updown_mod.current_round_slug", return_value="btc-updown-5m-100"), \
         patch("backend.analytics.live_tracker.live_price_mod.get_latest_price", AsyncMock(return_value=1.0)):
        for i in range(MAX_POINTS + 50):
            with patch("backend.analytics.live_tracker.time.time", return_value=1000.0 + i):
                await tracker._poll_one(session=None, asset="btc", symbol="BTCUSDT")

    assert len(tracker.get_history("btc")) == MAX_POINTS


def test_get_history_keeps_assets_independent():
    tracker = LiveRoundTracker()
    tracker._history["btc"] = [{"time": 1, "value": 1.0}]
    assert tracker.get_history("eth") == []
    assert tracker.get_history("BTC") == [{"time": 1, "value": 1.0}]  # case-insensitive


@pytest.mark.asyncio
async def test_stop_without_start_is_noop():
    tracker = LiveRoundTracker()
    await tracker.stop()  # no debe lanzar
