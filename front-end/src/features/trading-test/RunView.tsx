/**
 * Part A: one replayed scenario. Polls the server every second for new candles (the server only ever
 * sends candles that are already revealed), and lets the candidate open, adjust and close one position.
 * "History" switches the chart to a longer look back (1 week … 6 months, bigger candles) that ends at
 * the latest candle on screen (server: tradingtest/history.py).
 * In full screen an "Indicators" bar adds an RSI panel, order blocks, fair value gaps and the trades'
 * target/stop boxes (indicators.ts; they only use candles already on screen). No buy/sell signals:
 * deciding when to trade is what the test measures.
 */
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { tradingTestApi } from '../../api/tradingTest'
import { ApiError } from '../../api/client'
import type { Candle, HistoryRange, TestTrade, TradingHistory, TradingRules, TradingRunState } from '../../types'
import { CandleChart, type ChartBox, type ChartLevel } from './CandleChart'
import { fairValueGaps, orderBlocks } from './indicators'
import { RsiPanel } from './RsiPanel'
import styles from './TradingTest.module.css'

interface Props {
  applicationId: number
  order: number
  rules: TradingRules
  onFinished: () => void
  /** The test fills the whole screen (less page around the chart). */
  fullscreen?: boolean
}

type Indicator = 'rsi' | 'ob' | 'fvg' | 'boxes'
const INDICATORS: { key: Indicator; label: string; hint: string }[] = [
  { key: 'rsi', label: 'RSI', hint: 'Relative Strength Index (14) under the chart' },
  { key: 'ob', label: 'Order blocks', hint: 'Last opposite candle before a strong move that broke the swing' },
  { key: 'fvg', label: 'FVG', hint: 'Fair value gaps: 3-candle price gaps not filled yet' },
  { key: 'boxes', label: 'Trade boxes', hint: 'Target (green) and stop (red) zones of your trades' },
]
const RSI_HEIGHT = 130
const STORE_KEY = 'engivexlab.tradingIndicators'

/** Which indicators are on (remembered in this browser; all on at first). */
function useIndicators() {
  const [on, setOn] = useState<Record<Indicator, boolean>>(() => {
    const all = { rsi: true, ob: true, fvg: true, boxes: true }
    try {
      return { ...all, ...JSON.parse(localStorage.getItem(STORE_KEY) || '{}') }
    } catch {
      return all
    }
  })
  const toggle = (key: Indicator) =>
    setOn((current) => {
      const next = { ...current, [key]: !current[key] }
      try {
        localStorage.setItem(STORE_KEY, JSON.stringify(next))
      } catch {
        /* private mode: just not remembered */
      }
      return next
    })
  return [on, toggle] as const
}

/** Target / stop boxes for every trade that has been filled. */
function tradeBoxes(trades: TestTrade[], lastBar: number): ChartBox[] {
  return trades.flatMap((t) => {
    if (t.entry_bar === null || t.entry_price === null) return []
    const to = t.exit_bar ?? lastBar
    const box = (tone: ChartBox['tone'], price: number): ChartBox => ({
      from: t.entry_bar ?? 0,
      to,
      tone,
      low: Math.min(t.entry_price ?? price, price),
      high: Math.max(t.entry_price ?? price, price),
    })
    return t.take_profit ? [box('loss', t.initial_stop), box('profit', t.take_profit)] : [box('loss', t.initial_stop)]
  })
}

const NO_CANDLES: Candle[] = []

type ChartView = 'scenario' | HistoryRange
const HISTORY_RANGES: { key: HistoryRange; label: string }[] = [
  { key: '1w', label: '1W' },
  { key: '1m', label: '1M' },
  { key: '3m', label: '3M' },
  { key: '6m', label: '6M' },
]
const CANDLE_NAME: Record<number, string> = { 60: '1-hour', 240: '4-hour', 720: '12-hour', 1440: 'daily' }

