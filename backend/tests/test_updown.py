"""
@date        2026-07-05
@area        tests
@reason      Cobertura de backend/analytics/updown.py — panel de Observabilidad
@author      DataAxis
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.analytics.updown import (
    WINDOW_SEC,
    candidate_slugs,
    current_round_slug,
    current_window_ts,
    fetch_round,
    get_updown_results,
    parse_resolution,
    summarize,
)


def test_current_window_ts_rounds_up_to_next_5min():
    # 12:00:00 exacto -> siguiente ventana es 12:05:00
    now = 1783270800  # múltiplo exacto de 300
    assert current_window_ts(now) == now + WINDOW_SEC

    # un segundo antes del cierre de ventana -> redondea a esa misma ventana
    assert current_window_ts(now - 1) == now


def test_candidate_slugs_covers_range():
    since = 1783270000
    until = 1783270000 + 3 * WINDOW_SEC
    slugs = candidate_slugs("btc", since, until)

    assert len(slugs) >= 3
    assert all(s.startswith("btc-updown-5m-") for _, s in slugs)
    # orden ascendente
    timestamps = [ts for ts, _ in slugs]
    assert timestamps == sorted(timestamps)


def test_candidate_slugs_lowercases_asset():
    _, slug = candidate_slugs("BTC", 1783270000, 1783270300)[0]
    assert slug.startswith("btc-updown-5m-")


class TestParseResolution:
    def test_not_closed_returns_none(self):
        assert parse_resolution({"closed": False, "markets": [{"outcomePrices": ["1", "0"]}]}) is None

    def test_no_markets_returns_none(self):
        assert parse_resolution({"closed": True, "markets": []}) is None

    def test_up_wins(self):
        event = {"closed": True, "markets": [{"outcomePrices": ["1", "0"]}]}
        assert parse_resolution(event) == "UP"

    def test_down_wins(self):
        event = {"closed": True, "markets": [{"outcomePrices": ["0", "1"]}]}
        assert parse_resolution(event) == "DOWN"

    def test_outcome_prices_as_json_string(self):
        event = {"closed": True, "markets": [{"outcomePrices": '["1", "0"]'}]}
        assert parse_resolution(event) == "UP"

    def test_ambiguous_prices_returns_none(self):
        # cerrado pero sin resolver del todo (no debería pasar en la práctica, pero es defensivo)
        event = {"closed": True, "markets": [{"outcomePrices": ["0.5", "0.5"]}]}
        assert parse_resolution(event) is None

    def test_invalid_price_sum_returns_none(self):
        event = {"closed": True, "markets": [{"outcomePrices": ["2", "3"]}]}
        assert parse_resolution(event) is None

    def test_non_numeric_prices_returns_none(self):
        event = {"closed": True, "markets": [{"outcomePrices": ["abc", "def"]}]}
        assert parse_resolution(event) is None

    def test_empty_event_returns_none(self):
        assert parse_resolution({}) is None
        assert parse_resolution(None) is None


def test_summarize_counts_correctly():
    results = [
        {"winner": "UP"}, {"winner": "UP"}, {"winner": "DOWN"}, {"winner": None},
    ]
    summary = summarize(results)
    assert summary == {"up_wins": 2, "down_wins": 1, "pending": 1, "total": 4}


def _mock_session_with_events(events_by_slug: dict):
    def _get(url, params=None):
        slug = params["slug"]
        event = events_by_slug.get(slug)
        resp = AsyncMock()
        resp.status = 200 if event is not None else 404
        resp.json = AsyncMock(return_value=[event] if event else [])
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=resp)
        cm.__aexit__  = AsyncMock(return_value=False)
        return cm

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


@pytest.mark.asyncio
async def test_get_updown_results_parses_and_sorts():
    since = 1783270000
    ts1 = (since // WINDOW_SEC + 1) * WINDOW_SEC
    ts2 = ts1 + WINDOW_SEC

    events = {
        f"btc-updown-5m-{ts1}": {
            "closed": True, "title": "Bitcoin Up or Down - ronda 1",
            "markets": [{"outcomePrices": ["1", "0"]}],
        },
        f"btc-updown-5m-{ts2}": {
            "closed": False, "title": "Bitcoin Up or Down - ronda 2",
            "markets": [{"outcomePrices": ["0.4", "0.6"]}],
        },
    }
    session = _mock_session_with_events(events)

    results = await get_updown_results(session, "btc", since, ts2)

    assert len(results) == 2
    assert results[0]["winner"] == "UP"
    assert results[0]["asset"] == "BTC"
    assert results[1]["winner"] is None
    assert results[1]["closed"] is False
    # orden ascendente por resolve_ts
    assert results[0]["resolve_ts"] < results[1]["resolve_ts"]


@pytest.mark.asyncio
async def test_get_updown_results_skips_missing_events():
    since = 1783280000
    until = since + WINDOW_SEC
    session = _mock_session_with_events({})  # ningún evento existe

    results = await get_updown_results(session, "btc", since, until)

    assert results == []


def test_current_round_slug_matches_pattern():
    slug = current_round_slug("BTC", now=1783270000)
    assert slug.startswith("btc-updown-5m-")
    assert slug == f"btc-updown-5m-{current_window_ts(1783270000)}"


@pytest.mark.asyncio
async def test_fetch_round_active_returns_live_prices():
    slug = "btc-updown-5m-1783270500"
    events = {slug: {
        "closed": False, "title": "Bitcoin Up or Down - ronda activa",
        "markets": [{"outcomePrices": ["0.42", "0.58"]}],
    }}
    session = _mock_session_with_events(events)

    round_info = await fetch_round(session, slug)

    assert round_info["closed"] is False
    assert round_info["winner"] is None
    assert round_info["up_price"] == 0.42
    assert round_info["down_price"] == 0.58
    assert round_info["question"] == "Bitcoin Up or Down - ronda activa"


@pytest.mark.asyncio
async def test_fetch_round_resolved_returns_winner():
    slug = "btc-updown-5m-1783270200"
    events = {slug: {
        "closed": True, "title": "Bitcoin Up or Down - ronda cerrada",
        "markets": [{"outcomePrices": ["1", "0"]}],
    }}
    session = _mock_session_with_events(events)

    round_info = await fetch_round(session, slug)

    assert round_info["closed"] is True
    assert round_info["winner"] == "UP"


@pytest.mark.asyncio
async def test_fetch_round_missing_returns_none():
    session = _mock_session_with_events({})
    assert await fetch_round(session, "btc-updown-5m-999999999") is None
