/**
 * Candlestick chart (plain SVG, no library) for the trading test.
 *   - the x-axis always spans the whole scenario (totalBars), so it doesn't jump as candles arrive;
 *     the empty right side is the part not revealed yet
 *   - dashed line where the replay starts (after the warm-up candles)
 *   - trades: ▲ long / ▼ short at the entry, ● at the exit
 *   - levels: horizontal lines for the open position (entry, stop, take-profit)
 *   - zones (full-screen indicators): order blocks and fair value gaps as shaded bands
 *   - boxes (full-screen indicators): each trade's target zone (green) and stop zone (red)
 * Prices are the rescaled ones the server sends.
 * The chart is as wide as its box (it redraws when the box changes size, e.g. in full screen),
 * and `height` pixels high.
 */
import { useMemo } from 'react'
import type { Candle } from '../../types'
import { niceTicks, PAD, useWidth } from './chartLayout'
import type { Zone } from './indicators'
import styles from './TradingTest.module.css'

export interface ChartTrade {
  side: 'long' | 'short'
  entryBar: number | null
  entryPrice: number | null
  exitBar: number | null
  exitPrice: number | null
  label?: string
}

export interface ChartLevel {
  price: number
  label: string
  tone: 'entry' | 'stop' | 'target'
}

/** A trade's risk/reward box: from the entry candle to the exit (or the latest) candle. */
export interface ChartBox {
  from: number
  to: number
  low: number
  high: number
  tone: 'profit' | 'loss'
}

interface Props {
  candles: Candle[]
  totalBars: number
  warmupBars: number
  trades?: ChartTrade[]
  levels?: ChartLevel[]
  zones?: Zone[]
  boxes?: ChartBox[]
  height?: number
}

const ZONE_LABEL = { ob: 'OB', fvg: 'FVG' }

