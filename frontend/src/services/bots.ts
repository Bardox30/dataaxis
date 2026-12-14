import { api } from './api'

export interface Bot {
  id: string; name: string; platform: string; symbol: string
  mode: string; aggregation_mode: string; weighted_threshold: number
  max_daily_loss?: number; max_ops_per_hour?: number
  tick_interval_sec: number; quantity: number
  status: string; error_msg?: string; is_running: boolean
}
export interface BotCreate {
  name: string; platform: string; symbol: string
  mode: string; aggregation_mode: string; weighted_threshold: number
  max_daily_loss?: number; max_ops_per_hour?: number
  tick_interval_sec: number; quantity: number
  strategy_ids: string[]
}

export const botsService = {
  list:   ()              => api.get<Bot[]>('/bots').then((r) => r.data),
  get:    (id: string)    => api.get<Bot>(`/bots/${id}`).then((r) => r.data),
  create: (body: BotCreate) => api.post<Bot>('/bots', body).then((r) => r.data),
  delete: (id: string)    => api.delete(`/bots/${id}`),
  start:  (id: string)    => api.post(`/bots/${id}/start`),
  pause:  (id: string)    => api.post(`/bots/${id}/pause`),
  resume: (id: string)    => api.post(`/bots/${id}/resume`),
  stop:   (id: string)    => api.post(`/bots/${id}/stop`),
}
