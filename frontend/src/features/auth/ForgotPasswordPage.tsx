import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { authApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await authApi.forgotPassword({ email })
      setSent(true)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  if (sent) {
    return (
      <div>
        <p className="eyebrow">Reset requested</p>
        <h1 className="display mt-3 text-[38px] text-ink">Check the log.</h1>
        <p className="mt-3 text-[14px] leading-relaxed text-muted">
          This installation has no mail transport yet, so the reset link is written to the
          API log instead of an inbox. If that address has an account, the link is there
          and expires in an hour.
        </p>
        <p className="mt-6 border-l-2 border-ochre bg-surface py-2 pl-3 text-[13px] text-ink">
          Nothing is sent to addresses without an account — the answer is the same either
          way.
        </p>
        <Link
          to="/auth/login"
          className="mt-8 inline-block border-t border-rule pt-5 text-[13px] text-muted hover:text-ink"
        >
          Back to sign in
        </Link>
      </div>
    )
  }

  return (
    <div>
      <p className="eyebrow">Password</p>
      <h1 className="display mt-3 text-[38px] text-ink">Forgotten it.</h1>
      <p className="mt-3 text-[14px] leading-relaxed text-muted">
        Enter the address on the account and a reset link will be produced. It works once
        and expires in an hour.
      </p>

      <form onSubmit={handleSubmit} className="mt-9 flex flex-col gap-6">
        <Input
          label="Email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />

        {error ? (
          <p role="alert" className="text-[13px] leading-snug text-danger">
            {error}
          </p>
        ) : null}

        <Button type="submit" disabled={busy} className="w-full">
          {busy ? 'Sending…' : 'Send the link'}
        </Button>
      </form>

      <Link
        to="/auth/login"
        className="mt-8 inline-block border-t border-rule pt-5 text-[13px] text-muted hover:text-ink"
      >
        Back to sign in
      </Link>
    </div>
  )
}