/** History for the chosen range; reloads when a new candle appears (it always ends at the latest one). */
function useHistory(applicationId: number, order: number, view: ChartView, revealed: number) {
  const [result, setResult] = useState<{ key: string; data?: TradingHistory; error?: string } | null>(null)
  const key = `${view}:${revealed}`
  useEffect(() => {
    if (view === 'scenario' || !revealed) return
    let alive = true
    tradingTestApi
      .history(applicationId, order, view)
      .then((data) => alive && setResult({ key, data }))
      .catch((e) => alive && setResult({ key, error: e instanceof ApiError ? e.message : 'Could not load the history.' }))
    return () => {
      alive = false
    }
  }, [applicationId, order, view, revealed, key])
  if (view === 'scenario' || !result) return { data: undefined, error: '' }
  // keep showing the previous data of the same range while the update loads
  const sameRange = result.data?.range === view
  return { data: sameRange ? result.data : undefined, error: result.key.startsWith(`${view}:`) ? (result.error ?? '') : '' }
}

/** Window height in pixels, kept up to date. */
function useViewportHeight() {
  const [height, setHeight] = useState(() => window.innerHeight)
  useEffect(() => {
    const update = () => setHeight(window.innerHeight)
    window.addEventListener('resize', update)
    return () => window.removeEventListener('resize', update)
  }, [])
  return height
}

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const signed = (v: number) => `${v >= 0 ? '+' : ''}${money(v)}`
const EXIT_LABEL = { stop: 'Stop-loss', target: 'Take-profit', manual: 'Closed', end: 'Scenario end', '': '' }

