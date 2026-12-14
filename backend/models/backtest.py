"""
@date        2026-06-29
@area        backtesting
@reason      Persistir cada ejecución de backtest con sus métricas y trades para consulta futura
@summary     BacktestRun — una fila por ejecución; trades y equity_curve guardados como JSON
@author      DataAxis
"""
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, JSON, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id:              Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    strategy_id:     Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("strategy_registry.id"), nullable=False, index=True)
    symbol:          Mapped[str]       = mapped_column(String(50),  nullable=False)
    interval:        Mapped[str]       = mapped_column(String(10),  nullable=False)
    from_ts:         Mapped[int]       = mapped_column(BigInteger,  nullable=False)
    to_ts:           Mapped[int]       = mapped_column(BigInteger,  nullable=False)
    initial_capital: Mapped[float]     = mapped_column(Float, nullable=False)
    quantity:        Mapped[float]     = mapped_column(Float, nullable=False)
    candles_used:    Mapped[int]       = mapped_column(Integer, nullable=False, default=0)

    # Métricas
    total_trades:    Mapped[int]   = mapped_column(Integer, default=0)
    winning_trades:  Mapped[int]   = mapped_column(Integer, default=0)
    losing_trades:   Mapped[int]   = mapped_column(Integer, default=0)
    win_rate:        Mapped[float] = mapped_column(Float, default=0.0)
    loss_rate:       Mapped[float] = mapped_column(Float, default=0.0)
    total_return:    Mapped[float] = mapped_column(Float, default=0.0)
    profit_factor:   Mapped[float] = mapped_column(Float, default=0.0)
    max_drawdown:    Mapped[float] = mapped_column(Float, default=0.0)
    sharpe_ratio:    Mapped[float] = mapped_column(Float, default=0.0)
    avg_trade_pnl:   Mapped[float] = mapped_column(Float, default=0.0)

    # Datos JSON
    trades_json:  Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    equity_curve: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
