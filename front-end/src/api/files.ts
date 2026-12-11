// Files shared with the logged-in user (back-end: downloads/views.py)
import type { SharedFileInfo } from '../types'
import { api } from './client'

export const filesApi = {
  mine: () => api<SharedFileInfo[]>('/files/'),
  info: (token: string) => api<SharedFileInfo>(`/files/${token}/`),
  /** A one-time download address (valid ~2 minutes). */
  start: (token: string) => api<{ url: string; file_name: string }>(`/files/${token}/download/`, 'POST'),
}

/** Ask for a one-time address and let the browser download from it (normal download, progress bar). */
export async function downloadFile(token: string) {
  const { url } = await filesApi.start(token)
  window.location.assign(url) // the server answers "attachment", so the page stays where it is
}
