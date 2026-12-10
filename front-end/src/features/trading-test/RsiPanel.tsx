/**
 * RSI panel under the price chart (full-screen indicators). Same width, x-axis and side margins as
 * CandleChart, so each RSI point sits under its candle. 70 / 30 lines with the band between them
 * shaded, a dashed 50 line, and the latest value as a badge on the right.
 */
import { useMemo } from 'react'
import type { Candle } from '../../types'
import { PAD, useWidth } from './chartLayout'
import { rsi } from './indicators'
import styles from './TradingTest.module.css'

interface Props {
  candles: Candle[]
  totalBars: number
  period?: number
  height?: number
}

const TOP = 22 // room for the title
const BOTTOM = 8

export function RsiPanel({ candles, totalBars, period = 14, height = 120 }: Props) {
  const [box, W] = useWidth(860)
  const values = useMemo(() => rsi(candles, period), [candles, period])
  const plotW = W - PAD.left - PAD.right
  const plotH = height - TOP - BOTTOM
  const slot = plotW / Math.max(totalBars, 1)
  const x = (bar: number) => PAD.left + slot * (bar + 0.5)
  const y = (v: number) => TOP + ((100 - v) / 100) * plotH

  const points = values.flatMap((v, i) => (v === null ? [] : [`${x(i).toFixed(1)},${y(v).toFixed(1)}`]))
  const latest = [...values].reverse().find((v) => v !== null) ?? null
  const tone = latest === null ? '' : latest >= 70 ? styles.rsiHot : latest <= 30 ? styles.rsiCold : ''

  return (
    <div ref={box} className={styles.chartFrame}>
      <svg
        className={styles.chart}
        width={W}
        height={height}
        viewBox={`0 0 ${W} ${height}`}
        role="img"
        aria-label={`RSI ${period}${latest === null ? '' : `: ${latest.toFixed(1)}`}`}
      >
        <text x={PAD.left + 2} y={14} className={styles.rsiTitle}>
          RSI ({period})
        </text>
        <rect x={PAD.left} y={y(70)} width={plotW} height={y(30) - y(70)} className={styles.rsiBand} />
        <line x1={PAD.left} x2={PAD.left + plotW} y1={y(70)} y2={y(70)} className={styles.rsiLimit} />
        <line x1={PAD.left} x2={PAD.left + plotW} y1={y(30)} y2={y(30)} className={styles.rsiLimit} />
        <line x1={PAD.left} x2={PAD.left + plotW} y1={y(50)} y2={y(50)} className={styles.rsiMid} />
        {[70, 50, 30]
          .filter((v) => latest === null || Math.abs(y(v) - y(latest)) > 13) // not under the value badge
          .map((v) => (
            <text key={v} x={W - PAD.right + 6} y={y(v) + 4} className={styles.axis}>
              {v}
            </text>
          ))}
        {points.length > 1 && <polyline points={points.join(' ')} className={styles.rsiLine} />}
        {latest === null ? (
          <text x={PAD.left + plotW / 2} y={y(50) - 6} textAnchor="middle" className={styles.axis}>
            needs {period + 1} candles
          </text>
        ) : (
          <g className={`${styles.rsiBadge} ${tone}`}>
            <rect x={W - PAD.right + 1} y={y(latest) - 9} width={PAD.right - 2} height={18} rx={4} />
            <text x={W - PAD.right + 6} y={y(latest) + 4}>
              {latest.toFixed(1)}
            </text>
          </g>
        )}
      </svg>
    </div>
  )
}
