import { api } from './api'

export interface TradeFeedItem {
  timestamp: number; side: 'BUY' | 'SELL'; market_title: string; event_slug: string; outcome: string
  size: number; price: number; usd_value: number
  wallet: string; trader_name: string; slug: string; tx_hash: string
}

export interface UpDownResult {
  slug: string; asset: string; question: string
  resolve_ts: number; closed: boolean; winner: 'UP' | 'DOWN' | null
}

export interface UpDownSummary {
  up_wins: number; down_wins: number; pending: number; total: number
}

export interface TradesQuery {
  minutes: number; market?: string; side?: 'BUY' | 'SELL'; min_usd?: number; limit?: number
}

export interface PriceCandle {
  timestamp: number; open: number; high: number; low: number; close: number; volume: number
}

export interface PriceSeries {
  symbol: string; interval: string; candles: PriceCandle[]
}

export interface CurrentRound {
  slug: string; question: string; closed: boolean; winner: 'UP' | 'DOWN' | null
  up_price: number | null; down_price: number | null; asset: string
}

export interface Prediction {
  id: string; asset: string; round_slug: string; question: string
  direction: 'UP' | 'DOWN'; amount_usd: number; entry_price: number
  resolved: boolean; winner: 'UP' | 'DOWN' | null; profit_usd: number | null
  created_at: string; resolved_at: string | null
}

export interface PredictionsSummary {
  total_profit_usd: number; wins: number; losses: number; pending: number; total: number
}

export interface PredictionCreate {
  asset: string; round_slug: string; direction: 'UP' | 'DOWN'; amount_usd: number
}

export interface LiveRound {
  asset: string; slug: string; question: string; resolve_ts: number; start_ts: number
  strike_price: number | null; current_price: number | null
  up_price: number | null; down_price: number | null
}

export const observabilityService = {
  trades: (q: TradesQuery) =>
    api.get<TradeFeedItem[]>('/observability/trades', { params: q }).then((r) => r.data),

  updown: (asset: string, minutes: number) =>
    api.get<UpDownResult[]>('/observability/updown', { params: { asset, minutes } }).then((r) => r.data),

  updownSummary: (asset: string, minutes: number) =>
    api.get<Record<string, UpDownSummary>>('/observability/updown/summary', { params: { asset, minutes } }).then((r) => r.data),

  price: (asset: string, minutes: number) =>
    api.get<PriceSeries>('/observability/price', { params: { asset, minutes } }).then((r) => r.data),

  currentRound: (asset: string) =>
    api.get<CurrentRound>('/observability/updown/current', { params: { asset } }).then((r) => r.data),

  liveRound: (asset: string) =>
    api.get<LiveRound>('/observability/updown/live', { params: { asset } }).then((r) => r.data),

  liveRoundHistory: (asset: string) =>
    api.get<{ time: number; value: number }[]>('/observability/updown/live/history', { params: { asset } }).then((r) => r.data),

  createPrediction: (body: PredictionCreate) =>
    api.post<Prediction>('/observability/predictions', body).then((r) => r.data),

  predictions: (minutes: number, asset?: string) =>
    api.get<{ predictions: Prediction[]; summary: PredictionsSummary }>(
      '/observability/predictions', { params: { minutes, asset } },
    ).then((r) => r.data),

  deletePrediction: (id: string) =>
    api.delete(`/observability/predictions/${id}`),
}
