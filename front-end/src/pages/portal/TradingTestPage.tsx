/**
 * /portal/trading-test/:applicationId - the built-in trading qualification test.
 *   intro → Part A (replayed BTC scenarios, one after another) → Part B + C (questions) → done
 * Positions use it when their "Test type" is "Trading test" (admin → Positions).
 * Each try gets its own random market data; an admin can allow a retake (state "retake").
 * The trading and question parts can be switched to full screen.
 * Back-end: tradingtest app.  Components: features/trading-test/.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { tradingTestApi } from '../../api/tradingTest'
import { PortalHeading } from '../../features/portal/PortalLayout'
import { QuestionsView } from '../../features/trading-test/QuestionsView'
import { RunView } from '../../features/trading-test/RunView'
import styles from '../../features/trading-test/TradingTest.module.css'
import type { TradingOverview } from '../../types'

/**
 * Full screen for the test workspace: the browser's real full screen where it is available,
 * otherwise the workspace simply covers the whole window. Esc leaves either one.
 */
function useFullscreen() {
  const ref = useRef<HTMLDivElement>(null)
  const [native, setNative] = useState(false)
  const [covering, setCovering] = useState(false)

  useEffect(() => {
    const update = () => setNative(document.fullscreenElement !== null && document.fullscreenElement === ref.current)
    document.addEventListener('fullscreenchange', update)
    return () => document.removeEventListener('fullscreenchange', update)
  }, [])

  useEffect(() => {
    if (!covering) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setCovering(false)
    }
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [covering])

  async function toggle() {
    if (native) {
      await document.exitFullscreen().catch(() => undefined)
      return
    }
    if (covering) {
      setCovering(false)
      return
    }
    const el = ref.current
    try {
      if (!el?.requestFullscreen) throw new Error('not supported')
      await el.requestFullscreen()
    } catch {
      setCovering(true) // e.g. iPhone Safari: no full-screen API for page elements
    }
  }

  return { ref, active: native || covering, covering, toggle }
}

