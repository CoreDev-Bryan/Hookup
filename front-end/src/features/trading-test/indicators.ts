/**
 * Indicators for the trading test's full-screen view (RunView → "Indicators").
 * They only ever use the candles already on screen (the server never sends future candles),
 * so they show nothing the candidate couldn't work out themselves.
 *
 *   rsi()          RSI (Wilder), default 14 candles
 *   orderBlocks()  smart-money "order blocks": the last opposite candle before a strong move that
 *                  breaks the recent swing; the zone stays until price closes through it
 *   fairValueGaps() 3-candle gaps (candle 1's high below candle 3's low, or the reverse);
 *                  the zone stays until price fills it
 * Only the newest open zone per side is drawn (`keep`), and zones overlapping a newer one are skipped.
 */
import type { Candle } from '../../types'

export interface Zone {
  kind: 'ob' | 'fvg'
  side: 'bull' | 'bear'
  from: number // first candle of the zone
  to: number // last candle it reaches (the latest candle while it is still open)
  low: number
  high: number
}

const OPEN = 0
const HIGH = 1
const LOW = 2
const CLOSE = 3

export function rsi(candles: Candle[], period = 14): (number | null)[] {
  const out: (number | null)[] = candles.map(() => null)
  if (candles.length <= period) return out
  let gain = 0
  let loss = 0
  for (let i = 1; i <= period; i++) {
    const change = candles[i][CLOSE] - candles[i - 1][CLOSE]
    gain += Math.max(change, 0)
    loss += Math.max(-change, 0)
  }
  gain /= period
  loss /= period
  const value = () => (loss === 0 ? 100 : 100 - 100 / (1 + gain / loss))
  out[period] = value()
  for (let i = period + 1; i < candles.length; i++) {
    const change = candles[i][CLOSE] - candles[i - 1][CLOSE]
    gain = (gain * (period - 1) + Math.max(change, 0)) / period
    loss = (loss * (period - 1) + Math.max(-change, 0)) / period
    out[i] = value()
  }
  return out
}

/** Average candle range of the last `period` candles before i (a simple volatility yardstick). */
function averageRange(candles: Candle[], i: number, period = 14): number {
  const from = Math.max(0, i - period)
  const rows = candles.slice(from, Math.max(from + 1, i))
  return rows.reduce((sum, c) => sum + (c[HIGH] - c[LOW]), 0) / rows.length
}

export function orderBlocks(candles: Candle[], keep = 1, lookback = 10): Zone[] {
  const found: Zone[] = []
  for (let i = lookback; i < candles.length - 3; i++) {
    const c = candles[i]
    const range = averageRange(candles, i)
    const after = candles.slice(i + 1, i + 4)
    const swingHigh = Math.max(...candles.slice(i - lookback, i).map((r) => r[HIGH]))
    const swingLow = Math.min(...candles.slice(i - lookback, i).map((r) => r[LOW]))
    const top = Math.max(...after.map((r) => r[CLOSE]))
    const bottom = Math.min(...after.map((r) => r[CLOSE]))
    // bullish: a red candle, then a strong push up that closes above the recent swing high
    if (c[CLOSE] < c[OPEN] && top - c[HIGH] > 1.5 * range && top > swingHigh) {
      found.push({ kind: 'ob', side: 'bull', from: i, to: i, low: c[LOW], high: c[HIGH] })
    }
    // bearish: a green candle, then a strong push down that closes below the recent swing low
    if (c[CLOSE] > c[OPEN] && c[LOW] - bottom > 1.5 * range && bottom < swingLow) {
      found.push({ kind: 'ob', side: 'bear', from: i, to: i, low: c[LOW], high: c[HIGH] })
    }
  }
  const open = stillOpen(candles, found, (zone, candle) =>
    zone.side === 'bull' ? candle[CLOSE] < zone.low : candle[CLOSE] > zone.high,
  )
  return newest(open, keep)
}

export function fairValueGaps(candles: Candle[], keep = 1): Zone[] {
  const found: Zone[] = []
  for (let i = 1; i < candles.length - 1; i++) {
    const before = candles[i - 1]
    const next = candles[i + 1]
    const minSize = 0.25 * averageRange(candles, i)
    if (next[LOW] - before[HIGH] > minSize) {
      found.push({ kind: 'fvg', side: 'bull', from: i - 1, to: i + 1, low: before[HIGH], high: next[LOW] })
    }
    if (before[LOW] - next[HIGH] > minSize) {
      found.push({ kind: 'fvg', side: 'bear', from: i - 1, to: i + 1, low: next[HIGH], high: before[LOW] })
    }
  }
  const open = stillOpen(candles, found, (zone, candle) =>
    zone.side === 'bull' ? candle[LOW] <= zone.low : candle[HIGH] >= zone.high,
  )
  return newest(open, keep)
}

/** The newest `keep` zones per side, skipping zones that overlap a newer one (keeps the chart readable). */
function newest(zones: Zone[], keep: number): Zone[] {
  const kept: Zone[] = []
  for (const zone of [...zones].reverse()) {
    const sameSide = kept.filter((k) => k.side === zone.side)
    if (sameSide.length >= keep) continue
    if (kept.some((k) => zone.low < k.high && zone.high > k.low)) continue
    kept.push(zone)
  }
  return kept.reverse()
}

/** Keep the zones price hasn't broken / filled yet, stretched to the latest candle. */
function stillOpen(candles: Candle[], zones: Zone[], broken: (zone: Zone, candle: Candle) => boolean): Zone[] {
  const last = candles.length - 1
  return zones.filter((zone) => {
    for (let i = zone.to + 1; i <= last; i++) if (broken(zone, candles[i])) return false
    zone.to = last
    return true
  })
}
