import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { adminApi, type AdminUserDetail } from '../../api/admin'
import { ApiError, messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Skeleton } from '../../design/Skeleton'
import { ReauthDialog } from '../settings/ReauthDialog'

import { shortMoment } from './format'

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">{label}</dt>
      <dd className="mt-1.5 text-[14px] text-ink">{value}</dd>
    </div>
  )
}

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-rule py-2">
      <dt className="text-[13px] text-muted">{label}</dt>
      <dd className="font-mono text-[13px] tabular-nums text-ink">{value}</dd>
    </div>
  )
}

export function AdminUserPage() {
  const { id } = useParams<{ id: string }>()
  const { user: me } = useSession()
  const [detail, setDetail] = useState<AdminUserDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState<(() => Promise<void>) | null>(null)

  const load = useCallback(async () => {
    if (!id) return
    try {
      setDetail(await adminApi.user(id))
    } catch (caught) {
      setError(messageFor(caught))
    }
  }, [id])

  useEffect(() => {
    void load()
  }, [load])

  const run = useCallback(
    async (action: () => Promise<void>) => {
      setBusy(true)
      setError(null)
      setNotice(null)
      try {
        await action()
        await load()
      } catch (caught) {
        if (caught instanceof ApiError && caught.isReauthRequired) {
          setPending(() => action)
          return
        }
        setError(messageFor(caught))
      } finally {
        setBusy(false)
      }
    },
    [load],
  )

  if (!id) return null

  if (!detail) {
    return (
      <div aria-busy="true">
        <Skeleton lines={3} />
        <Skeleton className="mt-6" lines={2} />
        {error ? (
          <p role="alert" className="mt-4 text-[13px] text-danger">
            {error}
          </p>
        ) : null}
      </div>
    )
  }

  const isSelf = me?.id === detail.id
  const nextStatus = detail.status === 'suspended' ? 'active' : 'suspended'
  const nextRole = detail.role === 'admin' ? 'user' : 'admin'

  return (
    <div className="flex flex-col gap-10">
      <div>
        <Link
          to="/admin/users"
          className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted underline underline-offset-4 hover:text-ink"
        >
          ← All accounts
        </Link>
        <h2 className="mt-3 font-serif text-[30px] leading-tight text-ink">
          {detail.display_name}
        </h2>
        <p className="mt-1 text-[13px] text-muted">{detail.email}</p>
      </div>

      <section aria-labelledby="standing">
        <h3 id="standing" className="eyebrow">
          Standing
        </h3>
        <dl className="mt-3 grid grid-cols-2 gap-x-8 gap-y-6 border-t border-rule pt-5 sm:grid-cols-4">
          <Fact label="Role" value={detail.role} />
          <Fact label="Status" value={detail.status} />
          <Fact label="Second factor" value={detail.mfa_state} />
          <Fact label="Sessions" value={String(detail.session_count)} />
          <Fact label="Joined" value={shortMoment(detail.created_at)} />
          <Fact label="Last sign-in" value={shortMoment(detail.last_login_at)} />
        </dl>
      </section>

      <section aria-labelledby="activity">
        <div className="flex items-baseline justify-between gap-4">
          <h3 id="activity" className="eyebrow">
            Activity summary
          </h3>
          <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
            Counts only
          </span>
        </div>
        <dl className="mt-3 grid gap-x-10 border-t border-rule pt-2 sm:grid-cols-2">
          <Count label="Diary entries" value={detail.activity.diary_entries} />
          <Count label="Tags" value={detail.activity.tags} />
          <Count label="Images" value={detail.activity.media_assets} />
          <Count label="Tasks" value={detail.activity.tasks} />
          <Count label="Accounts" value={detail.activity.accounts} />
          <Count label="Transactions" value={detail.activity.transactions} />
          <Count label="Transfers" value={detail.activity.transfers} />
          <Count label="Bills" value={detail.activity.bills} />
          <Count label="Budgets" value={detail.activity.budgets} />
        </dl>
        <p className="mt-3 text-[12px] leading-relaxed text-muted">
          No titles, amounts, notes or image bytes are returned to this panel — only how many
          rows exist.
        </p>
      </section>

      <section aria-labelledby="actions" className="border-t border-rule pt-7">
        <h3 id="actions" className="text-[20px] text-ink">
          Actions
        </h3>
        <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
          Every change asks for a step-up within five minutes and writes an audit row.
        </p>

        <div className="mt-5 flex flex-wrap gap-3">
          <Button
            variant={nextStatus === 'suspended' ? 'danger' : 'secondary'}
            disabled={busy || isSelf}
            onClick={() =>
              void run(async () => {
                await adminApi.setStatus(detail.id, nextStatus)
                setNotice(
                  nextStatus === 'suspended'
                    ? 'Account suspended and its sessions signed out.'
                    : 'Account active again.',
                )
              })
            }
          >
            {nextStatus === 'suspended' ? 'Suspend account' : 'Reactivate'}
          </Button>

          <Button
            variant="secondary"
            disabled={busy || isSelf || (nextRole === 'admin' && detail.mfa_state === 'disabled')}
            onClick={() =>
              void run(async () => {
                await adminApi.setRole(detail.id, nextRole)
                setNotice(nextRole === 'admin' ? 'Now an administrator.' : 'Administrator role removed.')
              })
            }
          >
            {nextRole === 'admin' ? 'Make administrator' : 'Make ordinary user'}
          </Button>

          <Button
            variant="secondary"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const result = await adminApi.revokeSessions(detail.id)
                setNotice(
                  `${result.revoked} ${result.revoked === 1 ? 'session' : 'sessions'} signed out.`,
                )
              })
            }
          >
            Sign out everywhere
          </Button>

          <Button
            variant="danger"
            disabled={busy || detail.mfa_state === 'disabled'}
            onClick={() =>
              void run(async () => {
                await adminApi.resetMfa(detail.id)
                setNotice(
                  detail.role === 'admin'
                    ? 'Factor cleared. The account must enrol again before the panel opens.'
                    : 'Factor cleared and sessions signed out.',
                )
              })
            }
          >
            Reset two-factor
          </Button>
        </div>

        {isSelf ? (
          <p className="mt-3 text-[12px] leading-relaxed text-muted">
            Your own role and status are changed from another administrator's session.
          </p>
        ) : null}
        {nextRole === 'admin' && detail.mfa_state === 'disabled' ? (
          <p className="mt-3 text-[12px] leading-relaxed text-muted">
            An administrator must have a second factor; this account must enrol before it can be
            promoted.
          </p>
        ) : null}

        {error ? (
          <p role="alert" className="mt-4 text-[13px] text-danger">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p role="status" className="mt-4 text-[13px] text-sage-text">
            {notice}
          </p>
        ) : null}
      </section>

      <ReauthDialog
        open={pending !== null}
        needsCode={me?.mfa_state === 'enabled'}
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
