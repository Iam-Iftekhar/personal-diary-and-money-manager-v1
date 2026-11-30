import { request } from './client'

export type AdminStats = {
  users_total: number
  users_active: number
  users_suspended: number
  admins: number
  mfa_enabled: number
  new_users_7d: number
  active_sessions: number
  failed_logins_24h: number
}

export type AdminUser = {
  id: string
  email: string
  display_name: string
  role: 'user' | 'admin'
  status: 'active' | 'suspended'
  mfa_state: 'disabled' | 'pending' | 'enabled'
  created_at: string
  last_login_at: string | null
  session_count: number
}

export type AdminActivity = {
  diary_entries: number
  tags: number
  media_assets: number
  tasks: number
  accounts: number
  transactions: number
  transfers: number
  bills: number
  budgets: number
}

export type AdminUserDetail = AdminUser & { activity: AdminActivity }

export type AdminUserList = {
  items: AdminUser[]
  next_cursor: string | null
  total: number
}

export type AuditRow = {
  id: string
  created_at: string
  action: string
  actor_user_id: string | null
  actor_role: string | null
  target_type: string | null
  target_id: string | null
  user_agent: string | null
  metadata: Record<string, unknown>
}

export type AuditList = {
  items: AuditRow[]
  next_cursor: string | null
  total: number
}

export type BackupStatus = {
  recorded_at: string | null
  dump: string | null
  byte_size: number | null
  note: string
}

export type DrillStatus = {
  run_at: string | null
  passed: boolean | null
  backup: string | null
  stale: boolean
  note: string
}

export type AdminHealth = {
  status: 'ok' | 'degraded'
  version: string
  database: 'up' | 'down'
  active_sessions: number
  audit_events: number
  backup: BackupStatus
  drill: DrillStatus
}

export type AdminUserSort = 'created_desc' | 'created_asc' | 'last_login_desc' | 'email'

type QueryValue = string | number | null | undefined

function query(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== '') {
      search.set(key, String(value))
    }
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const adminApi = {
  stats() {
    return request<AdminStats>('/admin/stats')
  },

  health() {
    return request<AdminHealth>('/admin/health')
  },

  users(
    params: {
      q?: string
      status?: string
      role?: string
      sort?: AdminUserSort
      cursor?: string | null
      limit?: number
    } = {},
  ) {
    return request<AdminUserList>(`/admin/users${query(params)}`)
  },

  user(id: string) {
    return request<AdminUserDetail>(`/admin/users/${id}`)
  },

  audit(params: { action?: string; target_type?: string; cursor?: string | null; limit?: number } = {}) {
    return request<AuditList>(`/admin/audit${query(params)}`)
  },

  setStatus(id: string, status: AdminUser['status']) {
    return request<AdminUser>(`/admin/users/${id}/status`, {
      method: 'PATCH',
      body: { status },
    })
  },

  setRole(id: string, role: AdminUser['role']) {
    return request<AdminUser>(`/admin/users/${id}/role`, { method: 'PATCH', body: { role } })
  },

  revokeSessions(id: string) {
    return request<{ revoked: number }>(`/admin/users/${id}/sessions/revoke`, {
      method: 'POST',
    })
  },

  resetMfa(id: string) {
    return request<AdminUser>(`/admin/users/${id}/mfa/reset`, { method: 'POST' })
  },
}
