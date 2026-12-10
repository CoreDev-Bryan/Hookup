/**
 * Finance cards drawn ON TOP of the hero picture (for the financial-expert roles), in the same
 * glass style as the picture's own cards:
 *   - a trading card: BTC candlesticks with entry / stop-loss / take-profit lines and a +2.6R result
 *   - a small "Agent trade review" chip
 * The cards are always shown. The chart replays: the candles appear one by one, the entry/stop/target
 * lines after the entry candle, the +2.6R tag when the price reaches the target, then it starts over.
 * Visitors who prefer reduced motion see the finished chart; the replay pauses while the tab is hidden.
 *
 * Coordinates are pixels of the 988 × 741 picture (PICTURE in heroPicture.ts). The cards stay inside
 * the area that the picture's edge fade leaves fully visible (Landing.module.css → .artCard).
 */
import { useEffect, useState } from 'react'
import { PICTURE, useReducedMotion } from './heroPicture'
import styles from './HeroFinance.module.css'

/** Where the cards sit on the picture (top-left corner, picture pixels) */
const TRADE_CARD = { x: 112, y: 418 }
const REVIEW_CHIP = { x: 662, y: 572 }

/** Candles of the trading card: [open, high, low, close] (an illustration, not real prices) */
const CANDLES: [number, number, number, number][] = [
  [100, 100.65, 98.62, 99.3], [99.3, 99.94, 98.35, 99.1], [99.1, 99.58, 96.68, 97.45], [97.45, 98.19, 96.52, 96.79],
  [96.79, 97.14, 95.31, 95.84], [95.84, 96.05, 94.73, 95.06], [95.06, 95.81, 93.15, 93.81], [93.81, 94.48, 93.13, 93.41],
  [93.41, 94.02, 93.21, 93.75], [93.75, 94.82, 93.42, 94.49], [94.49, 96.94, 94.12, 96.21], [96.21, 98.43, 95.61, 97.9],
  [97.9, 99.15, 97.29, 98.38], [98.38, 100.81, 98.0, 100.08], [100.08, 101.1, 99.79, 100.81], [100.81, 101.44, 100.24, 101.06],
  [101.06, 101.82, 100.66, 101.21], [101.21, 102.55, 100.73, 101.86], [101.86, 103.0, 101.24, 102.52], [102.52, 103.54, 102.3, 102.76],
  [102.76, 104.81, 102.55, 104.11], [104.11, 105.94, 103.56, 105.52],
]
const ENTRY_BAR = 9
const ENTRY = 93.75
const STOP = 91.0
const TARGET = ENTRY + (ENTRY - STOP) * 2.6
const STEP_MS = 320 // time between two candles in the replay
const HOLD_STEPS = 12 // the finished chart stays this many steps before the replay starts over

// chart area inside the trading card (card pixels)
const CHART = { left: 18, top: 50, width: 206, height: 112, low: 90.0, high: 106.6 }
const cx = (i: number) => CHART.left + 6 + i * ((CHART.width - 12) / (CANDLES.length - 1))
const cy = (price: number) => CHART.top + ((CHART.high - price) / (CHART.high - CHART.low)) * CHART.height

const TARGET_HIT = CANDLES.findIndex(([, high], i) => i > ENTRY_BAR && high >= TARGET)

/** How many candles are shown: counts up during the replay, then starts over. */
function useReplay() {
  const reduced = useReducedMotion()
  const [step, setStep] = useState(0)
  useEffect(() => {
    if (reduced) return
    const timer = window.setInterval(() => {
      if (!document.hidden) setStep((s) => (s + 1) % (CANDLES.length + HOLD_STEPS))
    }, STEP_MS)
    return () => window.clearInterval(timer)
  }, [reduced])
  return reduced ? CANDLES.length : Math.min(step + 1, CANDLES.length)
}

