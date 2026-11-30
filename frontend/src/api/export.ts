import { request } from './client'

export type ExportJob = {
  id: string
  status: 'queued' | 'running' | 'ready' | 'failed' | 'expired'
  byte_size: number | null
  sha256: string | null
  created_at: string
  completed_at: string | null
  expires_at: string | null
  error_code: string | null
  download_url: string | null
}

export const exportApi = {
  create() {
    return request<ExportJob>('/me/export', { method: 'POST' })
  },

  read(id: string) {
    return request<ExportJob>(`/me/export/${id}`)
  },

  remove(id: string) {
    return request<void>(`/me/export/${id}`, { method: 'DELETE' })
  },
}
