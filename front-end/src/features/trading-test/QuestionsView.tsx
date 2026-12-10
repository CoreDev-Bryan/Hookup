/**
 * Part B (review the trading agent's trades on a real chart) and Part C (audit a backtest).
 * Questions and the sample agent trades come from the back-end (tradingtest/questions.py).
 */
import { useEffect, useState } from 'react'
import { ApiError } from '../../api/client'
import { tradingTestApi } from '../../api/tradingTest'
import type { TestAnswers, TestQuestion, TradingQuestions } from '../../types'
import { CandleChart } from './CandleChart'
import styles from './TradingTest.module.css'

interface Props {
  applicationId: number
  onSubmitted: () => void
}

export function QuestionsView({ applicationId, onSubmitted }: Props) {
  const [data, setData] = useState<TradingQuestions | null>(null)
  const [answers, setAnswers] = useState<TestAnswers>({})
  const [error, setError] = useState('')
  const [missing, setMissing] = useState<string[]>([])
  const [sending, setSending] = useState(false)

  useEffect(() => {
    tradingTestApi
      .questions(applicationId)
      .then(setData)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'Could not load the questions.'))
  }, [applicationId])

  if (!data) return error ? <div className="form-error">{error}</div> : <p className={styles.muted}>Loading…</p>

  const all = [...data.review.questions, ...data.audit.questions]
  const set = (key: string, change: Partial<{ selected: number[]; text: string }>) =>
    setAnswers((prev) => {
      const current = prev[key] ?? { selected: [], text: '' }
      return { ...prev, [key]: { ...current, ...change } }
    })

  async function submit() {
    const open = all.filter((q) => q.kind !== 'text' && !(answers[q.key]?.selected.length > 0)).map((q) => q.key)
    setMissing(open)
    if (open.length) {
      setError('Please answer every question (the written ones are optional but help us a lot).')
      return
    }
    if (!window.confirm('Submit your test? You cannot change your answers afterwards.')) return
    setSending(true)
    setError('')
    try {
      await tradingTestApi.submit(applicationId, answers)
      onSubmitted()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not submit. Please try again.')
    } finally {
      setSending(false)
    }
  }

  const review = data.review
  return (
    <div className={styles.parts}>
      <section className={styles.card}>
        <span className={styles.partTag}>Part B</span>
        <h2>Review the trading agent</h2>
        <p>{review.intro}</p>
        <CandleChart
          candles={review.candles}
          totalBars={review.candles.length}
          warmupBars={review.warmup_bars}
          height={320}
          trades={review.agent_trades.map((t) => ({
            side: t.side,
            entryBar: t.entry_bar,
            entryPrice: t.entry,
            exitBar: t.exit_bar,
            exitPrice: t.exit,
            label: `#${t.number}`,
          }))}
        />
        <div className={styles.tableScroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>#</th>
                <th>Side</th>
                <th>Entry</th>
                <th>Stop-loss</th>
                <th>Risk</th>
                <th>Exit</th>
                <th>Result</th>
                <th>Agent's note</th>
              </tr>
            </thead>
            <tbody>
              {review.agent_trades.map((t) => (
                <tr key={t.number}>
                  <td>{t.number}</td>
                  <td>{t.side}</td>
                  <td>{t.entry.toFixed(2)}</td>
                  <td>
                    {t.stop === null ? 'none' : t.stop.toFixed(2)}
                    {t.stop_moved_to !== undefined && <> → moved to {t.stop_moved_to.toFixed(2)}</>}
                  </td>
                  <td>{t.risk}</td>
                  <td>
                    {t.exit.toFixed(2)} ({t.exit_reason === 'stop' ? 'stop hit' : 'time exit'})
                  </td>
                  <td className={t.result_pct >= 0 ? styles.good : styles.bad}>
                    {t.result_pct >= 0 ? '+' : ''}
                    {t.result_pct}%
                  </td>
                  <td className={styles.note}>“{t.note}”</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {review.questions.map((q, i) => (
          <Question key={q.key} n={i + 1} q={q} value={answers[q.key]} missing={missing.includes(q.key)} onChange={set} />
        ))}
      </section>

      <section className={styles.card}>
        <span className={styles.partTag}>Part C</span>
        <h2>Audit a backtest</h2>
        <pre className={styles.audit}>{data.audit.text}</pre>
        {data.audit.questions.map((q, i) => (
          <Question key={q.key} n={i + 1} q={q} value={answers[q.key]} missing={missing.includes(q.key)} onChange={set} />
        ))}
      </section>

      {error && <div className="form-error">{error}</div>}
      <button className="btn btn-primary" disabled={sending} onClick={submit}>
        {sending ? 'Submitting…' : 'Submit test'}
      </button>
    </div>
  )
}

function Question({
  n,
  q,
  value,
  missing,
  onChange,
}: {
  n: number
  q: TestQuestion
  value?: { selected: number[]; text: string }
  missing: boolean
  onChange: (key: string, change: Partial<{ selected: number[]; text: string }>) => void
}) {
  const selected = value?.selected ?? []
  return (
    <fieldset className={`${styles.question} ${missing ? styles.missing : ''}`}>
      <legend>
        {n}. {q.prompt}
      </legend>
      {q.kind === 'text' ? (
        <textarea rows={4} value={value?.text ?? ''} onChange={(e) => onChange(q.key, { text: e.target.value })} />
      ) : (
        q.options?.map((option, i) => (
          <label key={i} className={styles.option}>
            <input
              type={q.kind === 'multi' ? 'checkbox' : 'radio'}
              name={q.key}
              checked={selected.includes(i)}
              onChange={(e) => {
                if (q.kind === 'single') onChange(q.key, { selected: [i] })
                else onChange(q.key, { selected: e.target.checked ? [...selected, i] : selected.filter((s) => s !== i) })
              }}
            />
            <span>{option}</span>
          </label>
        ))
      )}
    </fieldset>
  )
}
