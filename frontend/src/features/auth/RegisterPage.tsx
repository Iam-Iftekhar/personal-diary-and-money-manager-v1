import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { authApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'

const MIN_PASSWORD = 10

export function RegisterPage() {
  const navigate = useNavigate()
  const { setUser } = useSession()
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (password.length < MIN_PASSWORD) {
      setError(`Use at least ${MIN_PASSWORD} characters for the password.`)
      return
    }
    setBusy(true)
    setError(null)
    try {
      const user = await authApi.register({
        email,
        password,
        display_name: displayName,
      })
      setUser(user)
      navigate('/', { replace: true })
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <p className="eyebrow">New notebook</p>
      <h1 className="display mt-3 text-[38px] text-ink">Start one.</h1>
      <p className="mt-3 text-[14px] leading-relaxed text-muted">
        One account holds the whole notebook. A cash and a bank account plus a starter set
        of categories are created with it, so the money pages have somewhere to begin.
      </p>

      <form onSubmit={handleSubmit} className="mt-9 flex flex-col gap-6">
        <Input
          label="Name"
          autoComplete="name"
          required
          value={displayName}
          onChange={(event) => setDisplayName(event.target.value)}
        />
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
          autoComplete="new-password"
          required
          hint={`At least ${MIN_PASSWORD} characters.`}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        {error ? (
          <p role="alert" className="text-[13px] leading-snug text-danger">
            {error}
          </p>
        ) : null}

        <Button type="submit" disabled={busy} className="w-full">
          {busy ? 'Creating…' : 'Create account'}
        </Button>
      </form>

      <p className="mt-8 border-t border-rule pt-5 text-[13px] text-muted">
        Already have one?{' '}
        <Link to="/auth/login" className="text-ink underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </div>
  )
}