export function TradingTestPage() {
  const id = Number(useParams().applicationId)
  const [overview, setOverview] = useState<TradingOverview | null>(null)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const { ref: workspaceRef, active: isFull, covering, toggle: toggleFull } = useFullscreen()

  const load = useCallback(
    () =>
      tradingTestApi
        .overview(id)
        .then(setOverview)
        .catch((e) => setError(e instanceof ApiError ? e.message : 'Could not load the test.')),
    [id],
  )

  useEffect(() => {
    load()
  }, [load])

  async function start() {
    setStarting(true)
    try {
      setOverview(await tradingTestApi.start(id))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not start the test.')
    } finally {
      setStarting(false)
    }
  }

  if (error && !overview)
    return (
      <>
        <PortalHeading title="Qualification test" subtitle="" />
        <div className="form-error">{error}</div>
        <p>
          <Link to="/portal/tests">Back to qualification tests</Link>
        </p>
      </>
    )
  if (!overview) return <p className={styles.muted}>Loading…</p>

  const current = overview.runs.find((r) => r.status !== 'finished')
  const r = overview.rules

  return (
    <>
      <PortalHeading title={`Qualification test: ${overview.position_title}`} subtitle={subtitle(overview)} />
      {error && <div className="form-error">{error}</div>}

      {overview.state === 'not_started' && (
        <section className={styles.card}>
          <h2>How the test works</h2>
          <ol className={styles.steps}>
            <li>
              <strong>Part A — Trading.</strong> Trade short replays of real BTC price data. You start with{' '}
              {r.starting_equity.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })}{' '}
              of virtual money. Dates are hidden and prices are rescaled, and a new 15-minute candle appears every{' '}
              {r.seconds_per_bar} seconds.
            </li>
            <li>
              <strong>Part B — Agent review.</strong> Review three trades made by our trading agent and spot the mistakes.
            </li>
            <li>
              <strong>Part C — Backtest audit.</strong> Find the problems in a backtest.
            </li>
          </ol>
          <h3>Rules for Part A</h3>
          <ul className={styles.steps}>
            <li>Risk at most {r.max_risk_pct}% of your equity per trade — the position size is calculated for you.</li>
            <li>Every trade needs a stop-loss, and you must never move a stop further away from the price.</li>
            <li>Keep your drawdown under {r.max_drawdown_pct}%. One position at a time, market orders only.</li>
            <li>
              Orders fill at the next candle's open, with {r.fee_pct}% fees and {r.slippage_pct}% slippage per fill.
            </li>
            <li>
              We look at <em>how</em> you trade — discipline, risk and your written reasons — more than at profit.
              Not trading a bad market is a valid decision.
            </li>
          </ul>
          <p className={styles.muted}>
            Takes about 30–40 minutes. Use a computer — you can switch the test to full screen. Every candidate gets
            different, randomly chosen market data. Once a scenario starts it keeps running, even if you leave the page.
          </p>
          {overview.ready ? (
            <button className="btn btn-primary" disabled={starting} onClick={start}>
              {starting ? 'Starting…' : 'Start the test'}
            </button>
          ) : (
            <div className="form-error">The test is not ready yet. Please check back later.</div>
          )}
        </section>
      )}

      {(overview.state === 'trading' || overview.state === 'questions') && (
        <div ref={workspaceRef} className={`${styles.workspace} ${covering ? styles.workspaceFixed : ''}`}>
          <div className={styles.workspaceBar}>
            {isFull && <span className={styles.workspaceTitle}>{subtitle(overview)}</span>}
            <button type="button" className={styles.fullButton} onClick={toggleFull}>
              <FullscreenIcon exit={isFull} />
              {isFull ? 'Exit full screen' : 'Full screen'}
            </button>
          </div>
          {overview.state === 'trading' && current && (
            <RunView
              key={current.order}
              applicationId={id}
              order={current.order}
              rules={r}
              onFinished={load}
              fullscreen={isFull}
            />
          )}
          {overview.state === 'questions' && <QuestionsView applicationId={id} onSubmitted={load} />}
        </div>
      )}

      {overview.state === 'retake' && (
        <section className={styles.card}>
          <h2>You can take the test again</h2>
          <p>
            Try {overview.attempt_number + 1} uses new, randomly chosen market data, and the questions start fresh.
            The rules are the same as before. Your earlier try is kept.
          </p>
          {overview.ready ? (
            <button className="btn btn-primary" disabled={starting} onClick={start}>
              {starting ? 'Starting…' : 'Start the retake'}
            </button>
          ) : (
            <div className="form-error">The test is not ready yet. Please check back later.</div>
          )}
        </section>
      )}

      {overview.state === 'finished' && (
        <section className={styles.card}>
          <h2>Test submitted — thank you!</h2>
          <p>We review every test and will contact you by email about the next step.</p>
          <Link to="/portal/applications" className="btn btn-primary">
            See my applications
          </Link>
        </section>
      )}
    </>
  )
}

function FullscreenIcon({ exit }: { exit: boolean }) {
  const d = exit ? 'M6 2v4H2M10 2v4h4M6 14v-4H2M10 14v-4h4' : 'M2 6V2h4M14 6V2h-4M2 10v4h4M14 10v4h-4'
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function subtitle(o: TradingOverview) {
  const tryLabel = o.attempt_number > 1 ? ` (try ${o.attempt_number})` : ''
  if (o.state === 'trading') {
    const done = o.runs.filter((r) => r.status === 'finished').length
    return `Part A — Trading: ${done} of ${o.runs.length} scenarios done${tryLabel}`
  }
  if (o.state === 'questions') return `Parts B and C — review and audit${tryLabel}`
  if (o.state === 'retake') return 'Retake available'
  if (o.state === 'finished') return 'Submitted'
  return 'A hands-on test with real market data'
}
