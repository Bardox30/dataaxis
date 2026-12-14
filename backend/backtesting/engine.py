"""
@date        2026-06-29
@area        backtesting
@reason      Simular estrategias contra datos históricos sin look-ahead y calcular métricas de rendimiento
@summary     BacktestEngine: fetch paginado → simulate (módulo cargado 1 vez) → metrics → persist BacktestRun
@author      DataAxis
"""
import importlib.util
import uuid
from dataclasses import asdict, dataclass
from typing import Optional

from ..connectors.base import BaseConnector, OHLCV
from ..db import AsyncSessionLocal
from ..models.backtest import BacktestRun
from ..models.strategy import StrategyRecord
from ..strategies.engine.runner import StrategyRunner
from .historical_session import HistoricalSession
from .metrics import MetricsCalculator, SimTrade


@dataclass
class BacktestResult:
    run_id:          str
    strategy_id:     str
    strategy_name:   str
    symbol:          str
    interval:        str
    from_ts:         int
    to_ts:           int
    candles_used:    int
    initial_capital: float
    quantity:        float
    total_trades:    int
    winning_trades:  int
    losing_trades:   int
    win_rate:        float
    loss_rate:       float
    total_return:    float
    profit_factor:   float
    max_drawdown:    float
    sharpe_ratio:    float
    avg_trade_pnl:   float
    equity_curve:    list
    trades:          list


class BacktestEngine:
    """
    Backtest de una estrategia sobre datos históricos OHLCV.

    Flujo:
      1. Carga metadata de estrategia desde BD
      2. Obtiene conector activo (o uno específico)
      3. Descarga candles mediante paginación (batches de 1000)
      4. Carga el módulo .py de estrategia UNA sola vez (_BacktestRunner)
      5. Para cada vela desde lookback hasta el final:
           - HistoricalSession devuelve los candles [0..i] (sin look-ahead)
           - Estrategia produce señales
           - Simulador abre / cierra posiciones
      6. Calcula métricas sobre SimTrades cerrados
      7. Persiste BacktestRun en BD
      8. Retorna BacktestResult
    """

    MIN_CANDLES = 100  # mínimo para un backtest significativo
    LOOKBACK    = 50   # candles de calentamiento antes del primer tick

    async def run(
        self,
        strategy_id:          str,
        symbol:               str,
        interval:             str,
        from_ts:              int,
        to_ts:                int,
        connector_account_id: Optional[str] = None,
        initial_capital:      float = 10_000.0,
        quantity:             float = 0.001,
    ) -> BacktestResult:
        # 1. Cargar estrategia ─────────────────────────────────────────────────
        async with AsyncSessionLocal() as db:
            strategy = await db.get(StrategyRecord, uuid.UUID(strategy_id))
            if not strategy:
                raise ValueError(f"Estrategia '{strategy_id}' no encontrada en la BD")

        # 2. Resolver conector ─────────────────────────────────────────────────
        platform  = strategy.markets[0] if strategy.markets else "binance"
        connector = _resolve_connector(connector_account_id, platform)
        if connector is None:
            raise ValueError(
                f"No hay conector activo para '{platform}'. "
                "Conecta una cuenta en /api/v1/connectors primero."
            )

        # 3. Descargar datos históricos paginados ──────────────────────────────
        candles = await _fetch_range(connector, symbol, interval, from_ts, to_ts)
        if len(candles) < self.MIN_CANDLES:
            raise ValueError(
                f"Datos insuficientes: {len(candles)} velas descargadas, "
                f"se necesitan al menos {self.MIN_CANDLES}."
            )

        # 4. Preparar runner y candles en formato Binance kline ────────────────
        bt_runner   = _BacktestRunner(strategy.filepath, strategy.entry_function)
        raw_candles = _to_kline_format(candles)

        # 5. Simular ───────────────────────────────────────────────────────────
        sim_trades = await _simulate(bt_runner, raw_candles, candles, quantity, self.LOOKBACK)

        # 6. Calcular métricas ─────────────────────────────────────────────────
        metrics = MetricsCalculator.calculate(sim_trades, initial_capital)

        # 7. Persistir ─────────────────────────────────────────────────────────
        async with AsyncSessionLocal() as db:
            record = BacktestRun(
                strategy_id     = uuid.UUID(strategy_id),
                symbol          = symbol,
                interval        = interval,
                from_ts         = from_ts,
                to_ts           = to_ts,
                initial_capital = initial_capital,
                quantity        = quantity,
                candles_used    = len(candles),
                total_trades    = metrics["total_trades"],
                winning_trades  = metrics["winning_trades"],
                losing_trades   = metrics["losing_trades"],
                win_rate        = metrics["win_rate"],
                loss_rate       = metrics["loss_rate"],
                total_return    = metrics["total_return"],
                profit_factor   = metrics["profit_factor"],
                max_drawdown    = metrics["max_drawdown"],
                sharpe_ratio    = metrics["sharpe_ratio"],
                avg_trade_pnl   = metrics["avg_trade_pnl"],
                trades_json     = [asdict(t) for t in sim_trades],
                equity_curve    = metrics["equity_curve"],
            )
            db.add(record)
            await db.commit()
            run_id = str(record.id)

        return BacktestResult(
            run_id          = run_id,
            strategy_id     = strategy_id,
            strategy_name   = strategy.name,
            symbol          = symbol,
            interval        = interval,
            from_ts         = from_ts,
            to_ts           = to_ts,
            candles_used    = len(candles),
            initial_capital = initial_capital,
            quantity        = quantity,
            total_trades    = metrics["total_trades"],
            winning_trades  = metrics["winning_trades"],
            losing_trades   = metrics["losing_trades"],
            win_rate        = metrics["win_rate"],
            loss_rate       = metrics["loss_rate"],
            total_return    = metrics["total_return"],
            profit_factor   = metrics["profit_factor"],
            max_drawdown    = metrics["max_drawdown"],
            sharpe_ratio    = metrics["sharpe_ratio"],
            avg_trade_pnl   = metrics["avg_trade_pnl"],
            equity_curve    = metrics["equity_curve"],
            trades          = [asdict(t) for t in sim_trades],
        )


