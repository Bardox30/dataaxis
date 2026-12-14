import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { botsService } from '../services/bots'
import type { BotCreate } from '../services/bots'
import { strategiesService } from '../services/strategies'
import { Play, Pause, Square, Trash2, Plus, X } from 'lucide-react'

const BLANK: BotCreate = {
  name: '', platform: 'binance', symbol: 'BTCUSDT',
  mode: 'SIMULATED', aggregation_mode: 'ANY', weighted_threshold: 65,
  tick_interval_sec: 60, quantity: 0.001, strategy_ids: [],
}

export default function BotsPage() {
  const qc = useQueryClient()
  const [showForm, setShowForm] = useState(false)
  const [form, setForm]         = useState<BotCreate>(BLANK)

  const { data: bots = [], isLoading } = useQuery({ queryKey: ['bots'], queryFn: botsService.list })
  const { data: strategies = [] }      = useQuery({ queryKey: ['strategies'], queryFn: strategiesService.list })

  const invalidate = () => qc.invalidateQueries({ queryKey: ['bots'] })

  const createMut = useMutation({ mutationFn: botsService.create, onSuccess: () => { invalidate(); setShowForm(false); setForm(BLANK) } })
  const startMut  = useMutation({ mutationFn: botsService.start,  onSuccess: invalidate })
  const pauseMut  = useMutation({ mutationFn: botsService.pause,  onSuccess: invalidate })
  const resumeMut = useMutation({ mutationFn: botsService.resume, onSuccess: invalidate })
  const stopMut   = useMutation({ mutationFn: botsService.stop,   onSuccess: invalidate })
  const deleteMut = useMutation({ mutationFn: botsService.delete, onSuccess: invalidate })

  function toggleStrategy(id: string) {
    setForm((f) => ({
      ...f,
      strategy_ids: f.strategy_ids.includes(id)
        ? f.strategy_ids.filter((s) => s !== id)
        : [...f.strategy_ids, id],
    }))
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-gray-100">Bots</h1>
        <button
          onClick={() => setShowForm(true)}
          className="flex items-center gap-2 bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors"
        >
          <Plus size={15} /> Nuevo bot
        </button>
      </div>

      {isLoading && <p className="text-sm text-gray-500">Cargando...</p>}

      {!isLoading && !bots.length && (
        <p className="text-sm text-gray-500">No hay bots. Crea uno con el botón superior.</p>
      )}

      <div className="space-y-3">
        {bots.map((bot) => (
          <div key={bot.id} className="bg-gray-800/60 border border-gray-700/50 rounded-xl p-4 flex items-center justify-between gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2 mb-0.5">
                <span className="font-medium text-gray-100 text-sm">{bot.name}</span>
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                  bot.is_running ? 'bg-emerald-600/20 text-emerald-400' :
                  bot.status === 'error' ? 'bg-red-600/20 text-red-400' :
                  'bg-gray-700 text-gray-400'
                }`}>
                  {bot.is_running ? 'running' : bot.status}
                </span>
              </div>
              <p className="text-xs text-gray-500 font-mono">{bot.platform} · {bot.symbol} · {bot.mode}</p>
              {bot.error_msg && <p className="text-xs text-red-400 mt-1 truncate">{bot.error_msg}</p>}
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {!bot.is_running && bot.status !== 'active' && (
                <button onClick={() => startMut.mutate(bot.id)} title="Iniciar"
                  className="p-1.5 text-emerald-400 hover:bg-emerald-600/20 rounded-lg transition-colors">
                  <Play size={15} />
                </button>
              )}
              {bot.is_running && (
                <button onClick={() => pauseMut.mutate(bot.id)} title="Pausar"
                  className="p-1.5 text-yellow-400 hover:bg-yellow-600/20 rounded-lg transition-colors">
                  <Pause size={15} />
                </button>
              )}
              {bot.status === 'paused' && (
                <button onClick={() => resumeMut.mutate(bot.id)} title="Reanudar"
                  className="p-1.5 text-emerald-400 hover:bg-emerald-600/20 rounded-lg transition-colors">
                  <Play size={15} />
                </button>
              )}
              {(bot.is_running || bot.status === 'paused') && (
                <button onClick={() => stopMut.mutate(bot.id)} title="Detener"
                  className="p-1.5 text-gray-400 hover:bg-gray-700 rounded-lg transition-colors">
                  <Square size={15} />
                </button>
              )}
              <button onClick={() => deleteMut.mutate(bot.id)} title="Eliminar"
                className="p-1.5 text-red-400 hover:bg-red-600/20 rounded-lg transition-colors">
                <Trash2 size={15} />
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Modal crear bot */}
      {showForm && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="bg-gray-900 border border-gray-700 rounded-2xl p-6 w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-5">
              <h2 className="text-base font-semibold text-gray-100">Nuevo bot</h2>
              <button onClick={() => setShowForm(false)} className="text-gray-500 hover:text-gray-300"><X size={18} /></button>
            </div>

            <div className="space-y-3 text-sm">
              {[
                { label: 'Nombre',   key: 'name',     type: 'text' },
                { label: 'Símbolo',  key: 'symbol',   type: 'text' },
                { label: 'Cantidad', key: 'quantity', type: 'number' },
                { label: 'Intervalo tick (seg)', key: 'tick_interval_sec', type: 'number' },
                { label: 'Umbral weighted (%)',  key: 'weighted_threshold', type: 'number' },
              ].map(({ label, key, type }) => (
                <label key={key} className="block">
                  <span className="text-xs text-gray-400">{label}</span>
                  <input type={type} value={(form as any)[key]}
                    onChange={(e) => setForm((f) => ({ ...f, [key]: type === 'number' ? Number(e.target.value) : e.target.value }))}
                    className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-100 focus:outline-none focus:border-emerald-500"
                  />
                </label>
              ))}

              {[
                { label: 'Plataforma', key: 'platform', opts: ['binance', 'kraken', 'polymarket'] },
                { label: 'Modo',       key: 'mode',     opts: ['SIMULATED', 'REAL'] },
                { label: 'Agregación', key: 'aggregation_mode', opts: ['ANY', 'CONSENSUS', 'WEIGHTED'] },
              ].map(({ label, key, opts }) => (
                <label key={key} className="block">
                  <span className="text-xs text-gray-400">{label}</span>
                  <select value={(form as any)[key]}
                    onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
                    className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-100 focus:outline-none focus:border-emerald-500"
                  >
                    {opts.map((o) => <option key={o}>{o}</option>)}
                  </select>
                </label>
              ))}

              {strategies.length > 0 && (
                <div>
                  <span className="text-xs text-gray-400">Estrategias</span>
                  <div className="mt-1 space-y-1">
                    {strategies.map((s) => (
                      <label key={s.id} className="flex items-center gap-2 cursor-pointer">
                        <input type="checkbox" checked={form.strategy_ids.includes(s.id)}
                          onChange={() => toggleStrategy(s.id)}
                          className="accent-emerald-500"
                        />
                        <span className="text-gray-300 text-xs">{s.name}</span>
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {createMut.error && (
              <p className="mt-3 text-xs text-red-400">{(createMut.error as any).response?.data?.detail ?? 'Error'}</p>
            )}

            <div className="flex gap-3 mt-5">
              <button onClick={() => setShowForm(false)}
                className="flex-1 bg-gray-700 hover:bg-gray-600 text-gray-200 py-2 rounded-lg text-sm transition-colors">
                Cancelar
              </button>
              <button onClick={() => createMut.mutate(form)} disabled={!form.name || createMut.isPending}
                className="flex-1 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white py-2 rounded-lg text-sm font-medium transition-colors">
                {createMut.isPending ? 'Creando...' : 'Crear'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
