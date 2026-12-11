/**
 * /files/:person/:name — a personal download link, e.g. /files/tony-hoge/NDA_k7x2m9qa4f
 * (admin → Files for users). The part after the last "_" is the token; the rest is only for reading.
 *   logged out          → asks to log in (the link only works for the person it was made for)
 *   someone else's link → says so
 *   outside the period  → says when it opens / that it ended
 *   otherwise           → starts the download right away, with a "Download again" button
 */
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { downloadFile, filesApi } from '../api/files'
import { useAuth } from '../auth/useAuth'
import { useAuthDialog } from '../features/auth/useAuthDialog'
import { fileSize, periodText, when } from '../features/files/fileFormat'
import styles from '../features/pages/Pages.module.css'
import type { SharedFileInfo } from '../types'

export function FilePage() {
  const { name = '' } = useParams()
  const token = name.slice(name.lastIndexOf('_') + 1)
  const { user, loading } = useAuth()
  const { openAuthDialog } = useAuthDialog()
  const [info, setInfo] = useState<SharedFileInfo | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [started, setStarted] = useState(false)
  const autoStarted = useRef(false)

  const userId = user?.id
  useEffect(() => {
    if (!userId || !token) return
    let alive = true
    filesApi
      .info(token)
      .then((data) => {
        if (!alive) return
        setInfo(data)
        setError(null)
        if (data.state === 'open' && !autoStarted.current) {
          autoStarted.current = true // start once by itself; the button is there for more
          downloadFile(token)
            .then(() => alive && setStarted(true))
            .catch((e) => alive && setError(e instanceof ApiError ? e : null))
        }
      })
      .catch((e) => alive && setError(e instanceof ApiError ? e : new ApiError(0, 'Could not load the file.')))
    return () => {
      alive = false
    }
  }, [userId, token])

  async function again() {
    try {
      await downloadFile(token)
      setStarted(true)
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, 'Could not start the download.'))
    }
  }

  let body
  if (loading) {
    body = <p className={styles.empty}>Loading…</p>
  } else if (!user) {
    body = (
      <>
        <h1 style={{ marginTop: 0 }}>Log in to download</h1>
        <p>This download link is personal. Log in with the account it was sent to, and the download starts.</p>
        <button className="btn btn-primary" onClick={() => openAuthDialog('login')}>
          Log in
        </button>
      </>
    )
  } else if (error && !info) {
    body = (
      <>
        <h1 style={{ marginTop: 0 }}>{error.status === 404 ? 'Link not found' : 'Not available'}</h1>
        <p>
          {error.status === 404 ? 'Please check the link, or ask us to send it again.' : error.message}
          {error.code === 'other_user' && (
            <>
              {' '}
              You're logged in as <strong>{user.email}</strong>.
            </>
          )}
        </p>
        <Link to="/portal/files" className="btn btn-outline">
          My files
        </Link>
      </>
    )
  } else if (!info) {
    body = <p className={styles.empty}>Loading…</p>
  } else {
    body = (
      <>
        <h1 style={{ marginTop: 0 }}>{info.title}</h1>
        {info.description && <p style={{ whiteSpace: 'pre-line' }}>{info.description}</p>}
        <p>
          <strong>{info.file_name}</strong> · {fileSize(info.size)}
          <br />
          <span style={{ color: 'var(--color-muted)' }}>Available {periodText(info.available_from, info.available_until)}</span>
        </p>
        {info.state === 'open' ? (
          <>
            {started && <p>Your download has started. Check your browser's downloads.</p>}
            <button className="btn btn-primary" onClick={again}>
              {started ? 'Download again' : 'Download'}
            </button>
          </>
        ) : (
          <div className="form-error">
            {info.state === 'not_yet'
              ? `This file can be downloaded from ${when(info.available_from)}.`
              : info.state === 'ended'
                ? 'The download period for this file has ended. Contact us if you still need it.'
                : 'This link has been switched off.'}
          </div>
        )}
        {error && info && <div className="form-error">{error.message}</div>}
      </>
    )
  }

  return (
    <div className={`container ${styles.page}`}>
      <section className="panel" style={{ maxWidth: 640, margin: '48px auto' }}>
        {body}
      </section>
    </div>
  )
}
