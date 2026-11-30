import { request } from './client'

export type MfaState = 'disabled' | 'pending' | 'enabled'

export type User = {
  id: string
  email: string
  display_name: string
  role: 'user' | 'admin'
  status: 'active' | 'suspended'
  mfa_state: MfaState
  timezone: string
  currency: string
  week_starts_on: number
  created_at: string
}

export type SessionRow = {
  id: string
  created_at: string
  last_used_at: string | null
  expires_at: string
  user_agent: string | null
}

export type LoginResult =
  | { mfa_required: false; user: User }
  | { mfa_required: true; challenge: string }

export type Enrolment = {
  secret: string
  otpauth_uri: string
  qr_data_uri: string
}

export const authApi = {
  login(body: { email: string; password: string }) {
    return request<LoginResult>('/auth/login', { method: 'POST', body })
  },

  register(body: { email: string; password: string; display_name: string }) {
    return request<User>('/auth/register', { method: 'POST', body })
  },

  verifyMfa(body: { challenge: string; code: string }) {
    return request<{ mfa_required: false; user: User }>('/auth/mfa/verify', {
      method: 'POST',
      body,
    })
  },

  logout() {
    return request<void>('/auth/logout', { method: 'POST' })
  },

  reauth(body: { password: string; code?: string }) {
    return request<void>('/auth/reauth', { method: 'POST', body })
  },

  changePassword(body: { current_password: string; new_password: string }) {
    return request<void>('/auth/password', { method: 'POST', body })
  },

  forgotPassword(body: { email: string }) {
    return request<void>('/auth/password/forgot', { method: 'POST', body })
  },

  resetPassword(body: { token: string; new_password: string }) {
    return request<void>('/auth/password/reset', { method: 'POST', body })
  },

  sessions() {
    return request<{ sessions: SessionRow[]; current_session_id: string }>('/auth/sessions')
  },

  revokeSession(id: string) {
    return request<void>(`/auth/sessions/${id}`, { method: 'DELETE' })
  },

  revokeOtherSessions() {
    return request<void>('/auth/sessions/revoke-others', { method: 'POST' })
  },
}

export const accountApi = {
  me() {
    return request<User>('/me')
  },

  update(body: { display_name?: string; timezone?: string; week_starts_on?: number }) {
    return request<User>('/me', { method: 'PATCH', body })
  },

  enrolMfa() {
    return request<Enrolment>('/me/mfa/enrol', { method: 'POST' })
  },

  cancelEnrolment() {
    return request<void>('/me/mfa/enrolment', { method: 'DELETE' })
  },

  confirmMfa(body: { code: string }) {
    return request<{ recovery_codes: string[] }>('/me/mfa/confirm', { method: 'POST', body })
  },

  disableMfa(body: { password: string }) {
    return request<void>('/me/mfa/disable', { method: 'POST', body })
  },

  regenerateRecoveryCodes(body: { password: string }) {
    return request<{ recovery_codes: string[] }>('/me/mfa/recovery-codes', {
      method: 'POST',
      body,
    })
  },

  deleteAccount(body: { password: string }) {
    return request<void>('/me', { method: 'DELETE', body })
  },
}
