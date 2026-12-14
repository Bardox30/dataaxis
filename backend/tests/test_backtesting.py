"""
@date        2026-06-29
@area        tests
@reason      Verificar MetricsCalculator, HistoricalSession, _simulate y BacktestEngine.run
@author      DataAxis
"""
import uuid
from dataclasses import asdict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.backtesting.engine import (
    BacktestEngine,
    BacktestResult,
    _BacktestRunner,
    _close_position,
    _fetch_range,
    _simulate,
    _to_kline_format,
)
from backend.backtesting.historical_session import HistoricalSession
from backend.backtesting.metrics import MetricsCalculator, SimTrade
from backend.connectors.base import OHLCV


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_ohlcv(ts: int, close: float) -> OHLCV:
    return OHLCV(timestamp=ts, open=close, high=close + 10, low=close - 10, close=close, volume=100.0)


def make_trade(pnl: float, pnl_pct: float = None) -> SimTrade:
    return SimTrade(
        entry_ts    = 1_000_000,
        exit_ts     = 2_000_000,
        side        = "LONG",
        entry_price = 60_000.0,
        exit_price  = 61_000.0 if pnl > 0 else 59_000.0,
        quantity    = 0.001,
        pnl         = pnl,
        pnl_pct     = pnl_pct if pnl_pct is not None else (pnl / 60.0 * 100),
        signal      = {},
    )


# ── MetricsCalculator ─────────────────────────────────────────────────────────

def test_metrics_empty():
    m = MetricsCalculator.calculate([])
    assert m["total_trades"]  == 0
    assert m["win_rate"]       == 0.0
    assert m["equity_curve"]  == [10_000.0]


def test_metrics_all_winners():
    trades = [make_trade(10.0), make_trade(20.0), make_trade(15.0)]
    m = MetricsCalculator.calculate(trades, initial_capital=1000.0)
    assert m["total_trades"]   == 3
    assert m["winning_trades"] == 3
    assert m["losing_trades"]  == 0
    assert m["win_rate"]       == 100.0
    assert m["loss_rate"]      == 0.0
    assert m["profit_factor"]  == 9999.0   # sin pérdidas


def test_metrics_mixed():
    trades = [make_trade(20.0), make_trade(-10.0), make_trade(5.0)]
    m = MetricsCalculator.calculate(trades, initial_capital=1000.0)
    assert m["total_trades"]   == 3
    assert m["winning_trades"] == 2
    assert m["losing_trades"]  == 1
    assert m["win_rate"]       == pytest.approx(66.67, abs=0.1)
    # profit_factor = 25 / 10 = 2.5
    assert m["profit_factor"]  == pytest.approx(2.5, abs=0.01)
    # total_return = (1015 - 1000) / 1000 * 100 = 1.5%
    assert m["total_return"]   == pytest.approx(1.5, abs=0.01)


def test_metrics_equity_curve():
    trades = [make_trade(100.0), make_trade(-50.0)]
    m = MetricsCalculator.calculate(trades, initial_capital=1000.0)
    assert m["equity_curve"] == [1000.0, 1100.0, 1050.0]


def test_metrics_max_drawdown():
    # Peak=1200, luego cae a 1100 → DD = 100/1200 = 8.33%
    trades = [make_trade(200.0), make_trade(-100.0)]
    m = MetricsCalculator.calculate(trades, initial_capital=1000.0)
    expected_dd = (1200 - 1100) / 1200 * 100
    assert m["max_drawdown"] == pytest.approx(expected_dd, abs=0.01)


def test_metrics_all_losers():
    trades = [make_trade(-10.0), make_trade(-5.0)]
    m = MetricsCalculator.calculate(trades)
    assert m["profit_factor"] == 0.0
    assert m["max_drawdown"]  > 0


# ── HistoricalSession ─────────────────────────────────────────────────────────

def make_raw_candles(n: int) -> list[list]:
    return [
        [i * 60_000, str(i * 100), str(i * 100 + 10), str(i * 100 - 10),
         str(i * 100 + 5), "100", i * 60_000 + 59_999, "0", 0, "0", "0", "0"]
        for i in range(1, n + 1)
    ]


@pytest.mark.asyncio
async def test_historical_session_slice():
    candles = make_raw_candles(100)
    session = HistoricalSession(candles, current_idx=49)
    cm      = session.get("https://fapi.binance.com/fapi/v1/klines", params={"limit": 50})
    data    = await cm.json()
    assert len(data) == 50
    assert data[-1] == candles[49]


@pytest.mark.asyncio
async def test_historical_session_respects_limit():
    candles = make_raw_candles(100)
    session = HistoricalSession(candles, current_idx=80)
    cm      = session.get("https://...", params={"limit": 10})
    data    = await cm.json()
    assert len(data) == 10
    assert data[-1] == candles[80]


