import { Outlet, NavLink } from 'react-router-dom'
import { LayoutDashboard, Bot, BookOpen, Plug, FlaskConical, Activity, LogOut } from 'lucide-react'

const nav = [
  { to: '/',              label: 'Dashboard',      icon: LayoutDashboard, end: true },
  { to: '/bots',          label: 'Bots',           icon: Bot },
  { to: '/strategies',    label: 'Estrategias',    icon: BookOpen },
  { to: '/connectors',    label: 'Conectores',     icon: Plug },
  { to: '/backtesting',   label: 'Backtesting',    icon: FlaskConical },
  { to: '/observability', label: 'Observabilidad', icon: Activity },
]

export default function Layout({ onLogout }: { onLogout: () => void }) {
  return (
    <div className="flex h-screen bg-gray-950 text-gray-100">
      {/* Sidebar */}
      <aside className="w-56 flex flex-col bg-gray-900 border-r border-gray-800">
        <div className="px-5 py-4 border-b border-gray-800">
          <span className="text-lg font-bold text-emerald-400 tracking-wide">DataAxis</span>
        </div>
        <nav className="flex-1 px-3 py-4 space-y-1">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-emerald-600/20 text-emerald-400'
                    : 'text-gray-400 hover:bg-gray-800 hover:text-gray-100'
                }`
              }
            >
              <Icon size={16} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="px-3 py-4 border-t border-gray-800">
          <button
            onClick={onLogout}
            className="flex items-center gap-3 px-3 py-2 w-full rounded-lg text-sm font-medium text-gray-400 hover:bg-gray-800 hover:text-red-400 transition-colors"
          >
            <LogOut size={16} />
            Cerrar sesión
          </button>
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 overflow-y-auto p-6">
        <Outlet />
      </main>
    </div>
  )
}
