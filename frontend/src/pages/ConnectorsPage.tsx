import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { connectorsService } from '../services/connectors'
import type { ConnectorCreate } from '../services/connectors'
import { Plus, Link, LinkIcon, X } from 'lucide-react'

const BLANK: ConnectorCreate = { platform: 'binance', account_label: '', account_id: '', api_key: '', api_secret: '', is_testnet: false }

export default function ConnectorsPage() {
  const qc = useQueryClient()
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState<ConnectorCreate>(BLANK)

  const { data: connectors = [], isLoading } = useQuery({
    queryKey: ['connectors'], queryFn: connectorsService.list,
  })
  const invalidate = () => qc.invalidateQueries({ queryKey: ['connectors'] })

  const createMut     = useMutation({ mutationFn: connectorsService.create,     onSuccess: () => { invalidate(); setShowForm(false); setForm(BLANK) } })
  const connectMut    = useMutation({ mutationFn: connectorsService.connect,     onSuccess: invalidate })
  const disconnectMut = useMutation({ mutationFn: connectorsService.disconnect,  onSuccess: invalidate })

  const field = (label: string, key: keyof ConnectorCreate, type = 'text') => (
    <label key={key} className="block">
      <span className="text-xs text-gray-400">{label}</span>
      <input type={type} value={(form[key] as string) ?? ''}
        onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
        className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-emerald-500"
      />
    </label>
  )

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-gray-100">Conectores</h1>
        <button onClick={() => setShowForm(true)}
          className="flex items-center gap-2 bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors">
          <Plus size={15} /> Nuevo conector
        </button>
      </div>

      {isLoading && <p className="text-sm text-gray-500">Cargando...</p>}
      {!isLoading && !connectors.length && (
        <p className="text-sm text-gray-500">Sin conectores. Añade uno para operar con un exchange.</p>
      )}

      <div className="space-y-3">
        {connectors.map((c) => (
          <div key={c.id} className="bg-gray-800/60 border border-gray-700/50 rounded-xl p-4 flex items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-medium text-gray-100">{c.account_label}</span>
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                  c.status === 'connected' ? 'bg-emerald-600/20 text-emerald-400' :
                  c.status === 'error'     ? 'bg-red-600/20 text-red-400' :
                  'bg-gray-700 text-gray-400'
                }`}>{c.status}</span>
                {c.is_testnet && (
                  <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-yellow-600/20 text-yellow-400">
                    testnet
                  </span>
                )}
              </div>
              <p className="text-xs text-gray-500 mt-0.5">{c.platform} · {c.account_id}</p>
              {c.error_msg && <p className="text-xs text-red-400 mt-1">{c.error_msg}</p>}
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {c.status !== 'connected'
                ? <button onClick={() => connectMut.mutate(c.id)} title="Conectar"
                    className="p-1.5 text-emerald-400 hover:bg-emerald-600/20 rounded-lg transition-colors">
                    <Link size={15} />
                  </button>
                : <button onClick={() => disconnectMut.mutate(c.id)} title="Desconectar"
                    className="p-1.5 text-yellow-400 hover:bg-yellow-600/20 rounded-lg transition-colors">
                    <LinkIcon size={15} />
                  </button>
              }
            </div>
          </div>
        ))}
      </div>

      {showForm && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="bg-gray-900 border border-gray-700 rounded-2xl p-6 w-full max-w-md">
            <div className="flex items-center justify-between mb-5">
              <h2 className="text-base font-semibold text-gray-100">Nuevo conector</h2>
              <button onClick={() => setShowForm(false)} className="text-gray-500 hover:text-gray-300"><X size={18} /></button>
            </div>
            <div className="space-y-3">
              <label className="block">
                <span className="text-xs text-gray-400">Plataforma</span>
                <select value={form.platform} onChange={(e) => setForm((f) => ({ ...f, platform: e.target.value }))}
                  className="mt-1 w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-gray-100 focus:outline-none focus:border-emerald-500">
                  {['binance', 'kraken', 'polymarket'].map((p) => <option key={p}>{p}</option>)}
                </select>
              </label>
              {field('Etiqueta',   'account_label')}
              {field('Account ID', 'account_id')}
              {field('API Key',    'api_key',    'password')}
              {field('API Secret', 'api_secret', 'password')}
              {form.platform === 'polymarket' && field('API Passphrase', 'api_passphrase', 'password')}
              {form.platform === 'binance' && (
                <label className="flex items-center gap-2 pt-1">
                  <input type="checkbox" checked={form.is_testnet}
                    onChange={(e) => setForm((f) => ({ ...f, is_testnet: e.target.checked }))}
                    className="rounded border-gray-700 bg-gray-800 text-emerald-500 focus:ring-emerald-500"
                  />
                  <span className="text-xs text-gray-400">Usar Testnet (sin dinero real)</span>
                </label>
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
              <button onClick={() => createMut.mutate(form)}
                disabled={!form.account_label || !form.api_key || createMut.isPending}
                className="flex-1 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white py-2 rounded-lg text-sm font-medium transition-colors">
                {createMut.isPending ? 'Guardando...' : 'Guardar'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