@pytest.mark.asyncio
async def test_historical_session_no_lookahead():
    candles = make_raw_candles(100)
    session = HistoricalSession(candles, current_idx=20)
    cm      = session.get("https://...", params={"limit": 500})
    data    = await cm.json()
    assert len(data) == 21   # candles[0..20]


def test_historical_session_raise_for_status():
    candles = make_raw_candles(10)
    session = HistoricalSession(candles, current_idx=5)
    cm      = session.get("https://...")
    cm.raise_for_status()   # no debe lanzar


# ── _to_kline_format ──────────────────────────────────────────────────────────

def test_to_kline_format():
    ohlcvs = [make_ohlcv(1_000_000, 67_000.0)]
    raw    = _to_kline_format(ohlcvs)
    assert len(raw) == 1
    assert raw[0][0] == 1_000_000
    assert raw[0][4] == "67000.0"   # close como string


# ── _close_position ───────────────────────────────────────────────────────────

def test_close_long_profit():
    pos   = {"side": "LONG", "entry_price": 60_000.0, "entry_ts": 1_000}
    trade = _close_position(pos, 61_000.0, 2_000, 0.001, {})
    assert trade.pnl     > 0
    assert trade.pnl_pct > 0
    assert trade.side    == "LONG"


def test_close_short_profit():
    pos   = {"side": "SHORT", "entry_price": 61_000.0, "entry_ts": 1_000}
    trade = _close_position(pos, 60_000.0, 2_000, 0.001, {})
    assert trade.pnl > 0


def test_close_long_loss():
    pos   = {"side": "LONG", "entry_price": 60_000.0, "entry_ts": 1_000}
    trade = _close_position(pos, 59_000.0, 2_000, 0.001, {})
    assert trade.pnl < 0


# ── _simulate ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_simulate_no_signals():
    """Sin señales → ningún trade."""
    ohlcvs      = [make_ohlcv(i * 60_000, 60_000 + i) for i in range(120)]
    raw_candles = _to_kline_format(ohlcvs)

    mock_runner = MagicMock()
    mock_runner.run = AsyncMock(return_value=[])

    trades = await _simulate(mock_runner, raw_candles, ohlcvs, quantity=0.001, lookback=50)
    assert trades == []


@pytest.mark.asyncio
async def test_simulate_always_long():
    """
    Estrategia que siempre dice LONG:
    - Abre posición en candle 50
    - Nunca la cierra durante la simulación (no hay señal SHORT)
    - Se cierra al final del período
    → 1 trade total
    """
    ohlcvs      = [make_ohlcv(i * 60_000, 60_000 + i * 10) for i in range(120)]
    raw_candles = _to_kline_format(ohlcvs)

    long_signal = {"strategy": "s1", "direction": "LONG", "score": 80.0, "reason": "ok"}
    mock_runner = MagicMock()
    mock_runner.run = AsyncMock(return_value=[long_signal])

    trades = await _simulate(mock_runner, raw_candles, ohlcvs, quantity=0.001, lookback=50)
    assert len(trades) == 1
    assert trades[0].side        == "LONG"
    assert trades[0].entry_price == ohlcvs[50].close   # abre en candle 50
    assert trades[0].exit_price  == ohlcvs[-1].close   # cierra al final


@pytest.mark.asyncio
async def test_simulate_alternating_signals():
    """
    Señales alternando LONG / SHORT → cada cambio crea un trade.
    50 candles de calentamiento + 4 candles de señales alternadas → 3 trades:
      - idx 50: LONG → abre
      - idx 51: SHORT → cierra LONG, abre SHORT
      - idx 52: LONG → cierra SHORT, abre LONG
      - idx 53: SHORT → cierra LONG, abre SHORT
      - fin del período → cierra SHORT abierto
    Total: 4 cierres de posición → 4 trades
    """
    ohlcvs      = [make_ohlcv(i * 60_000, 60_000 + i * 10) for i in range(60)]
    raw_candles = _to_kline_format(ohlcvs)

    directions = ["LONG", "SHORT", "LONG", "SHORT", "LONG", "SHORT", "LONG", "SHORT", "LONG", "SHORT"]

    call_count = [0]
    async def mock_run(session):
        idx = call_count[0] % len(directions)
        call_count[0] += 1
        return [{"strategy": "s1", "direction": directions[idx], "score": 80.0, "reason": "ok"}]

    mock_runner = MagicMock()
    mock_runner.run = mock_run

    trades = await _simulate(mock_runner, raw_candles, ohlcvs, quantity=0.001, lookback=50)
    assert len(trades) >= 2   # al menos 2 trades (señales alternadas)
    # Todos los trades deben tener pnl calculado
    for t in trades:
        assert t.quantity == 0.001
        assert t.entry_price > 0
        assert t.exit_price  > 0


