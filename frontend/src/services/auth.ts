import { api } from './api'

export interface TokenResponse { access_token: string; token_type: string }

export const authService = {
  register: (email: string, password: string) =>
    api.post<TokenResponse>('/auth/register', { email, password }).then((r) => r.data),

  login: (email: string, password: string) =>
    api.post<TokenResponse>('/auth/login', { email, password }).then((r) => r.data),
}
