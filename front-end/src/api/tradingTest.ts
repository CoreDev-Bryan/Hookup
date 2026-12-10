// Built-in trading qualification test (back-end: tradingtest/views.py)
import type { HistoryRange, TestAnswers, TradingHistory, TradingOverview, TradingQuestions, TradingRunState } from '../types'
import { api } from './client'

const base = (applicationId: number) => `/trading-test/${applicationId}`

export const tradingTestApi = {
  overview: (id: number) => api<TradingOverview>(`${base(id)}/`),
  start: (id: number) => api<TradingOverview>(`${base(id)}/start/`, 'POST'),

  run: (id: number, order: number) => api<TradingRunState>(`${base(id)}/runs/${order}/`),
  /** Up to 6 months of history before the latest candle on screen (grouped into bigger candles). */
  history: (id: number, order: number, range: HistoryRange) =>
    api<TradingHistory>(`${base(id)}/runs/${order}/history/?range=${range}`),
  begin: (id: number, order: number) => api<TradingRunState>(`${base(id)}/runs/${order}/begin/`, 'POST'),
  order: (
    id: number,
    order: number,
    data: { side: 'long' | 'short'; risk_pct: number; stop: number; take_profit?: number | null; reasoning: string },
  ) => api<TradingRunState>(`${base(id)}/runs/${order}/order/`, 'POST', data),
  modify: (id: number, order: number, data: { stop: number; take_profit?: number | null }) =>
    api<TradingRunState>(`${base(id)}/runs/${order}/modify/`, 'POST', data),
  close: (id: number, order: number) => api<TradingRunState>(`${base(id)}/runs/${order}/close/`, 'POST'),

  questions: (id: number) => api<TradingQuestions>(`${base(id)}/questions/`),
  submit: (id: number, answers: TestAnswers) => api<TradingOverview>(`${base(id)}/submit/`, 'POST', { answers }),
}
