import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { accountApi, authApi, type Enrolment, type SessionRow, type User } from '../../api/auth'
import { ApiError, messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'
import { Dialog } from '../../design/Sheet'

import { ReauthDialog } from './ReauthDialog'

type Run = (action: () => Promise<void>) => Promise<void>

function shortDate(value: string): string {
  return new Date(value).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function describeAgent(agent: string | null): string {
  if (!agent) return 'Unknown browser'
  if (/Firefox/i.test(agent)) return 'Firefox'
  if (/Edg\//i.test(agent)) return 'Edge'
  if (/Chrome/i.test(agent)) return 'Chrome'
  if (/Safari/i.test(agent)) return 'Safari'
  return agent.slice(0, 40)
}

function Notice({ tone, children }: { tone: 'error' | 'ok'; children: string }) {
  return (
    <p
      role={tone === 'error' ? 'alert' : 'status'}
      className={tone === 'error' ? 'text-[13px] text-danger' : 'text-[13px] text-sage-text'}
    >
      {children}
    </p>
  )
}

export function SecurityPage() {
  const { user, refresh } = useSession()
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [pending, setPending] = useState<(() => Promise<void>) | null>(null)

  const run = useCallback<Run>(async (action) => {
    setError(null)
    setNotice(null)
    try {
      await action()
    } catch (caught) {
      if (caught instanceof ApiError && caught.isReauthRequired) {
        setPending(() => action)
        return
      }
      setError(messageFor(caught))
    }
  }, [])

  if (!user) return null

  return (
    <div className="flex flex-col gap-10">
      <PasswordSection run={run} onDone={setNotice} />

      <div className="border-t border-rule pt-8">
        <MfaSection
          user={user}
          run={run}
          refresh={refresh}
          onDone={(message) => {
            setNotice(message)
            void refresh()
          }}
        />
      </div>

      <div className="border-t border-rule pt-8">
        <SessionsSection run={run} onDone={setNotice} />
      </div>

      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone="ok">{notice}</Notice> : null}

      <ReauthDialog
        open={pending !== null}
        needsCode={user.mfa_state === 'enabled'}
        onClose={() => setPending(null)}
        onConfirmed={() => {
          const action = pending
          setPending(null)
          if (action) void run(action)
        }}
      />
    </div>
  )
}

function PasswordSection({ run, onDone }: { run: Run; onDone: (message: string) => void }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    await run(async () => {
      await authApi.changePassword({ current_password: current, new_password: next })
      setCurrent('')
      setNext('')
      onDone('Password changed. Every other session was signed out.')
    })
    setBusy(false)
  }

  return (
    <section className="max-w-[520px]">
      <h2 className="text-[22px] text-ink">Password</h2>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
        Changing it signs out every other device.
      </p>

      <form onSubmit={handleSubmit} className="mt-6 flex flex-col gap-6">
        <Input
          label="Current password"
          type="password"
          autoComplete="current-password"
          required
          value={current}
          onChange={(event) => setCurrent(event.target.value)}
        />
        <Input
          label="New password"
          type="password"
          autoComplete="new-password"
          required
          hint="At least 10 characters."
          value={next}
          onChange={(event) => setNext(event.target.value)}
        />
        <div>
          <Button type="submit" disabled={busy}>
            {busy ? 'Saving…' : 'Change password'}
          </Button>
        </div>
      </form>
    </section>
  )
}

function MfaSection({
  user,
  run,
  refresh,
  onDone,
}: {
  user: User
  run: Run
  refresh: () => Promise<unknown>
  onDone: (message: string) => void
}) {
  const [enrolment, setEnrolment] = useState<Enrolment | null>(null)
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [dialog, setDialog] = useState<'disable' | 'regenerate' | null>(null)

  async function startEnrolment() {
    setBusy(true)
    await run(async () => {
      const result = await accountApi.enrolMfa()
      setEnrolment(result)
      setCodes(null)
      setCode('')
      // The account is now 'pending'; keep the badge and the banner in step.
      await refresh()
    })
    setBusy(false)
  }

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    await run(async () => {
      const result = await accountApi.confirmMfa({ code })
      setCodes(result.recovery_codes)
      setEnrolment(null)
      onDone('Two-factor authentication is on.')
    })
    setBusy(false)
  }

  async function cancelEnrolment() {
    await run(async () => {
      await accountApi.cancelEnrolment()
      setEnrolment(null)
      setCode('')
      await refresh()
    })
  }

  async function disable(password: string) {
    await run(async () => {
      await accountApi.disableMfa({ password })
      setDialog(null)
      setCodes(null)
      onDone('Two-factor authentication is off.')
    })
  }

  async function regenerate(password: string) {
    await run(async () => {
      const result = await accountApi.regenerateRecoveryCodes({ password })
      setCodes(result.recovery_codes)
      setDialog(null)
      onDone('New recovery codes. The old ones no longer work.')
    })
  }

  return (
    <section className="max-w-[560px]">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-[22px] text-ink">Two-factor authentication</h2>
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
          {user.mfa_state === 'enabled' ? 'On' : user.mfa_state === 'pending' ? 'Pending' : 'Off'}
        </span>
      </div>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
        A six-digit code from an authenticator app, plus ten single-use recovery codes for the
        day the phone is gone.
      </p>

      {codes ? (
        <div className="mt-6 border-l-2 border-ochre bg-surface py-4 pl-4 pr-4">
          <p className="text-[13px] text-ink">
            These codes are shown once. Keep them somewhere that is not this device.
          </p>
          <ul className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1.5 font-mono text-[13px] tracking-[0.06em] text-ink">
            {codes.map((recoveryCode) => (
              <li key={recoveryCode}>{recoveryCode}</li>
            ))}
          </ul>
          <Button
            size="sm"
            variant="secondary"
            className="mt-4"
            onClick={() => {
              const blob = new Blob([codes.join('\n')], { type: 'text/plain' })
              const url = URL.createObjectURL(blob)
              const link = document.createElement('a')
              link.href = url
              link.download = 'ifty-recovery-codes.txt'
              link.click()
              URL.revokeObjectURL(url)
            }}
          >
            Download as text
          </Button>
        </div>
      ) : null}

      {enrolment ? (
        <form onSubmit={confirm} className="mt-6 flex flex-col gap-5">
          <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
            <img
              src={enrolment.qr_data_uri}
              alt="QR code for the authenticator app"
              className="h-[168px] w-[168px] shrink-0 border border-rule bg-surface p-2"
            />
            <div className="min-w-0">
              <p className="text-[13px] leading-relaxed text-muted">
                Scan this with your authenticator, or type the key by hand:
              </p>
              <p className="mt-2 break-all font-mono text-[13px] tracking-[0.06em] text-ink">
                {enrolment.secret}
              </p>
            </div>
          </div>

          <Input
            label="Code from the app"
            inputMode="numeric"
            autoComplete="one-time-code"
            required
            placeholder="000000"
            className="font-mono tracking-[0.4em]"
            value={code}
            onChange={(event) => setCode(event.target.value)}
          />

          <div className="flex items-center gap-3">
            <Button type="submit" disabled={busy}>
              {busy ? 'Checking…' : 'Turn on two-factor'}
            </Button>
            <Button variant="ghost" onClick={() => void cancelEnrolment()}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}

      {!enrolment && !codes ? (
        <div className="mt-6">
          {user.mfa_state === 'enabled' ? (
            <div className="flex flex-wrap gap-3">
              <Button variant="secondary" onClick={() => setDialog('regenerate')}>
                New recovery codes
              </Button>
              <Button variant="danger" onClick={() => setDialog('disable')}>
                Turn off
              </Button>
            </div>
          ) : (
            <Button onClick={() => void startEnrolment()} disabled={busy}>
              {busy ? 'Preparing…' : 'Set up two-factor'}
            </Button>
          )}
        </div>
      ) : null}

      <PasswordDialog
        open={dialog !== null}
        title={dialog === 'disable' ? 'Turn off two-factor' : 'New recovery codes'}
        description={
          dialog === 'disable'
            ? 'Confirm your password. The next sign-in will ask for it alone.'
            : 'Confirm your password to replace all ten codes.'
        }
        action={dialog === 'disable' ? 'Turn off' : 'Replace codes'}
        onClose={() => setDialog(null)}
        onSubmit={dialog === 'disable' ? disable : regenerate}
      />
    </section>
  )
}

function PasswordDialog({
  open,
  title,
  description,
  action,
  onClose,
  onSubmit,
}: {
  open: boolean
  title: string
  description: string
  action: string
  onClose: () => void
  onSubmit: (password: string) => Promise<void>
}) {
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) {
      setPassword('')
      setBusy(false)
    }
  }, [open])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    await onSubmit(password)
    setBusy(false)
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="password-confirm"
            variant={action === 'Turn off' ? 'danger' : 'primary'}
            disabled={busy}
          >
            {busy ? 'Working…' : action}
          </Button>
        </>
      }
    >
      <form id="password-confirm" onSubmit={handleSubmit}>
        <Input
          label="Password"
          type="password"
          autoComplete="current-password"
          autoFocus
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
      </form>
    </Dialog>
  )
}