export function HeroFinance() {
  const shown = useReplay()
  return (
    <svg
      className={styles.layer}
      viewBox={`${PICTURE.x} ${PICTURE.y} ${PICTURE.width} ${PICTURE.height}`}
      preserveAspectRatio="xMidYMid slice"
      aria-hidden
    >
      <defs>
        <linearGradient id="fin-glass" x1="0" y1="0" x2="0.4" y2="1">
          <stop offset="0" stopColor="#ffffff" stopOpacity="0.86" />
          <stop offset="1" stopColor="#eeeaff" stopOpacity="0.7" />
        </linearGradient>
      </defs>

      <TradeCard shown={shown} />
      <ReviewChip />
    </svg>
  )
}

function TradeCard({ shown }: { shown: number }) {
  const body = 6.4
  return (
    <g className={styles.card} transform={`translate(${TRADE_CARD.x} ${TRADE_CARD.y})`}>
      <rect className={styles.glass} x="0" y="0" width="270" height="200" rx="16" fill="url(#fin-glass)" />

      <rect x="18" y="16" width="74" height="22" rx="11" className={styles.tagIndigo} />
      <text x="55" y="31.5" textAnchor="middle" className={`${styles.label} ${styles.indigo}`}>
        BTC · 15m
      </text>
      <g className={`${styles.result} ${shown > TARGET_HIT ? '' : styles.hidden}`}>
        <rect x="184" y="16" width="68" height="22" rx="11" className={styles.tagGreen} />
        <text x="218" y="31.5" textAnchor="middle" className={`${styles.label} ${styles.green}`}>
          +2.6R
        </text>
      </g>

      {/* entry / stop-loss / take-profit, from the entry candle to the right edge */}
      <g className={`${styles.fade} ${shown > ENTRY_BAR ? '' : styles.hidden}`}>
        <Level price={TARGET} tone="green" label="TP" />
        <Level price={ENTRY} tone="indigo" label="IN" />
        <Level price={STOP} tone="red" label="SL" />
        <path d={`M ${cx(ENTRY_BAR)} ${cy(CANDLES[ENTRY_BAR][2]) + 5} l -5.5 9 h 11 z`} className={styles.entryMark} />
      </g>

      {CANDLES.map(([open, high, low, close], i) => {
        const up = close >= open
        const top = cy(Math.max(open, close))
        return (
          <g key={i} className={`${styles.candle} ${up ? styles.up : styles.down} ${i < shown ? '' : styles.hidden}`}>
            <line x1={cx(i)} x2={cx(i)} y1={cy(high)} y2={cy(low)} />
            <rect
              x={cx(i) - body / 2}
              y={top}
              width={body}
              height={Math.max(1.6, cy(Math.min(open, close)) - top)}
              rx="1"
            />
          </g>
        )
      })}

      <text x="18" y="184" className={styles.foot}>
        Risk 1%
      </text>
      <text x="82" y="184" className={styles.foot}>
        Stop ✓
      </text>
      <text x="140" y="184" className={styles.foot}>
        Drawdown 0.8%
      </text>
    </g>
  )
}

function Level({ price, tone, label }: { price: number; tone: 'green' | 'indigo' | 'red'; label: string }) {
  const y = cy(price)
  return (
    <g className={styles[`level_${tone}`]}>
      <line x1={cx(ENTRY_BAR)} x2={CHART.left + CHART.width} y1={y} y2={y} />
      <rect x={CHART.left + CHART.width + 3} y={y - 8} width="30" height="16" rx="5" />
      <text x={CHART.left + CHART.width + 18} y={y + 4} textAnchor="middle">
        {label}
      </text>
    </g>
  )
}

function ReviewChip() {
  return (
    <g className={styles.card} transform={`translate(${REVIEW_CHIP.x} ${REVIEW_CHIP.y})`}>
      <rect className={styles.glass} x="0" y="0" width="176" height="70" rx="14" fill="url(#fin-glass)" />
      <text x="16" y="25" className={styles.chipTitle}>
        Agent trade review
      </text>
      <circle cx="24" cy="47" r="8" className={styles.checkDot} />
      <path d="M20 47 l3 3 l5 -6" className={styles.checkMark} />
      <rect x="40" y="41" width="78" height="5.5" rx="2.75" className={styles.lineStrong} />
      <rect x="40" y="51" width="52" height="5.5" rx="2.75" className={styles.lineSoft} />
      <polyline points="130,55 139,48 147,51 158,36" className={styles.spark} />
    </g>
  )
}
