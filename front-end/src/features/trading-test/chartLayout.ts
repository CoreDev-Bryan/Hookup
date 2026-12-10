/** Layout helpers shared by CandleChart and RsiPanel (same margins, so their candles line up). */
import { useEffect, useRef, useState } from 'react'

/** Space around the plot; the RSI panel uses the same left/right so the candles line up. */
export const PAD = { top: 14, right: 62, bottom: 22, left: 8 }

export function niceTicks(low: number, high: number, count = 5): number[] {
  const step0 = (high - low) / count
  const mag = 10 ** Math.floor(Math.log10(step0))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? step0
  const ticks: number[] = []
  for (let v = Math.ceil(low / step) * step; v <= high; v += step) ticks.push(Number(v.toFixed(6)))
  return ticks
}

/** Width of an element in pixels, kept up to date as it resizes. */
export function useWidth(fallback: number) {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(fallback)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const measure = () => setWidth(Math.max(280, Math.round(el.clientWidth)))
    measure()
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', measure)
      return () => window.removeEventListener('resize', measure)
    }
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}
