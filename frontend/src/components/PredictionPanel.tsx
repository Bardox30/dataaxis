import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { observabilityService } from '../services/observability'
import PriceChart from './PriceChart'
import { TrendingUp, TrendingDown, Target, Clock, X } from 'lucide-react'

const HISTORY_WINDOW_MINUTES = 10080 // 7 días — el historial de predicciones no depende del rango de la página
const LIVE_POLL_MS = 2000            // refresco del precio actual/cuotas de la ronda
const HISTORY_POLL_MS = 1000         // el historial en sí lo arma el LiveRoundTracker en el backend
                                      // (casi en tiempo real, ver backend/analytics/live_tracker.py) —
                                      // el frontend solo lo vuelve a pedir seguido, no lo arma él mismo

export default function PredictionPanel({ asset }: { asset: string }) {
  const qc = useQueryClient()
  const [direction, setDirection] = useState<'UP' | 'DOWN'>('UP')
  const [amount, setAmount] = useState(10)

  const { data: live } = useQuery({
    queryKey: ['observability-live-round', asset],
    queryFn: () => observabilityService.liveRound(asset),
    refetchInterval: LIVE_POLL_MS,
  })

  const { data: livePoints = [] } = useQuery({
    queryKey: ['observability-live-history', asset],
    queryFn: () => observabilityService.liveRoundHistory(asset),
    refetchInterval: HISTORY_POLL_MS,
  })

  const { data: predData } = useQuery({
    queryKey: ['observability-predictions', asset],
    queryFn: () => observabilityService.predictions(HISTORY_WINDOW_MINUTES, asset),
    refetchInterval: 10000,
  })

  const createMut = useMutation({
    mutationFn: observabilityService.createPrediction,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['observability-predictions', asset] }),
  })

  const deleteMut = useMutation({
    mutationFn: observabilityService.deletePrediction,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['observability-predictions', asset] }),
  })

  const predictions = predData?.predictions ?? []
  const summary = predData?.summary

  function submit() {
    if (!live) return
    createMut.mutate({ asset, round_slug: live.slug, direction, amount_usd: amount })
  }

  const entryPrice = live ? (direction === 'UP' ? live.up_price : live.down_price) : null
  const secondsLeft = live ? Math.max(0, Math.round((live.resolve_ts - Date.now()) / 1000)) : null
  const roundClosingSoon = secondsLeft != null && secondsLeft < 5
  const winningSide = live && live.current_price != null && live.strike_price != null
    ? (live.current_price >= live.strike_price ? 'UP' : 'DOWN')
    : null

  return (
    <div className="bg-gray-900/60 border border-gray-700/50 rounded-lg p-4 space-y-4">
      <h3 className="text-sm font-medium text-gray-200 flex items-center gap-2">
        <Target size={14} className="text-emerald-400" />
        Predicción simulada (sin dinero real)
      </h3>

      {live ? (
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <p className="text-xs text-gray-400 truncate" title={live.question}>{live.question}</p>
            {secondsLeft != null && (
              <span className="flex items-center gap-1 text-xs text-gray-400 shrink-0">
                <Clock size={12} /> {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, '0')}
              </span>
            )}
          </div>

          {/* Gráfico en vivo: precio actual vs precio objetivo (a superar), igual que en Polymarket */}
          {livePoints.length > 1 && live.strike_price != null && (
            <PriceChart
              height={160}
              data={livePoints}
              markers={[]}
              secondsVisible
              referenceLine={{
                price: live.strike_price,
                color: '#9ca3af',
                title: 'Objetivo',
              }}
            />
          )}
          {live.current_price != null && live.strike_price != null && (
            <p className={`text-xs font-medium ${winningSide === 'UP' ? 'text-emerald-400' : 'text-red-400'}`}>
              ${live.current_price.toLocaleString()} — {winningSide === 'UP' ? 'por encima' : 'por debajo'} del objetivo (${live.strike_price.toLocaleString()})
            </p>
          )}

          <div className="flex items-center gap-2 flex-wrap">
            <button onClick={() => setDirection('UP')}
              className={`flex-1 min-w-[100px] flex items-center justify-center gap-1.5 py-2 rounded-lg text-sm font-medium border transition-colors ${
                direction === 'UP' ? 'bg-emerald-600/20 border-emerald-500 text-emerald-400' : 'border-gray-700 text-gray-400 hover:text-gray-200'
              }`}>
              <TrendingUp size={14} /> UP {live.up_price != null ? `${Math.round(live.up_price * 100)}%` : ''}
            </button>
            <button onClick={() => setDirection('DOWN')}
              className={`flex-1 min-w-[100px] flex items-center justify-center gap-1.5 py-2 rounded-lg text-sm font-medium border transition-colors ${
                direction === 'DOWN' ? 'bg-red-600/20 border-red-500 text-red-400' : 'border-gray-700 text-gray-400 hover:text-gray-200'
              }`}>
              <TrendingDown size={14} /> DOWN {live.down_price != null ? `${Math.round(live.down_price * 100)}%` : ''}
            </button>
            <div className="flex items-center gap-1.5 text-xs">
              <span className="text-gray-500">$</span>
              <input type="number" min={1} value={amount} onChange={(e) => setAmount(Number(e.target.value))}
                className="w-20 bg-gray-800 border border-gray-700 rounded-lg px-2 py-1.5 text-gray-100 focus:outline-none focus:border-emerald-500" />
            </div>
            <button onClick={submit} disabled={createMut.isPending || amount <= 0 || roundClosingSoon}
              className="bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors">
              {createMut.isPending ? 'Prediciendo...' : 'Predecir'}
            </button>
          </div>
          {roundClosingSoon && (
            <p className="text-xs text-yellow-500">Esta ronda está por cerrar — esperá a la siguiente.</p>
          )}
          {!roundClosingSoon && entryPrice != null && (
            <p className="text-xs text-gray-500">
              Si acertás, ganás ${(amount / entryPrice - amount).toFixed(2)} (comprando a {Math.round(entryPrice * 100)}%)
            </p>
          )}
          {createMut.error && (
            <p className="text-xs text-red-400">{(createMut.error as any).response?.data?.detail ?? 'Error'}</p>
          )}
        </div>
      ) : (
        <p className="text-xs text-gray-500">Cargando ronda activa...</p>
      )}

      {/* Balance acumulado */}
      {summary && summary.total > 0 && (
        <div className="flex items-center gap-4 text-sm border-t border-gray-700/50 pt-3">
          <span className={`font-semibold ${summary.total_profit_usd >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
            {summary.total_profit_usd >= 0 ? '+' : ''}${summary.total_profit_usd.toFixed(2)} acumulado
          </span>
          <span className="text-gray-500">{summary.wins} aciertos · {summary.losses} fallos · {summary.pending} pendientes</span>
        </div>
      )}

      {/* Historial */}
      {predictions.length > 0 && (
        <div className="max-h-48 overflow-y-auto space-y-1">
          {predictions.map((p) => (
            <div key={p.id} className="flex items-center gap-2 text-xs py-1.5 border-t border-gray-800">
              <span className={`shrink-0 font-medium ${p.direction === 'UP' ? 'text-emerald-400' : 'text-red-400'}`}>{p.direction}</span>
              <span className="text-gray-500 shrink-0">${p.amount_usd} @ {Math.round(p.entry_price * 100)}%</span>
              <span className="flex-1 min-w-0 truncate text-gray-400" title={p.question}>{p.question}</span>
              {!p.resolved && (
                <>
                  <span className="shrink-0 text-yellow-500">pendiente</span>
                  <button onClick={() => deleteMut.mutate(p.id)} title="Borrar predicción"
                    className="shrink-0 text-gray-600 hover:text-red-400 transition-colors">
                    <X size={12} />
                  </button>
                </>
              )}
              {p.resolved && p.profit_usd != null && (
                <span className={`shrink-0 font-medium ${p.profit_usd >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                  {p.profit_usd >= 0 ? '+' : ''}${p.profit_usd.toFixed(2)}
                </span>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
