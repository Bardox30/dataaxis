import { useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { strategiesService } from '../services/strategies'
import { formatDate } from '../utils/datetime'
import { Upload, Trash2 } from 'lucide-react'

export default function StrategiesPage() {
  const qc = useQueryClient()
  const fileRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadErr, setUploadErr] = useState('')

  const { data: strategies = [], isLoading } = useQuery({
    queryKey: ['strategies'], queryFn: strategiesService.list,
  })

  const deleteMut = useMutation({
    mutationFn: strategiesService.delete,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['strategies'] }),
  })

  async function handleFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    setUploading(true); setUploadErr('')
    try {
      await strategiesService.upload(file)
      qc.invalidateQueries({ queryKey: ['strategies'] })
    } catch (err: any) {
      setUploadErr(err.response?.data?.detail ?? 'Error al subir')
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-gray-100">Estrategias</h1>
        <div>
          <input ref={fileRef} type="file" accept=".py" onChange={handleFile} className="hidden" />
          <button
            onClick={() => fileRef.current?.click()} disabled={uploading}
            className="flex items-center gap-2 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors"
          >
            <Upload size={15} />
            {uploading ? 'Subiendo...' : 'Subir .py'}
          </button>
        </div>
      </div>

      {uploadErr && <p className="text-sm text-red-400">{uploadErr}</p>}

      {isLoading && <p className="text-sm text-gray-500">Cargando...</p>}

      {!isLoading && !strategies.length && (
        <p className="text-sm text-gray-500">Sin estrategias. Sube un archivo .py con la función <code className="text-emerald-400">get_signal</code> o <code className="text-emerald-400">get_signals</code>.</p>
      )}

      <div className="space-y-3">
        {strategies.map((s) => (
          <div key={s.id} className="bg-gray-800/60 border border-gray-700/50 rounded-xl p-4 flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-gray-100">{s.name}</p>
              <p className="text-xs text-gray-500 mt-0.5">
                {s.direction_type} · entrada: <span className="font-mono text-emerald-400">{s.entry_function}</span>
                {s.has_score && <span className="ml-2 text-yellow-400">con score</span>}
                {' · '}v{s.version}
                {' · '}{formatDate(s.uploaded_at)}
              </p>
              {s.markets.length > 0 && (
                <div className="flex gap-1 mt-1">
                  {s.markets.map((m) => (
                    <span key={m} className="px-1.5 py-0.5 bg-gray-700 text-gray-400 text-xs rounded">{m}</span>
                  ))}
                </div>
              )}
            </div>
            <button onClick={() => deleteMut.mutate(s.id)}
              className="p-1.5 text-red-400 hover:bg-red-600/20 rounded-lg transition-colors shrink-0">
              <Trash2 size={15} />
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}
