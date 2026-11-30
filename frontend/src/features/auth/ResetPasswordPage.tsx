import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { authApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'

const MIN_PASSWORD = 10

export function ResetPasswordPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (password.length < MIN_PASSWORD) {
      setError(`Use at least ${MIN_PASSWORD} characters for the password.`)
      return
    }
    if (password !== confirmation) {
      setError('The two passwords do not match.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await authApi.resetPassword({ token, new_password: password })
      setDone(true)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  if (!token) {
    return (
      <div>
        <p className="eyebrow">Reset link</p>
        <h1 className="display mt-3 text-[38px] text-ink">Nothing to reset.</h1>
        <p className="mt-3 text-[14px] leading-relaxed text-muted">
          This page needs a token from a reset link. Request a fresh one and open the link
          exactly as it was sent.
        </p>
        <Link
          to="/auth/forgot-password"
          className="mt-8 inline-block border-t border-rule pt-5 text-[13px] text-muted hover:text-ink"
        >
          Request a reset link
        </Link>
      </div>
    )
  }

  if (done) {
    return (
      <div>
        <p className="eyebrow">Password changed</p>
        <h1 className="display mt-3 text-[38px] text-ink">Done.</h1>
        <p className="mt-3 text-[14px] leading-relaxed text-muted">
          Every other session was signed out. Sign in with the new password.
        </p>
        <Link
          to="/auth/login"
          className="mt-8 inline-block border-t border-rule pt-5 text-[13px] text-ink underline underline-offset-4"
        >
          Sign in
        </Link>
      </div>
    )
  }

  return (
    <div>
      <p className="eyebrow">New password</p>
      <h1 className="display mt-3 text-[38px] text-ink">Choose one.</h1>
      <p className="mt-3 text-[14px] leading-relaxed text-muted">
        The link is single-use. Setting a password here ends every other session on the
        account.
      </p>

      <form onSubmit={handleSubmit} className="mt-9 flex flex-col gap-6">
        <Input
          label="New password"
          type="password"
          autoComplete="new-password"
          required
          hint={`At least ${MIN_PASSWORD} characters.`}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <Input
          label="Repeat it"
          type="password"
          autoComplete="new-password"
          required
          value={confirmation}
          onChange={(event) => setConfirmation(event.target.value)}
        />

        {error ? (
          <p role="alert" className="text-[13px] leading-snug text-danger">
            {error}
          </p>
        ) : null}

        <Button type="submit" disabled={busy} className="w-full">
          {busy ? 'Saving…' : 'Set the password'}
        </Button>
      </form>
    </div>
  )
}
