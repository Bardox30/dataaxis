"""
@date        2026-06-29
@area        backtesting
@reason      Calcular métricas de rendimiento sobre las operaciones simuladas
@summary     SimTrade dataclass + MetricsCalculator — win_rate, profit_factor, sharpe, max_drawdown, equity_curve
@author      DataAxis
"""
import math
import statistics
from dataclasses import dataclass


@dataclass
class SimTrade:
    entry_ts:    int     # Unix ms
    exit_ts:     int     # Unix ms
    side:        str     # "LONG" | "SHORT"
    entry_price: float
    exit_price:  float
    quantity:    float
    pnl:         float   # en quote currency (USDT)
    pnl_pct:     float   # % de retorno sobre el capital de la posición
    signal:      dict    # señal que cerró la posición (vacío si fue el fin del período)


class MetricsCalculator:
    @staticmethod
    def calculate(
        sim_trades:      list[SimTrade],
        initial_capital: float = 10_000.0,
    ) -> dict:
        """
        Recibe la lista de trades cerrados y retorna un dict con todas las métricas.
        El equity_curve incluye el capital inicial como primer punto.
        """
        if not sim_trades:
            return {
                "total_trades":   0,
                "winning_trades": 0,
                "losing_trades":  0,
                "win_rate":       0.0,
                "loss_rate":      0.0,
                "total_return":   0.0,
                "profit_factor":  0.0,
                "max_drawdown":   0.0,
                "sharpe_ratio":   0.0,
                "avg_trade_pnl":  0.0,
                "equity_curve":   [initial_capital],
            }

        n       = len(sim_trades)
        winners = [t for t in sim_trades if t.pnl > 0]
        losers  = [t for t in sim_trades if t.pnl <= 0]

        gross_profit = sum(t.pnl for t in winners)
        gross_loss   = abs(sum(t.pnl for t in losers))
        profit_factor = (
            round(gross_profit / gross_loss, 3) if gross_loss > 0 else 9999.0
        )

        # Equity curve — empieza desde el capital inicial
        equity       = initial_capital
        equity_curve = [initial_capital]
        peak         = initial_capital
        max_dd       = 0.0

        for t in sim_trades:
            equity += t.pnl
            equity_curve.append(round(equity, 4))
            if equity > peak:
                peak = equity
            if peak > 0:
                dd = (peak - equity) / peak * 100
                if dd > max_dd:
                    max_dd = dd

        total_return = round((equity - initial_capital) / initial_capital * 100, 2)

        # Sharpe ratio simplificado sobre retornos por trade
        # Escala √252 (convención diaria) como aproximación
        returns = [t.pnl_pct for t in sim_trades]
        sharpe  = 0.0
        if len(returns) > 1:
            try:
                avg_r = statistics.mean(returns)
                std_r = statistics.stdev(returns)
                if std_r > 0:
                    sharpe = round(avg_r / std_r * math.sqrt(252), 3)
            except statistics.StatisticsError:
                pass

        return {
            "total_trades":   n,
            "winning_trades": len(winners),
            "losing_trades":  len(losers),
            "win_rate":       round(len(winners) / n * 100, 2),
            "loss_rate":      round(len(losers)  / n * 100, 2),
            "total_return":   total_return,
            "profit_factor":  profit_factor,
            "max_drawdown":   round(max_dd, 2),
            "sharpe_ratio":   sharpe,
            "avg_trade_pnl":  round(sum(t.pnl for t in sim_trades) / n, 4),
            "equity_curve":   equity_curve,
        }