export function RunView({ applicationId, order, rules, onFinished, fullscreen = false }: Props) {
  const [state, setState] = useState<TradingRunState | null>(null)
  const [error, setError] = useState('')
  const viewport = useViewportHeight()
  const [indicators, toggleIndicator] = useIndicators()
  const show = (key: Indicator) => fullscreen && indicators[key] // indicators: full screen only
  // the chart takes the screen height left over by the headings above it and the stats row below it
  // (and the indicator bar + RSI panel in full screen)
  const reserved = (fullscreen ? 320 + (show('rsi') ? RSI_HEIGHT + 6 : 0) : 455)
  const chartHeight = Math.min(900, Math.max(260, viewport - reserved))

  const [view, setView] = useState<ChartView>('scenario')
  const history = useHistory(applicationId, order, view, state?.revealed ?? 0)
  const candles = view === 'scenario' ? (state?.candles ?? NO_CANDLES) : (history.data?.candles ?? NO_CANDLES)
  const zones = useMemo(
    () => [...(indicators.ob ? orderBlocks(candles) : []), ...(indicators.fvg ? fairValueGaps(candles) : [])],
    [candles, indicators.ob, indicators.fvg],
  )

  const refresh = useCallback(
    () =>
      tradingTestApi
        .run(applicationId, order)
        .then(setState)
        .catch((e) => setError(e instanceof ApiError ? e.message : 'Connection problem - retrying…')),
    [applicationId, order],
  )

  useEffect(() => {
    let alive = true
    const load = () => {
      if (alive) refresh()
    }
    load()
    const timer = window.setInterval(load, 1000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [refresh])

  async function act(call: () => Promise<TradingRunState>) {
    setError('')
    try {
      setState(await call())
      return true
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.')
      return false
    }
  }

  if (!state) return <p className={styles.muted}>Loading the scenario…</p>

  if (state.status === 'not_started') {
    return (
      <section className={styles.card}>
        <h2>
          Scenario {state.order} of {state.total_runs}
        </h2>
        <p>
          You'll see {state.warmup_bars} candles of history first. When you press Start, a new 15-minute candle appears
          every {state.seconds_per_bar} seconds — {state.total_bars - state.warmup_bars} candles in total (about{' '}
          {Math.round(((state.total_bars - state.warmup_bars) * state.seconds_per_bar) / 60)} minutes). The scenario
          keeps running even if you leave this page.
        </p>
        <button className="btn btn-primary" onClick={() => act(() => tradingTestApi.begin(applicationId, order))}>
          Start scenario {state.order}
        </button>
      </section>
    )
  }

  const last = state.candles[state.candles.length - 1]
  const price = last ? last[3] : 100
  const open = state.open_trade
  const finished = state.status === 'finished'
  const played = state.revealed - state.warmup_bars
  const playTotal = state.total_bars - state.warmup_bars
  const closedPnl = state.equity - state.starting_equity
  const equityNow = state.equity + (open?.unrealized ?? 0)

  const levels: ChartLevel[] = []
  if (open) {
    if (open.entry_price !== null) levels.push({ price: open.entry_price, label: 'Entry', tone: 'entry' })
    levels.push({ price: open.stop, label: 'Stop', tone: 'stop' })
    if (open.take_profit) levels.push({ price: open.take_profit, label: 'Target', tone: 'target' })
  }
  const chartTrades = [...state.trades, ...(open ? [open] : [])].map((t) => ({
    side: t.side,
    entryBar: t.entry_bar,
    entryPrice: t.entry_price,
    exitBar: t.exit_bar,
    exitPrice: t.exit_price,
    label: `#${t.number}`,
  }))

  return (
    <div className={styles.run}>
      <div className={styles.runHead}>
        <div>
          <h2>
            Scenario {state.order} of {state.total_runs}
          </h2>
          <span className={styles.muted}>BTC-like asset · prices rescaled, dates hidden</span>
        </div>
        <div className={styles.progressBox}>
          <div className={styles.progressText}>
            {finished ? 'Finished' : `Candle ${Math.max(0, played)} of ${playTotal}`}
            {!finished && state.next_bar_in !== null && <span> · next in {Math.ceil(state.next_bar_in)}s</span>}
          </div>
          <div className={styles.progress}>
            <div style={{ width: `${(Math.max(0, played) / playTotal) * 100}%` }} />
          </div>
        </div>
      </div>

      <div className={styles.runGrid}>
        <div className={styles.chartBox}>
          <div className={styles.viewBar}>
            <div className={styles.viewSwitch} role="group" aria-label="Chart">
              <button type="button" aria-pressed={view === 'scenario'} onClick={() => setView('scenario')}>
                Scenario
              </button>
              <span className={styles.viewLabel}>History</span>
              {HISTORY_RANGES.map(({ key, label }) => (
                <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}>
                  {label}
                </button>
              ))}
            </div>
            <span className={styles.viewCaption}>
              {view === 'scenario'
                ? 'This scenario · 15-minute candles'
                : history.data
                  ? `${CANDLE_NAME[history.data.bar_minutes] ?? ''} candles · last ${history.data.label}${
                      history.data.complete ? '' : ` (only ${Math.round(history.data.days_shown)} days of data)`
                    } · up to now`
                  : 'Loading history…'}
            </span>
          </div>
          {history.error && <div className="form-error">{history.error}</div>}
          {fullscreen && (
            <div className={styles.indicatorBar} role="group" aria-label="Indicators">
              <span>Indicators</span>
              {INDICATORS.map(({ key, label, hint }) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={indicators[key]}
                  title={hint}
                  className={`${styles.indicatorChip} ${indicators[key] ? styles.indicatorOn : ''}`}
                  onClick={() => toggleIndicator(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
          {view === 'scenario' ? (
            <CandleChart
              candles={state.candles}
              totalBars={state.total_bars}
              warmupBars={state.warmup_bars}
              trades={chartTrades}
              levels={levels}
              zones={fullscreen ? zones : []}
              boxes={show('boxes') ? tradeBoxes([...state.trades, ...(open ? [open] : [])], state.candles.length - 1) : []}
              height={chartHeight}
            />
          ) : (
            <CandleChart
              candles={candles}
              totalBars={Math.max(candles.length, 1)}
              warmupBars={history.data?.replay_start ?? 0}
              levels={levels}
              zones={fullscreen ? zones : []}
              height={chartHeight}
            />
          )}
          {show('rsi') && (
            <RsiPanel
              candles={candles}
              totalBars={view === 'scenario' ? state.total_bars : Math.max(candles.length, 1)}
              height={RSI_HEIGHT}
            />
          )}
          <div className={styles.stats}>
            <Stat label="Equity" value={money(equityNow)} />
            <Stat label="Closed P&L" value={signed(closedPnl)} tone={closedPnl >= 0 ? 'good' : 'bad'} />
            <Stat label="Max drawdown" value={`${state.max_drawdown_pct.toFixed(2)}%`} />
            <Stat label="Last price" value={price.toFixed(2)} />
          </div>
          {state.rule_breaks.length > 0 && (
            <div className={styles.warn}>
              <strong>Rule breaks recorded:</strong> {state.rule_breaks.join(' · ')}
            </div>
          )}
          <TradeTable trades={state.trades} />
        </div>

        <aside className={styles.side}>
          {error && <div className="form-error">{error}</div>}
          {finished ? (
            <div className={styles.card}>
              <h3>Scenario finished</h3>
              <p>
                {state.trades.length} trade{state.trades.length === 1 ? '' : 's'} · P&L {signed(closedPnl)}
              </p>
              <button className="btn btn-primary btn-block" onClick={onFinished}>
                {state.order < state.total_runs ? `Go to scenario ${state.order + 1}` : 'Continue to Part B'}
              </button>
            </div>
          ) : open ? (
            <PositionPanel
              key={open.number}
              trade={open}
              price={price}
              onModify={(stop, tp) => act(() => tradingTestApi.modify(applicationId, order, { stop, take_profit: tp }))}
              onClose={() => act(() => tradingTestApi.close(applicationId, order))}
            />
          ) : (
            <OrderPanel
              price={price}
              rules={rules}
              onSubmit={(data) => act(() => tradingTestApi.order(applicationId, order, data))}
            />
          )}
          <div className={styles.rulesBox}>
            <strong>Rules</strong>
            <ul>
              <li>Risk at most {rules.max_risk_pct}% of equity per trade</li>
              <li>Always use a stop-loss; never move it further away</li>
              <li>Keep drawdown under {rules.max_drawdown_pct}%</li>
              <li>
                Orders fill at the next candle's open · fees {rules.fee_pct}% + slippage {rules.slippage_pct}% per fill
              </li>
            </ul>
          </div>
        </aside>
      </div>
    </div>
  )
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: 'good' | 'bad' }) {
  return (
    <div className={styles.stat}>
      <span>{label}</span>
      <strong className={tone ? styles[tone] : ''}>{value}</strong>
    </div>
  )
}

function OrderPanel({
  price,
  rules,
  onSubmit,
}: {
  price: number
  rules: TradingRules
  onSubmit: (data: {
    side: 'long' | 'short'
    risk_pct: number
    stop: number
    take_profit: number | null
    reasoning: string
  }) => Promise<boolean>
}) {
  const [side, setSide] = useState<'long' | 'short'>('long')
  const [risk, setRisk] = useState(String(rules.max_risk_pct))
  const [stop, setStop] = useState('')
  const [target, setTarget] = useState('')
  const [reasoning, setReasoning] = useState('')
  const [sending, setSending] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSending(true)
    const ok = await onSubmit({
      side,
      risk_pct: Number(risk),
      stop: Number(stop),
      take_profit: target ? Number(target) : null,
      reasoning,
    })
    setSending(false)
    if (ok) {
      setStop('')
      setTarget('')
      setReasoning('')
    }
  }

  const hint = side === 'long' ? 'below' : 'above'
  return (
    <form className={styles.card} onSubmit={submit}>
      <h3>New order</h3>
      <div className={styles.sideToggle}>
        <button type="button" className={side === 'long' ? styles.longOn : ''} onClick={() => setSide('long')}>
          Long
        </button>
        <button type="button" className={side === 'short' ? styles.shortOn : ''} onClick={() => setSide('short')}>
          Short
        </button>
      </div>
      <label className={styles.field}>
        Risk (% of equity)
        <input type="number" step="0.1" min="0.1" max="5" value={risk} onChange={(e) => setRisk(e.target.value)} />
      </label>
      <label className={styles.field}>
        Stop-loss ({hint} {price.toFixed(2)})
        <input type="number" step="0.01" required value={stop} onChange={(e) => setStop(e.target.value)} />
      </label>
      <label className={styles.field}>
        Take-profit (optional)
        <input type="number" step="0.01" value={target} onChange={(e) => setTarget(e.target.value)} />
      </label>
      <label className={styles.field}>
        Why this trade?
        <textarea
          rows={3}
          value={reasoning}
          onChange={(e) => setReasoning(e.target.value)}
          placeholder="One or two lines: setup, why the stop is there…"
        />
      </label>
      <button className="btn btn-primary btn-block" disabled={sending || !stop}>
        {sending ? 'Sending…' : `Place ${side} order`}
      </button>
      <p className={styles.small}>Position size is calculated from your risk and stop. It fills at the next open.</p>
    </form>
  )
}

function PositionPanel({
  trade,
  price,
  onModify,
  onClose,
}: {
  trade: TestTrade
  price: number
  onModify: (stop: number, tp: number | null) => Promise<boolean>
  onClose: () => Promise<boolean>
}) {
  const [stop, setStop] = useState(String(trade.stop))
  const [target, setTarget] = useState(trade.take_profit ? String(trade.take_profit) : '')

  return (
    <div className={styles.card}>
      <h3>
        Trade #{trade.number}: {trade.side}
      </h3>
      {trade.pending ? (
        <p className={styles.muted}>Waiting to fill at the next candle's open…</p>
      ) : (
        <dl className={styles.facts}>
          <dt>Entry</dt>
          <dd>{trade.entry_price?.toFixed(2)}</dd>
          <dt>Now</dt>
          <dd>{price.toFixed(2)}</dd>
          <dt>Unrealized</dt>
          <dd className={(trade.unrealized ?? 0) >= 0 ? styles.good : styles.bad}>{signed(trade.unrealized ?? 0)}</dd>
          <dt>Risk</dt>
          <dd>{trade.risk_pct}%</dd>
        </dl>
      )}
      <label className={styles.field}>
        Stop-loss
        <input type="number" step="0.01" value={stop} onChange={(e) => setStop(e.target.value)} />
      </label>
      <label className={styles.field}>
        Take-profit
        <input type="number" step="0.01" value={target} onChange={(e) => setTarget(e.target.value)} />
      </label>
      <div className={styles.row}>
        <button
          className="btn btn-outline"
          disabled={trade.pending}
          onClick={() => onModify(Number(stop), target ? Number(target) : null)}
        >
          Update
        </button>
        <button className="btn btn-primary" disabled={trade.closing} onClick={() => onClose()}>
          {trade.pending ? 'Cancel order' : trade.closing ? 'Closing…' : 'Close position'}
        </button>
      </div>
    </div>
  )
}

function TradeTable({ trades }: { trades: TestTrade[] }) {
  if (trades.length === 0) return null
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th>#</th>
          <th>Side</th>
          <th>Risk</th>
          <th>Entry</th>
          <th>Exit</th>
          <th>Reason</th>
          <th>R</th>
          <th>P&L</th>
        </tr>
      </thead>
      <tbody>
        {trades.map((t) => (
          <tr key={t.number}>
            <td>{t.number}</td>
            <td>{t.side}</td>
            <td>{t.risk_pct}%</td>
            <td>{t.entry_price?.toFixed(2)}</td>
            <td>{t.exit_price?.toFixed(2)}</td>
            <td>{EXIT_LABEL[t.exit_reason]}</td>
            <td>{t.r_multiple?.toFixed(2)}</td>
            <td className={(t.pnl ?? 0) >= 0 ? styles.good : styles.bad}>{signed(t.pnl ?? 0)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
