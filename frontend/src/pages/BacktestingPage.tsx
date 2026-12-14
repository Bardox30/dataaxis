import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { backtestingService } from '../services/backtesting'
import type { RunRequest, BacktestRunDetail } from '../services/backtesting'
import { strategiesService } from '../services/strategies'
import { formatDateTime } from '../utils/datetime'
import { FlaskConical, Trash2, ChevronDown, ChevronUp } from 'lucide-react'

const DEFAULT_REQ: Omit<RunRequest, 'strategy_id'> = {
  symbol: 'BTCUSDT', interval: '15m',
  from_ts: Date.now() - 30 * 24 * 3600 * 1000,
  to_ts:   Date.now(),
  initial_capital: 10000, quantity: 0.001,
}

function fmt(n: number, digits = 2) { return n.toFixed(digits) }
function pct(n: number)             { return `${fmt(n * 100)}%` }

export default function BacktestingPage() {
  const qc = useQueryClient()
  const [form, setForm]       = useState(DEFAULT_REQ)
  const [stratId, setStratId] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [detail, setDetail]   = useState<BacktestRunDetail | null>(null)

  const { data: strategies = [] } = useQuery({ queryKey: ['strategies'], queryFn: strategiesService.list })
  const { data: runs = [], isLoading } = useQuery({ queryKey: ['backtests'], queryFn: () => backtestingService.list() })

  const runMut    = useMutation({
    mutationFn: backtestingService.run,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['backtests'] }),
  })
  const deleteMut = useMutation({
    mutationFn: backtestingService.delete,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['backtests'] }),
  })

  async function toggleDetail(id: string) {
    if (expanded === id) { setExpanded(null); setDetail(null); return }
    const d = await backtestingService.get(id)
    setDetail(d); setExpanded(id)
  }

  const tsToInput = (ts: number) => new Date(ts).toISOString().slice(0, 10)
  const inputToTs = (v: string)  => new Date(v).getTime()

  return (
    <div className="space-y-5">
      <h1 className="text-xl font-semibold text-gray-100">Backtesting</h1>

      {/* Form */}
      <div className="bg-gray-800/60 border border-gray-700/50 rounded-xl p-5">
        <h2 className="text-sm font-medium text-gray-200 mb-4">Nueva ejecución</h2>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm">
          <label className="block col-span-2 md:col-span-1">
            <span className="text-xs text-gray-400">Estrategia</span>
            <select value={stratId} onChange={(e) => setStratId(e.target.value)}
              className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-100 focus:outline-none focus:border-emerald-500">
              <option value="">— Selecciona —</option>
              {strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>

          {[
            { label: 'Símbolo',   key: 'symbol',   type: 'text' },
            { label: 'Intervalo', key: 'interval', type: 'text' },
            { label: 'Capital inicial', key: 'initial_capital', type: 'number' },
            { label: 'Cantidad', key: 'quantity', type: 'number' },
          ].map(({ label, key, type }) => (
            <label key={key} className="block">
              <span className="text-xs text-gray-400">{label}</span>
              <input type={type} value={(form as any)[key]}
                onChange={(e) => setForm((f) => ({ ...f, [key]: type === 'number' ? Number(e.target.value) : e.target.value }))}
                className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-100 focus:outline-none focus:border-emerald-500"
              />
            </label>
          ))}

          <label className="block">
            <span className="text-xs text-gray-400">Desde</span>
            <input type="date" value={tsToInput(form.from_ts)}
              onChange={(e) => setForm((f) => ({ ...f, from_ts: inputToTs(e.target.value) }))}
              className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-100 focus:outline-none focus:border-emerald-500"
            />
          </label>
          <label className="block">
            <span className="text-xs text-gray-400">Hasta</span>
            <input type="date" value={tsToInput(form.to_ts)}
              onChange={(e) => setForm((f) => ({ ...f, to_ts: inputToTs(e.target.value) }))}
              className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-100 focus:outline-none focus:border-emerald-500"
            />
          </label>
        </div>

        {runMut.error && (
          <p className="mt-3 text-xs text-red-400">{(runMut.error as any).response?.data?.detail ?? 'Error'}</p>
        )}

        <button
          onClick={() => runMut.mutate({ ...form, strategy_id: stratId })}
          disabled={!stratId || runMut.isPending}
          className="mt-4 flex items-center gap-2 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-medium px-5 py-2 rounded-lg transition-colors"
        >
          <FlaskConical size={15} />
          {runMut.isPending ? 'Ejecutando...' : 'Ejecutar backtest'}
        </button>
      </div>

      {/* Results */}
      <div className="space-y-2">
        <h2 className="text-sm font-medium text-gray-400">Historial de ejecuciones</h2>
        {isLoading && <p className="text-sm text-gray-500">Cargando...</p>}
        {!isLoading && !runs.length && <p className="text-sm text-gray-500">Sin ejecuciones aún.</p>}

        {runs.map((run) => (
          <div key={run.id} className="bg-gray-800/60 border border-gray-700/50 rounded-xl overflow-hidden">
            <div className="flex items-center justify-between p-4 gap-4">
              <div className="grid grid-cols-4 md:grid-cols-7 gap-x-4 gap-y-1 flex-1 text-xs">
                <span className="text-gray-400 col-span-2 md:col-span-1 font-mono">{run.symbol} {run.interval}</span>
                <Metric label="Win Rate" value={pct(run.win_rate)} positive={run.win_rate > 0.5} />
                <Metric label="Retorno"  value={`${fmt(run.total_return * 100)}%`} positive={run.total_return > 0} />
                <Metric label="Sharpe"   value={fmt(run.sharpe_ratio)} positive={run.sharpe_ratio > 1} />
                <Metric label="Drawdown" value={pct(run.max_drawdown)} positive={false} />
                <Metric label="Trades"   value={run.total_trades} />
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button onClick={() => toggleDetail(run.id)}
                  className="p-1.5 text-gray-400 hover:text-gray-200 transition-colors">
                  {expanded === run.id ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                </button>
                <button onClick={() => deleteMut.mutate(run.id)}
                  className="p-1.5 text-red-400 hover:bg-red-600/20 rounded-lg transition-colors">
                  <Trash2 size={15} />
                </button>
              </div>
            </div>

            {expanded === run.id && detail && (
              <div className="border-t border-gray-700 px-4 py-3 grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                {[
                  ['Capital inicial', `$${fmt(detail.initial_capital)}`],
                  ['Profit factor',   fmt(detail.profit_factor)],
                  ['Ganados',         detail.winning_trades],
                  ['Perdidos',        detail.losing_trades],
                  ['PnL promedio',    `$${fmt(detail.avg_trade_pnl)}`],
                  ['Velas usadas',    detail.candles_used],
                  ['Ejecutado',       formatDateTime(detail.ran_at)],
                ].map(([label, val]) => (
                  <div key={label as string}>
                    <p className="text-gray-500">{label}</p>
                    <p className="text-gray-200 font-medium">{val}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

function Metric({ label, value, positive }: { label: string; value: string | number; positive?: boolean }) {
  const color = positive === undefined ? 'text-gray-200' : positive ? 'text-emerald-400' : 'text-red-400'
  return (
    <div>
      <p className="text-gray-500">{label}</p>
      <p className={`font-medium ${color}`}>{value}</p>
    </div>
  )
}
