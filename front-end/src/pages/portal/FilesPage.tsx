/** /portal/files — files shared with me (admin → Files for users), with their download periods. */
import { useState } from 'react'
import { ApiError } from '../../api/client'
import { downloadFile, filesApi } from '../../api/files'
import { fileSize, periodText } from '../../features/files/fileFormat'
import { PortalHeading } from '../../features/portal/PortalLayout'
import styles from '../../features/portal/Portal.module.css'
import { useLoad } from '../../features/portal/useLoad'

const STATE_TEXT = { open: 'Available', not_yet: 'Not yet', ended: 'Ended', off: 'Off' }

export function FilesPage() {
  const { data: files, error } = useLoad(filesApi.mine)
  const [message, setMessage] = useState('')

  async function download(token: string) {
    setMessage('')
    try {
      await downloadFile(token)
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : 'Could not start the download.')
    }
  }

  return (
    <>
      <PortalHeading title="My files" subtitle="Documents we shared with you. Each one can be downloaded during its period." />
      {(error || message) && <div className="form-error">{error || message}</div>}
      <section className={styles.card}>
        {files && files.length === 0 ? (
          <p className={styles.empty}>No files shared with you yet.</p>
        ) : (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>File</th>
                  <th>Size</th>
                  <th>Available</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {files?.map((f) => (
                  <tr key={f.token}>
                    <td>
                      <strong>{f.title}</strong>
                      <br />
                      <span style={{ color: 'var(--color-muted)', fontSize: 13 }}>{f.file_name}</span>
                    </td>
                    <td>{fileSize(f.size)}</td>
                    <td>{periodText(f.available_from, f.available_until)}</td>
                    <td>{STATE_TEXT[f.state]}</td>
                    <td>
                      <button className="btn btn-primary" disabled={f.state !== 'open'} onClick={() => download(f.token)}>
                        Download
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}
