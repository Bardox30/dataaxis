import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { observabilityService } from '../services/observability'
import { formatDateTime } from '../utils/datetime'
import PriceChart from '../components/PriceChart'
import PredictionPanel from '../components/PredictionPanel'
import { Activity, TrendingUp, TrendingDown, ChevronDown } from 'lucide-react'

const RANGE_OPTIONS = [
  { label: '15 min', minutes: 15 },
  { label: '1 hora', minutes: 60 },
  { label: '4 horas', minutes: 240 },
  { label: '24 horas', minutes: 1440 },
]

const CRYPTO_ASSETS = [
  { value: 'btc',  label: 'Bitcoin Up/Down' },
  { value: 'eth',  label: 'Ethereum Up/Down' },
  { value: 'xrp',  label: 'XRP Up/Down' },
  { value: 'doge', label: 'Dogecoin Up/Down' },
]

function timeAgo(ts: number): string {
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000))
  if (diffSec < 60) return `${diffSec}s`
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m`
  return `${Math.floor(diffSec / 3600)}h`
}

// filterValue: "" = todos | "asset:btc" = criptomoneda Up/Down | "event:<slug>" = un evento puntual
//
// Todo el estado de filtros vive en la URL (query params), no solo en useState:
// así F5 deja a Joel exactamente donde estaba (evento elegido, rango, filtros),
// en vez de recargar la página al estado inicial.
export default function ObservabilityPage() {
  const [searchParams, setSearchParams] = useSearchParams()

  const minutes    = Number(searchParams.get('minutes')) || 60
  const side        = (searchParams.get('side') as '' | 'BUY' | 'SELL') || ''
  const whaleOnly   = searchParams.get('whale') === '1'
  const minUsd      = Number(searchParams.get('min_usd')) || 1000
  const filterValue = searchParams.get('filter') || ''

  function updateParam(key: string, value: string | null) {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    }, { replace: true })
  }

  const setMinutes    = (m: number) => updateParam('minutes', String(m))
  const setSide       = (s: '' | 'BUY' | 'SELL') => updateParam('side', s)
  const setWhaleOnly  = (w: boolean) => updateParam('whale', w ? '1' : null)
  const setMinUsd     = (v: number) => updateParam('min_usd', String(v))
  const setFilterValue = (v: string) => updateParam('filter', v)

  const [filterOpen, setFilterOpen] = useState(false)
  const filterRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (filterRef.current && !filterRef.current.contains(e.target as Node)) {
        setFilterOpen(false)
      }
    }
    document.addEventListener('mousedown', onClickOutside)
    return () => document.removeEventListener('mousedown', onClickOutside)
  }, [])

  const { data: allTrades = [], isLoading: loadingTrades } = useQuery({
    queryKey: ['observability-trades', minutes, side, whaleOnly, minUsd],
    queryFn: () => observabilityService.trades({
      minutes,
      side: side || undefined,
      min_usd: whaleOnly ? minUsd : undefined,
      limit: 100,
    }),
    refetchInterval: 15000,
  })

  const selectedAsset = filterValue.startsWith('asset:') ? filterValue.slice(6) : null

  const { data: updownResults = [] } = useQuery({
    queryKey: ['observability-updown', selectedAsset, minutes],
    queryFn: () => observabilityService.updown(selectedAsset!, minutes),
    enabled: !!selectedAsset,
    refetchInterval: 15000,
  })
  const { data: summary = {} } = useQuery({
    queryKey: ['observability-updown-summary', selectedAsset, minutes],
    queryFn: () => observabilityService.updownSummary(selectedAsset!, minutes),
    enabled: !!selectedAsset,
    refetchInterval: 15000,
  })
  const { data: priceSeries } = useQuery({
    queryKey: ['observability-price', selectedAsset, minutes],
    queryFn: () => observabilityService.price(selectedAsset!, minutes),
    enabled: !!selectedAsset,
    refetchInterval: 15000,
  })

  // Eventos puntuales presentes en el feed (se excluyen las rondas Up/Down — esas van agrupadas arriba, por asset)
  const otherEvents = Array.from(
    new Map(
      allTrades
        .filter((t) => !/-updown-5m-\d+$/.test(t.event_slug))
        .map((t) => [t.event_slug, t.market_title])
    ).entries()
  ).sort((a, b) => a[1].localeCompare(b[1]))

  const filterLabel = (() => {
    if (!filterValue) return 'Todos los eventos'
    if (filterValue.startsWith('asset:')) {
      return CRYPTO_ASSETS.find((a) => a.value === filterValue.slice(6))?.label ?? filterValue
    }
    const slug = filterValue.slice(6)
    return otherEvents.find(([s]) => s === slug)?.[1] ?? filterValue
  })()

  function selectFilter(value: string) {
    setFilterValue(value)
    setFilterOpen(false)
  }

  const trades = (() => {
    if (selectedAsset) {
      return allTrades.filter((t) => t.event_slug.startsWith(`${selectedAsset}-updown-5m-`))
    }
    if (filterValue.startsWith('event:')) {
      const slug = filterValue.slice(6)
      return allTrades.filter((t) => t.event_slug === slug)
    }
    return allTrades
  })()

  const assetSummary = selectedAsset ? summary[selectedAsset.toUpperCase()] : undefined

  const chartData = (priceSeries?.candles ?? []).map((c) => ({
    time: Math.floor(c.timestamp / 1000),
    open: c.open, high: c.high, low: c.low, close: c.close,
  }))

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <h1 className="text-xl font-semibold text-gray-100">Observabilidad</h1>
        <div className="flex items-center gap-1.5 bg-gray-800/60 border border-gray-700/50 rounded-lg p-1 flex-wrap">
          {RANGE_OPTIONS.map((r) => (
            <button key={r.minutes} onClick={() => setMinutes(r.minutes)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                minutes === r.minutes ? 'bg-emerald-600 text-white' : 'text-gray-400 hover:text-gray-200'
              }`}>
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <div className="bg-gray-800/60 border border-gray-700/50 rounded-xl p-5">
        <div className="flex items-center justify-between mb-4 flex-wrap gap-3">
          <h2 className="text-sm font-medium text-gray-200 flex items-center gap-2">
            <Activity size={15} className="text-emerald-400" />
            Actividad reciente (Polymarket)
          </h2>
          <div className="flex items-center gap-3 text-xs flex-wrap">
            <div className="flex gap-1">
              {(['', 'BUY', 'SELL'] as const).map((s) => (
                <button key={s || 'all'} onClick={() => setSide(s)}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    side === s ? 'bg-emerald-600 text-white' : 'bg-gray-900 text-gray-400 hover:text-gray-200'
                  }`}>
                  {s === '' ? 'Todos' : s === 'BUY' ? 'Compras' : 'Ventas'}
                </button>
              ))}
            </div>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={whaleOnly} onChange={(e) => setWhaleOnly(e.target.checked)}
                className="rounded border-gray-700 bg-gray-800 text-emerald-500 focus:ring-emerald-500" />
              Solo ballenas ≥
            </label>
            <input type="number" value={minUsd} disabled={!whaleOnly}
              onChange={(e) => setMinUsd(Number(e.target.value))}
              className="w-20 bg-gray-900 border border-gray-700 rounded-lg px-2 py-1 text-gray-100 disabled:opacity-40 focus:outline-none focus:border-emerald-500" />
            <span className="text-gray-500">USD</span>

            {/* Dropdown propio (no <select> nativo): el popup nativo del navegador se abre
                según el ancho del texto más largo y puede salirse de la ventana. Acá el panel
                tiene ancho fijo y el texto envuelve en vez de expandirse hacia la derecha. */}
            <div ref={filterRef} className="relative">
              <button type="button" onClick={() => setFilterOpen((o) => !o)}
                className="w-48 flex items-center justify-between gap-2 bg-gray-900 border border-gray-700 rounded-lg px-2 py-1 text-gray-100 focus:outline-none focus:border-emerald-500">
                <span className="truncate">{filterLabel}</span>
                <ChevronDown size={13} className="shrink-0 text-gray-500" />
              </button>

              {filterOpen && (
                <div className="absolute right-0 top-full mt-1 w-64 max-h-80 overflow-y-auto bg-gray-900 border border-gray-700 rounded-lg shadow-lg z-50 py-1">
                  <button type="button" onClick={() => selectFilter('')}
                    className={`w-full text-left px-3 py-1.5 hover:bg-gray-800 ${!filterValue ? 'text-emerald-400' : 'text-gray-200'}`}>
                    Todos los eventos
                  </button>

                  <p className="px-3 pt-2 pb-1 text-[10px] uppercase tracking-wide text-gray-600">Criptomonedas (Up/Down)</p>
                  {CRYPTO_ASSETS.map((a) => {
                    const value = `asset:${a.value}`
                    return (
                      <button key={a.value} type="button" onClick={() => selectFilter(value)}
                        className={`w-full text-left px-3 py-1.5 hover:bg-gray-800 whitespace-normal break-words ${filterValue === value ? 'text-emerald-400' : 'text-gray-200'}`}>
                        {a.label}
                      </button>
                    )
                  })}

                  {otherEvents.length > 0 && (
                    <>
                      <p className="px-3 pt-2 pb-1 text-[10px] uppercase tracking-wide text-gray-600">Otros eventos</p>
                      {otherEvents.map(([slug, title]) => {
                        const value = `event:${slug}`
                        return (
                          <button key={slug} type="button" onClick={() => selectFilter(value)}
                            className={`w-full text-left px-3 py-1.5 hover:bg-gray-800 whitespace-normal break-words ${filterValue === value ? 'text-emerald-400' : 'text-gray-200'}`}>
                            {title}
                          </button>
                        )
                      })}
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Resumen Up/Down — solo aparece si el filtro elegido es una criptomoneda */}
        {selectedAsset && (
          <div className="mb-4 bg-gray-900/60 border border-gray-700/50 rounded-lg p-4">
            {assetSummary && (
              <div className="flex items-center gap-4 text-sm mb-3">
                <span className="flex items-center gap-1 text-emerald-400 font-medium">
                  <TrendingUp size={14} /> UP {assetSummary.up_wins}
                </span>
                <span className="flex items-center gap-1 text-red-400 font-medium">
                  <TrendingDown size={14} /> DOWN {assetSummary.down_wins}
                </span>
                {assetSummary.pending > 0 && <span className="text-gray-500">· {assetSummary.pending} pendientes</span>}
                <span className="text-gray-500 ml-auto">
                  {assetSummary.total > 0
                    ? `UP ganó ${Math.round((assetSummary.up_wins / ((assetSummary.up_wins + assetSummary.down_wins) || 1)) * 100)}% de las rondas resueltas`
                    : 'Sin rondas en este rango'}
                </span>
              </div>
            )}
            {chartData.length > 0 ? (
              <PriceChart mode="candlestick" candleData={chartData} markers={[]} />
            ) : (
              <p className="text-sm text-gray-500">Cargando precio...</p>
            )}

            {/* Tira de rondas pasadas, igual que Polymarket: puntos en vez de flechas
                encima de la línea de precio (se veía recargado, sobre todo con muchas rondas) */}
            {updownResults.length > 0 && (
              <div className="flex items-center gap-1.5 mt-3 flex-wrap">
                {updownResults.map((r) => (
                  <div key={r.slug} title={`${r.question} — ${r.winner ?? 'pendiente'}`}
                    className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                      r.winner === 'UP' ? 'bg-emerald-500' : r.winner === 'DOWN' ? 'bg-red-500' : 'bg-gray-600'
                    }`}
                  />
                ))}
              </div>
            )}
          </div>
        )}

        {selectedAsset && (
          <div className="mb-4">
            <PredictionPanel asset={selectedAsset} />
          </div>
        )}

        {loadingTrades && <p className="text-sm text-gray-500">Cargando...</p>}
        {!loadingTrades && !trades.length && <p className="text-sm text-gray-500">Sin actividad en este rango/filtro.</p>}

        <div className="max-h-96 overflow-y-auto">
          {/* Tarjetas de 2 líneas en vez de columnas rígidas: nunca necesitan scroll lateral,
              se acomodan a cualquier ancho de ventana (el texto envuelve en vez de cortarse) */}
          {trades.map((t, i) => (
            <div key={`${t.tx_hash}-${i}`} className="py-2 border-t border-gray-700/50 text-xs">
              <div className="flex items-center gap-2">
                <span className="text-gray-500 shrink-0" title={formatDateTime(t.timestamp)}>{timeAgo(t.timestamp)}</span>
                <span className={`shrink-0 font-medium ${t.side === 'BUY' ? 'text-emerald-400' : 'text-red-400'}`}>{t.side}</span>
                <span className="flex-1 min-w-0 truncate text-gray-300">{t.market_title}</span>
                <span className="shrink-0 font-mono text-gray-200">${t.usd_value.toLocaleString()}</span>
              </div>
              <div className="flex items-center gap-2 mt-0.5 text-gray-500">
                <span className="shrink-0">{t.outcome}</span>
                <span className="shrink-0">·</span>
                <span className="truncate">{t.trader_name}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
