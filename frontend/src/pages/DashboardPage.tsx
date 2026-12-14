import { useQuery } from '@tanstack/react-query'
import { botsService } from '../services/bots'
import { strategiesService } from '../services/strategies'
import { connectorsService } from '../services/connectors'
import StatCard from '../components/StatCard'
import { Activity } from 'lucide-react'

export default function DashboardPage() {
  const { data: bots }        = useQuery({ queryKey: ['bots'],       queryFn: botsService.list })
  const { data: strategies }  = useQuery({ queryKey: ['strategies'], queryFn: strategiesService.list })
  const { data: connectors }  = useQuery({ queryKey: ['connectors'], queryFn: connectorsService.list })

  const running   = bots?.filter((b) => b.is_running).length ?? 0
  const connected = connectors?.filter((c) => c.status === 'connected').length ?? 0

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold text-gray-100">Dashboard</h1>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Bots activos"      value={running}                    accent={running > 0} />
        <StatCard label="Bots totales"      value={bots?.length ?? '—'}        />
        <StatCard label="Estrategias"       value={strategies?.length ?? '—'}  />
        <StatCard label="Conectores online" value={connected}                  />
      </div>

      <div className="bg-gray-800/60 border border-gray-700/50 rounded-xl p-5">
        <div className="flex items-center gap-2 mb-4">
          <Activity size={16} className="text-emerald-400" />
          <h2 className="text-sm font-medium text-gray-200">Bots</h2>
        </div>
        {!bots?.length
          ? <p className="text-sm text-gray-500">No hay bots creados aún. Ve a <span className="text-emerald-400">Bots</span> para crear uno.</p>
          : (
            <table className="w-full text-sm">
              <thead>
                <tr className="text-xs text-gray-500 border-b border-gray-700">
                  <th className="text-left pb-2">Nombre</th>
                  <th className="text-left pb-2">Símbolo</th>
                  <th className="text-left pb-2">Modo</th>
                  <th className="text-left pb-2">Estado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-700/50">
                {bots.map((bot) => (
                  <tr key={bot.id} className="text-gray-300">
                    <td className="py-2">{bot.name}</td>
                    <td className="py-2 font-mono text-xs">{bot.symbol}</td>
                    <td className="py-2 text-xs">{bot.mode}</td>
                    <td className="py-2">
                      <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${
                        bot.is_running ? 'bg-emerald-600/20 text-emerald-400' :
                        bot.status === 'error' ? 'bg-red-600/20 text-red-400' :
                        'bg-gray-700 text-gray-400'
                      }`}>
                        {bot.is_running ? 'running' : bot.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </div>
    </div>
  )
}
