import { useState } from 'react'
import type { FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { authApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'

type MfaLocationState = { challenge?: string } | null

export function MfaPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { setUser } = useSession()
  const challenge = (location.state as MfaLocationState)?.challenge
  const [code, setCode] = useState('')
  const [recovery, setRecovery] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!challenge) {
    return <Navigate to="/auth/login" replace />
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const result = await authApi.verifyMfa({ challenge: challenge as string, code })
      setUser(result.user)
      navigate('/', { replace: true })
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <p className="eyebrow">Second factor</p>
      <h1 className="display mt-3 text-[38px] text-ink">
        {recovery ? 'Use a recovery code.' : 'Six digits.'}
      </h1>
      <p className="mt-3 text-[14px] leading-relaxed text-muted">
        {recovery
          ? 'Each recovery code works once. A new set can be made from your security settings.'
          : 'Open your authenticator and enter the code it shows for Ifty.'}
      </p>

      <form onSubmit={handleSubmit} className="mt-9 flex flex-col gap-6">
        <Input
          label={recovery ? 'Recovery code' : 'Code'}
          inputMode={recovery ? 'text' : 'numeric'}
          autoComplete="one-time-code"
          autoFocus
          required
          placeholder={recovery ? 'ABCD-EFGH' : '000000'}
          className={recovery ? 'font-mono tracking-[0.08em]' : 'font-mono tracking-[0.4em]'}
          value={code}
          onChange={(event) => setCode(event.target.value)}
        />

        {error ? (
          <p role="alert" className="text-[13px] leading-snug text-danger">
            {error}
          </p>
        ) : null}

        <Button type="submit" disabled={busy} className="w-full">
          {busy ? 'Checking…' : 'Continue'}
        </Button>
      </form>

      <div className="mt-8 flex flex-col gap-3 border-t border-rule pt-5 text-[13px]">
        <button
          type="button"
          onClick={() => {
            setRecovery((value) => !value)
            setCode('')
            setError(null)
          }}
          className="self-start text-muted hover:text-ink"
        >
          {recovery ? 'Use an authenticator code instead' : 'Use a recovery code instead'}
        </button>
        <button
          type="button"
          onClick={() => navigate('/auth/login', { replace: true })}
          className="self-start text-muted hover:text-ink"
        >
          Back to sign in
        </button>
      </div>
    </div>
  )
}