function SessionsSection({ run, onDone }: { run: Run; onDone: (message: string) => void }) {
  const [sessions, setSessions] = useState<SessionRow[]>([])
  const [current, setCurrent] = useState<string>('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const result = await authApi.sessions()
      setSessions(result.sessions)
      setCurrent(result.current_session_id)
    } catch {
      // The list is a convenience; the guards above are what matter.
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function revoke(id: string) {
    setBusy(true)
    await run(async () => {
      await authApi.revokeSession(id)
      await load()
      onDone('That session was signed out.')
    })
    setBusy(false)
  }

  async function revokeOthers() {
    setBusy(true)
    await run(async () => {
      await authApi.revokeOtherSessions()
      await load()
      onDone('Every other session was signed out.')
    })
    setBusy(false)
  }

  return (
    <section className="max-w-[560px]">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-[22px] text-ink">Sessions</h2>
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
          {sessions.length} open
        </span>
      </div>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
        Each browser that signed in, and when it was last used.
      </p>

      <ul className="mt-4 border-t border-rule">
        {sessions.map((session) => (
          <li
            key={session.id}
            className="flex items-start justify-between gap-4 border-b border-rule py-3"
          >
            <div className="min-w-0">
              <p className="text-[14px] text-ink">
                {describeAgent(session.user_agent)}
                {session.id === current ? (
                  <span className="ml-2 font-mono text-[10px] uppercase tracking-[0.1em] text-ochre-text">
                    This one
                  </span>
                ) : null}
              </p>
              <p className="mt-0.5 text-[12px] text-muted">
                Signed in {shortDate(session.created_at)}
                {session.last_used_at ? ` · last used ${shortDate(session.last_used_at)}` : ''}
              </p>
            </div>
            {session.id === current ? null : (
              <button
                type="button"
                onClick={() => void revoke(session.id)}
                disabled={busy}
                className="shrink-0 text-[12px] text-muted underline underline-offset-4 hover:text-danger"
              >
                Sign out
              </button>
            )}
          </li>
        ))}
      </ul>

      {sessions.length > 1 ? (
        <Button
          variant="secondary"
          size="sm"
          className="mt-4"
          disabled={busy}
          onClick={() => void revokeOthers()}
        >
          Sign out everywhere else
        </Button>
      ) : null}
    </section>
  )
}
