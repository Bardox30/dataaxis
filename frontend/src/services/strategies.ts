import { api } from './api'

export interface Strategy {
  id: string; name: string; entry_function: string
  direction_type: string; markets: string[]; has_score: boolean
  version: number; uploaded_at: string
}

export const strategiesService = {
  list:   ()            => api.get<Strategy[]>('/strategies').then((r) => r.data),
  upload: (file: File)  => {
    const fd = new FormData()
    fd.append('file', file)
    return api.post<{ id: string; name: string; entry_function: string }>('/strategies/upload', fd).then((r) => r.data)
  },
  delete: (id: string)  => api.delete(`/strategies/${id}`),
}