export function CandleChart({
  candles,
  totalBars,
  warmupBars,
  trades = [],
  levels = [],
  zones = [],
  boxes = [],
  height = 360,
}: Props) {
  const [box, W] = useWidth(860)
  const H = Math.max(220, Math.round(height))
  const plotW = W - PAD.left - PAD.right
  const plotH = H - PAD.top - PAD.bottom
  const slot = plotW / Math.max(totalBars, 1)

  const { low, high } = useMemo(() => {
    let lo = Infinity
    let hi = -Infinity
    for (const [, h, l] of candles) {
      lo = Math.min(lo, l)
      hi = Math.max(hi, h)
    }
    for (const lv of levels) {
      lo = Math.min(lo, lv.price)
      hi = Math.max(hi, lv.price)
    }
    for (const b of boxes) {
      lo = Math.min(lo, b.low)
      hi = Math.max(hi, b.high)
    }
    if (!Number.isFinite(lo)) return { low: 99, high: 101 }
    const pad = (hi - lo) * 0.08 || 0.5
    return { low: lo - pad, high: hi + pad }
  }, [candles, levels, boxes])

  const x = (bar: number) => PAD.left + slot * (bar + 0.5)
  const y = (price: number) => PAD.top + ((high - price) / (high - low)) * plotH
  const body = Math.max(1, slot * 0.62)
  const last = candles[candles.length - 1]
  const badges = [...levels.map((lv) => lv.price), ...(last && candles.length < totalBars ? [last[3]] : [])]

  return (
    <div ref={box} className={styles.chartFrame}>
      <svg className={styles.chart} width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Price chart">
        {/* not revealed yet */}
        {candles.length < totalBars && (
          <rect
            x={PAD.left + slot * candles.length}
            y={PAD.top}
            width={slot * (totalBars - candles.length)}
            height={plotH}
            className={styles.future}
          />
        )}

        {niceTicks(low, high, Math.max(4, Math.min(10, Math.round(plotH / 55)))).map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} className={styles.grid} />
            {/* skip a label that would sit under a price badge */}
            {badges.every((b) => Math.abs(y(b) - y(t)) > 14) && (
              <text x={W - PAD.right + 6} y={y(t) + 4} className={styles.axis}>
                {t.toFixed(2)}
              </text>
            )}
          </g>
        ))}

        {/* indicators: order blocks / fair value gaps, then the trades' target and stop boxes */}
        {zones.map((z, i) => (
          <g key={`z${i}`} className={styles[`zone_${z.kind}_${z.side}`]}>
            <rect
              x={x(z.from) - slot / 2}
              y={y(z.high)}
              width={slot * (z.to - z.from + 1)}
              height={Math.max(2, y(z.low) - y(z.high))}
            />
            <text x={x(z.to) - slot / 2 - 4} y={(y(z.high) + y(z.low)) / 2 + 4} textAnchor="end">
              {ZONE_LABEL[z.kind]}
            </text>
          </g>
        ))}
        {boxes.map((b, i) => (
          <rect
            key={`b${i}`}
            className={b.tone === 'profit' ? styles.boxProfit : styles.boxLoss}
            x={x(b.from) - slot / 2}
            y={y(b.high)}
            width={slot * (b.to - b.from + 1)}
            height={Math.max(1, y(b.low) - y(b.high))}
          />
        ))}

        {warmupBars > 0 && warmupBars < totalBars && (
          <g>
            <line
              x1={PAD.left + slot * warmupBars}
              x2={PAD.left + slot * warmupBars}
              y1={PAD.top}
              y2={PAD.top + plotH}
              className={styles.divider}
            />
            <text x={PAD.left + slot * warmupBars + 4} y={H - 6} className={styles.axis}>
              replay →
            </text>
          </g>
        )}

        {candles.map(([o, h, l, c], i) => {
          const up = c >= o
          return (
            <g key={i} className={up ? styles.up : styles.down}>
              <line x1={x(i)} x2={x(i)} y1={y(h)} y2={y(l)} />
              <rect
                x={x(i) - body / 2}
                y={y(Math.max(o, c))}
                width={body}
                height={Math.max(1, Math.abs(y(o) - y(c)))}
              />
            </g>
          )
        })}

        {levels.map((lv) => (
          <g key={lv.tone + lv.label} className={styles[`level_${lv.tone}`]}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(lv.price)} y2={y(lv.price)} />
            <rect x={W - PAD.right + 1} y={y(lv.price) - 9} width={PAD.right - 2} height={18} rx={4} />
            <text x={W - PAD.right + 6} y={y(lv.price) + 4}>
              {lv.label} {lv.price.toFixed(2)}
            </text>
          </g>
        ))}

        {trades.map((t, i) => (
          <g key={i}>
            {t.entryBar !== null && t.entryPrice !== null && (
              <path
                className={t.side === 'long' ? styles.markLong : styles.markShort}
                d={
                  t.side === 'long'
                    ? `M ${x(t.entryBar)} ${y(t.entryPrice) + 4} l -6 10 h 12 z`
                    : `M ${x(t.entryBar)} ${y(t.entryPrice) - 4} l -6 -10 h 12 z`
                }
              />
            )}
            {t.entryBar !== null && t.entryPrice !== null && t.exitBar !== null && t.exitPrice !== null && (
              <>
                <line
                  x1={x(t.entryBar)}
                  y1={y(t.entryPrice)}
                  x2={x(t.exitBar)}
                  y2={y(t.exitPrice)}
                  className={styles.tradeLine}
                />
                <circle cx={x(t.exitBar)} cy={y(t.exitPrice)} r={4} className={styles.markExit} />
              </>
            )}
            {t.label && t.entryBar !== null && t.entryPrice !== null && (
              <text
                x={x(t.entryBar)}
                y={t.side === 'long' ? y(t.entryPrice) + 26 : y(t.entryPrice) - 18}
                className={styles.markLabel}
              >
                {t.label}
              </text>
            )}
          </g>
        ))}

        {last && candles.length < totalBars && (
          <g className={styles.lastPrice}>
            <rect x={W - PAD.right + 1} y={y(last[3]) - 9} width={PAD.right - 2} height={18} rx={4} />
            <text x={W - PAD.right + 6} y={y(last[3]) + 4}>
              {last[3].toFixed(2)}
            </text>
          </g>
        )}
      </svg>
    </div>
  )
}
