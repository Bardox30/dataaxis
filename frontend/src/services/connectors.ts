import { api } from './api'

export interface Connector {
  id: string; platform: string; account_label: string
  account_id: string; is_testnet: boolean; is_active: boolean; status: string; error_msg?: string
}
export interface ConnectorCreate {
  platform: string; account_label: string; account_id: string
  api_key: string; api_secret: string; is_testnet: boolean; api_passphrase?: string
}

export const connectorsService = {
  list:       ()                     => api.get<Connector[]>('/connectors').then((r) => r.data),
  create:     (body: ConnectorCreate) => api.post<Connector>('/connectors', body).then((r) => r.data),
  connect:    (id: string)           => api.post<Connector>(`/connectors/${id}/connect`).then((r) => r.data),
  disconnect: (id: string)           => api.post<Connector>(`/connectors/${id}/disconnect`).then((r) => r.data),
}
