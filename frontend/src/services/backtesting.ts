import { api } from './api'

export interface BacktestRun {
  id: string; strategy_id: string; symbol: string; interval: string
  from_ts: number; to_ts: number; total_trades: number
  win_rate: number; total_return: number; profit_factor: number
  max_drawdown: number; sharpe_ratio: number; candles_used: number; ran_at: string
}
export interface BacktestRunDetail extends BacktestRun {
  initial_capital: number; quantity: number
  winning_trades: number; losing_trades: number; loss_rate: number; avg_trade_pnl: number
  equity_curve: number[]; trades: object[]
}
export interface RunRequest {
  strategy_id: string; symbol: string; interval: string
  from_ts: number; to_ts: number; initial_capital: number; quantity: number
  connector_account_id?: string
}

export const backtestingService = {
  run:     (body: RunRequest)   => api.post<BacktestRunDetail>('/backtesting/run', body).then((r) => r.data),
  list:    (strategy_id?: string) =>
    api.get<BacktestRun[]>('/backtesting/runs', { params: strategy_id ? { strategy_id } : {} }).then((r) => r.data),
  get:     (id: string)         => api.get<BacktestRunDetail>(`/backtesting/runs/${id}`).then((r) => r.data),
  delete:  (id: string)         => api.delete(`/backtesting/runs/${id}`),
  compare: (a: string, b: string) =>
    api.get<{ run_a: object; run_b: object; delta: object }>('/backtesting/runs/compare', { params: { a, b } }).then((r) => r.data),
}
