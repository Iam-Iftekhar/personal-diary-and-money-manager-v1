import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'

import { authApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { setUser } = useSession()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const notice = (location.state as { notice?: string } | null)?.notice

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const result = await authApi.login({ email, password })
      if (result.mfa_required) {
        navigate('/auth/mfa', { state: { challenge: result.challenge }, replace: true })
        return
      }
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
      <p className="eyebrow">Sign in</p>
      <h1 className="display mt-3 text-[38px] text-ink">Welcome back.</h1>
      <p className="mt-3 text-[14px] leading-relaxed text-muted">
        Your entries, money and tasks are behind this door, and nowhere else.
      </p>

      {notice ? (
        <p className="mt-6 border-l-2 border-sage bg-surface py-2 pl-3 text-[13px] text-ink">
          {notice}
        </p>
      ) : null}

      <form onSubmit={handleSubmit} className="mt-9 flex flex-col gap-6">
        <Input
          label="Email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <Input
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        {error ? (
          <p role="alert" className="text-[13px] leading-snug text-danger">
            {error}
          </p>
        ) : null}

        <Button type="submit" disabled={busy} className="w-full">
          {busy ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>

      <div className="mt-8 flex flex-col gap-3 border-t border-rule pt-5 text-[13px]">
        <Link to="/auth/forgot-password" className="text-muted hover:text-ink">
          Forgot your password?
        </Link>
        <p className="text-muted">
          No account yet?{' '}
          <Link to="/auth/register" className="text-ink underline underline-offset-4">
            Create one
          </Link>
        </p>
      </div>
    </div>
  )
}
