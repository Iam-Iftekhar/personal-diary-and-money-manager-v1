const API_ROOT = '/api/v1'
const CSRF_COOKIE = 'ifty_csrf'

export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }

  get isReauthRequired(): boolean {
    return this.detail === 'reauth_required'
  }
}

function readCsrfToken(): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${CSRF_COOKIE}=([^;]+)`))
  return match?.[1] ? decodeURIComponent(match[1]) : null
}

async function ensureCsrfToken(): Promise<string | null> {
  const existing = readCsrfToken()
  if (existing) return existing
  try {
    await fetch(`${API_ROOT}/auth/csrf`, { credentials: 'same-origin' })
  } catch {
    return null
  }
  return readCsrfToken()
}

type RequestOptions = {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body } = options
  const headers = new Headers()

  if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
  }
  if (method !== 'GET') {
    const token = await ensureCsrfToken()
    if (token) headers.set('X-CSRF-Token', token)
  }

  const response = await fetch(`${API_ROOT}${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  })

  if (response.status === 204) {
    return undefined as T
  }

  const text = await response.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === 'object' && 'detail' in payload
        ? typeof payload.detail === 'string'
          ? payload.detail
          : 'invalid_request'
        : `http_${response.status}`
    throw new ApiError(response.status, detail)
  }

  return payload as T
}

/** Multipart requests must let the browser set the boundary itself. */
export async function requestForm<T>(path: string, form: FormData): Promise<T> {
  const token = await ensureCsrfToken()
  const headers = new Headers()
  if (token) headers.set('X-CSRF-Token', token)

  const response = await fetch(`${API_ROOT}${path}`, {
    method: 'POST',
    headers,
    credentials: 'same-origin',
    body: form,
  })

  const text = await response.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = null
    }
  }
  if (!response.ok) {
    const detail =
      payload && typeof payload === 'object' && 'detail' in payload
        ? typeof payload.detail === 'string'
          ? payload.detail
          : 'invalid_request'
        : `http_${response.status}`
    throw new ApiError(response.status, detail)
  }
  return payload as T
}

const MESSAGES: Record<string, string> = {
  invalid_credentials: 'That email and password do not match an account.',
  email_taken: 'An account with that email already exists.',
  account_inactive: 'This account is suspended. The operator can tell you more.',
  too_many_attempts: 'Too many attempts. Wait a few minutes and try again.',
  csrf_failed: 'The page has been open too long. Reload and try again.',
  origin_not_allowed: 'That request came from an unexpected place.',
  invalid_code: 'That code is not right, or it has already been used.',
  challenge_expired: 'That sign-in attempt has expired. Start again.',
  invalid_reset_token: 'That reset link is no longer valid. Request a new one.',
  mfa_already_enabled: 'Two-factor authentication is already on.',
  no_pending_enrolment: 'Start the enrolment again.',
  mfa_not_enabled: 'Two-factor authentication is not on for this account.',
  admin_mfa_required: 'Administrators must keep two-factor authentication on.',
  reauth_required: 'Confirm it is you to continue.',
  session_not_found: 'That session is already gone.',
  password_matches_email: 'Choose a password that is not your email address.',
  mfa_enrolment_required: 'Finish setting up two-factor authentication first.',
  version_conflict: 'This entry was changed somewhere else. Reload before saving again.',
  version_required: 'Reload the entry before saving a new draft.',
  entry_not_found: 'That entry no longer exists.',
  tag_exists: 'A tag with that name already exists.',
  tag_not_found: 'That tag no longer exists.',
  invalid_tag: 'One of those tags no longer exists.',
  invalid_cursor: 'This page of the diary has expired. Start from the top.',
  invalid_month: 'That month is not a month.',
  asset_in_use: 'That image is still used by an entry. Remove it there first.',
  asset_not_found: 'That image no longer exists.',
  task_not_found: 'That task no longer exists.',
  task_category_not_found: 'That category no longer exists.',
  task_category_exists: 'A category with that name already exists.',
  task_category_in_use: 'That category still has tasks. Move them first.',
  task_times_need_timezone: 'A due time needs a timezone.',
  unsupported_image: 'Only JPEG, PNG, WebP and GIF images are accepted.',
  file_too_large: 'Images must be 10 MB or smaller.',
  too_many_files: 'Upload at most eight images at a time.',
  document_too_large: 'This entry is too long to save.',
  document_too_deep: 'That nesting is deeper than a diary needs.',
  invalid_document: 'The document could not be read.',
  export_limit_reached: 'An export was already prepared in the last 24 hours. Try again later.',
  export_expired: 'That archive has already been downloaded or has expired.',
  invalid_download_token: 'That download link is not valid.',
  export_failed: 'The archive could not be built. Try again in a moment.',
  export_not_found: 'That export no longer exists.',
}

export function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return MESSAGES[error.detail] ?? `Something went wrong (${error.detail}).`
  }
  if (error instanceof Error && error.message) {
    return error.message
  }
  return 'The service is unreachable. Check the connection and try again.'
}

/** A last save on page hide, using keepalive so the browser finishes it. */
export function sendKeepalive(
  path: string,
  body: unknown,
  method: 'POST' | 'PATCH' = 'PATCH',
): void {
  const token = readCsrfToken()
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) headers['X-CSRF-Token'] = token
  void fetch(`${API_ROOT}${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: JSON.stringify(body),
    keepalive: true,
  }).catch(() => undefined)
}

