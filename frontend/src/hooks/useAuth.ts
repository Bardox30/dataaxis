import { useState, useCallback } from 'react'
import { authService } from '../services/auth'

export function useAuth() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('token'))

  const login = useCallback(async (email: string, password: string) => {
    const data = await authService.login(email, password)
    localStorage.setItem('token', data.access_token)
    setToken(data.access_token)
  }, [])

  const register = useCallback(async (email: string, password: string) => {
    const data = await authService.register(email, password)
    localStorage.setItem('token', data.access_token)
    setToken(data.access_token)
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem('token')
    setToken(null)
  }, [])

  return { token, isAuthenticated: !!token, login, register, logout }
}
