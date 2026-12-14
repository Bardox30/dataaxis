import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuth } from './hooks/useAuth'
import Layout from './components/Layout'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import BotsPage from './pages/BotsPage'
import StrategiesPage from './pages/StrategiesPage'
import ConnectorsPage from './pages/ConnectorsPage'
import BacktestingPage from './pages/BacktestingPage'
import ObservabilityPage from './pages/ObservabilityPage'

function PrivateRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuth()
  return isAuthenticated ? <>{children}</> : <Navigate to="/login" replace />
}

export default function App() {
  const { isAuthenticated, logout } = useAuth()

  return (
    <Routes>
      <Route path="/login" element={isAuthenticated ? <Navigate to="/" replace /> : <LoginPage />} />
      <Route
        path="/"
        element={
          <PrivateRoute>
            <Layout onLogout={logout} />
          </PrivateRoute>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="bots" element={<BotsPage />} />
        <Route path="strategies" element={<StrategiesPage />} />
        <Route path="connectors" element={<ConnectorsPage />} />
        <Route path="backtesting" element={<BacktestingPage />} />
        <Route path="observability" element={<ObservabilityPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