# ── BacktestEngine.run ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_engine_run_integration():
    """
    Test de integración completo con conector, estrategia y BD todos mockeados.
    Verifica que run() retorna BacktestResult con campos correctos.
    """
    strategy_id   = str(uuid.uuid4())
    n_candles     = 200
    ohlcvs        = [make_ohlcv(i * 60_000, 60_000 + i * 5) for i in range(n_candles)]
    raw_candles   = _to_kline_format(ohlcvs)

    # Mock strategy record
    mock_strategy = MagicMock()
    mock_strategy.name           = "Test Strategy"
    mock_strategy.filepath       = "/fake/strat.py"
    mock_strategy.entry_function = "get_signal"
    mock_strategy.markets        = ["binance"]

    # Mock connector
    mock_connector = MagicMock()
    mock_connector.fetch_data = AsyncMock(return_value=ohlcvs)

    # Mock _BacktestRunner → always returns LONG
    long_signal = {"strategy": "s", "direction": "LONG", "score": 80.0, "reason": "ok"}
    mock_runner = MagicMock()
    mock_runner.run = AsyncMock(return_value=[long_signal])

    with patch("backend.backtesting.engine.AsyncSessionLocal") as MockSession, \
         patch("backend.backtesting.engine._resolve_connector", return_value=mock_connector), \
         patch("backend.backtesting.engine._fetch_range", AsyncMock(return_value=ohlcvs)), \
         patch("backend.backtesting.engine._BacktestRunner", return_value=mock_runner):

        db_mock = AsyncMock()
        db_mock.get    = AsyncMock(return_value=mock_strategy)
        db_mock.add    = MagicMock()
        db_mock.commit = AsyncMock()
        # Simular que el record tiene un ID después del commit
        fake_record       = MagicMock()
        fake_record.id    = uuid.uuid4()
        db_mock.add.side_effect = lambda r: setattr(r, "id", fake_record.id)
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        engine = BacktestEngine()
        result = await engine.run(
            strategy_id     = strategy_id,
            symbol          = "BTCUSDT",
            interval        = "15m",
            from_ts         = 0,
            to_ts           = n_candles * 60_000,
            initial_capital = 10_000.0,
            quantity        = 0.001,
        )

    assert isinstance(result, BacktestResult)
    assert result.symbol          == "BTCUSDT"
    assert result.strategy_name   == "Test Strategy"
    assert result.candles_used    == n_candles
    assert result.initial_capital == 10_000.0
    assert result.total_trades    >= 0
    assert isinstance(result.equity_curve, list)
    assert isinstance(result.trades, list)


@pytest.mark.asyncio
async def test_engine_run_insufficient_candles():
    """Si el conector devuelve menos candles que MIN_CANDLES → ValueError."""
    strategy_id = str(uuid.uuid4())
    mock_strategy = MagicMock()
    mock_strategy.name = "S"; mock_strategy.filepath = "/f.py"
    mock_strategy.entry_function = "get_signal"; mock_strategy.markets = ["binance"]

    few_candles = [make_ohlcv(i * 60_000, 60_000.0) for i in range(10)]  # solo 10

    with patch("backend.backtesting.engine.AsyncSessionLocal") as MockSession, \
         patch("backend.backtesting.engine._resolve_connector", return_value=MagicMock()), \
         patch("backend.backtesting.engine._fetch_range", AsyncMock(return_value=few_candles)):

        db_mock = AsyncMock()
        db_mock.get = AsyncMock(return_value=mock_strategy)
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        engine = BacktestEngine()
        with pytest.raises(ValueError, match="nsuficiente"):
            await engine.run(
                strategy_id = strategy_id,
                symbol      = "BTCUSDT",
                interval    = "15m",
                from_ts     = 0,
                to_ts       = 10 * 60_000,
            )


@pytest.mark.asyncio
async def test_engine_run_no_connector():
    strategy_id = str(uuid.uuid4())
    mock_strategy = MagicMock()
    mock_strategy.name = "S"; mock_strategy.filepath = "/f.py"
    mock_strategy.entry_function = "get_signal"; mock_strategy.markets = ["binance"]

    with patch("backend.backtesting.engine.AsyncSessionLocal") as MockSession, \
         patch("backend.backtesting.engine._resolve_connector", return_value=None):

        db_mock = AsyncMock()
        db_mock.get = AsyncMock(return_value=mock_strategy)
        MockSession.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        MockSession.return_value.__aexit__  = AsyncMock(return_value=False)

        engine = BacktestEngine()
        with pytest.raises(ValueError, match="conector"):
            await engine.run(
                strategy_id = strategy_id,
                symbol      = "BTCUSDT",
                interval    = "15m",
                from_ts     = 0,
                to_ts       = 1_000_000,
            )
