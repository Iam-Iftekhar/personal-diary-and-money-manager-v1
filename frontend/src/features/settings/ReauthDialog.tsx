import type { FormEvent } from 'react'
import { useEffect, useState } from 'react'

import { authApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'
import { Dialog } from '../../design/Sheet'

/**
 * The step-up sheet, shared by the security settings and the operator panel.
 *
 * A sensitive request that answers `reauth_required` opens this; confirming it
 * stamps the session for five minutes, and the caller retries the action once.
 */
export function ReauthDialog({
  open,
  needsCode,
  onClose,
  onConfirmed,
}: {
  open: boolean
  needsCode: boolean
  onClose: () => void
  onConfirmed: () => void
}) {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) {
      setPassword('')
      setCode('')
      setError(null)
      setBusy(false)
    }
  }, [open])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await authApi.reauth({ password, code: code || undefined })
      onConfirmed()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Confirm it is you"
      description="Sensitive changes ask for the password again within five minutes of a confirmed sign-in."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="reauth-form" disabled={busy}>
            {busy ? 'Confirming…' : 'Confirm'}
          </Button>
        </>
      }
    >
      <form id="reauth-form" onSubmit={handleSubmit} className="flex flex-col gap-5">
        <Input
          label="Password"
          type="password"
          autoComplete="current-password"
          autoFocus
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        {needsCode ? (
          <Input
            label="Code from the app"
            inputMode="numeric"
            autoComplete="one-time-code"
            placeholder="000000 or a recovery code"
            className="font-mono"
            value={code}
            onChange={(event) => setCode(event.target.value)}
          />
        ) : null}
        {error ? (
          <p role="alert" className="text-[13px] text-danger">
            {error}
          </p>
        ) : null}
      </form>
    </Dialog>
  )
}