# ── Helpers internos ──────────────────────────────────────────────────────────

def _resolve_connector(connector_account_id: Optional[str], platform: str) -> Optional[BaseConnector]:
    from ..connectors import registry
    if connector_account_id:
        return registry.get(connector_account_id)
    return registry.get_by_platform(platform)


async def _fetch_range(
    connector:  BaseConnector,
    symbol:     str,
    interval:   str,
    from_ts:    int,
    to_ts:      int,
    batch_size: int = 1000,
) -> list[OHLCV]:
    """Descarga todos los candles del rango mediante paginación automática."""
    all_candles: list[OHLCV] = []
    current_from = from_ts

    while True:
        batch = await connector.fetch_data(
            symbol   = symbol,
            interval = interval,
            limit    = batch_size,
            from_ts  = current_from,
            to_ts    = to_ts,
        )
        if not batch:
            break

        all_candles.extend(batch)

        if len(batch) < batch_size:
            break  # última página

        next_from = batch[-1].timestamp + 1
        if next_from >= to_ts:
            break
        current_from = next_from

    return all_candles


def _to_kline_format(candles: list[OHLCV]) -> list[list]:
    """Convierte OHLCV al formato de Binance klines que las estrategias esperan."""
    return [
        [
            c.timestamp, str(c.open), str(c.high), str(c.low),
            str(c.close), str(c.volume),
            c.timestamp + 59_999, "0", 0, "0", "0", "0",
        ]
        for c in candles
    ]


async def _simulate(
    bt_runner:   "_BacktestRunner",
    raw_candles: list[list],
    ohlcvs:      list[OHLCV],
    quantity:    float,
    lookback:    int,
) -> list[SimTrade]:
    """
    Para cada vela desde lookback en adelante:
      - Corre la estrategia con candles históricos hasta esa vela (sin look-ahead)
      - Si hay señal contraria a la posición actual → cierra posición
      - Si no hay posición → abre una nueva
    Al final del período cierra cualquier posición abierta al precio de cierre de la última vela.
    """
    sim_trades: list[SimTrade] = []
    position: Optional[dict]   = None   # None | {"side", "entry_price", "entry_ts"}

    for i in range(lookback, len(raw_candles)):
        session = HistoricalSession(raw_candles, i)

        try:
            signals = await bt_runner.run(session)
        except Exception:
            continue

        if not signals:
            continue

        signal    = max(signals, key=lambda s: s.get("score", 0))
        direction = signal.get("direction", "NONE")

        if direction == "NONE":
            continue

        current_price = ohlcvs[i].close
        current_ts    = ohlcvs[i].timestamp
        new_side      = "LONG" if direction in ("LONG", "YES") else "SHORT"

        # Cerrar posición opuesta
        if position is not None and position["side"] != new_side:
            sim_trades.append(_close_position(position, current_price, current_ts, quantity, signal))
            position = None

        # Abrir posición nueva
        if position is None:
            position = {"side": new_side, "entry_price": current_price, "entry_ts": current_ts}

    # Cerrar posición abierta al final del período
    if position is not None:
        sim_trades.append(
            _close_position(position, ohlcvs[-1].close, ohlcvs[-1].timestamp, quantity, {})
        )

    return sim_trades


def _close_position(
    position:       dict,
    exit_price:     float,
    exit_ts:        int,
    quantity:       float,
    closing_signal: dict,
) -> SimTrade:
    entry_price = position["entry_price"]
    side        = position["side"]

    pnl     = ((exit_price - entry_price) if side == "LONG" else (entry_price - exit_price)) * quantity
    pnl_pct = pnl / (entry_price * quantity) * 100 if entry_price > 0 else 0.0

    return SimTrade(
        entry_ts    = position["entry_ts"],
        exit_ts     = exit_ts,
        side        = side,
        entry_price = entry_price,
        exit_price  = exit_price,
        quantity    = quantity,
        pnl         = round(pnl, 6),
        pnl_pct     = round(pnl_pct, 4),
        signal      = closing_signal,
    )


class _BacktestRunner:
    """
    Carga el módulo de estrategia una sola vez por backtest.
    Evita re-importar en cada iteración (~35k imports para un año en 15m).
    """

    def __init__(self, filepath: str, entry_function: str):
        spec   = importlib.util.spec_from_file_location("_bt_strategy", filepath)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self._fn    = getattr(module, entry_function)
        self._entry = entry_function

    async def run(self, session: HistoricalSession) -> list[dict]:
        raw     = await self._fn(session)
        signals = [raw] if self._entry == "get_signal" else (raw or [])
        signals = [s for s in signals if s is not None]

        result = []
        for sig in signals:
            d = asdict(sig) if hasattr(sig, "__dataclass_fields__") else vars(sig).copy()
            if "score" not in d:
                d["score"] = 75.0 if d.get("direction", "NONE") != "NONE" else 0.0
            result.append(d)
        return result
