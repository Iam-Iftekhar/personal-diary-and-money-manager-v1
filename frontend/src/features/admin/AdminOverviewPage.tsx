import { useEffect, useState } from 'react'

import { adminApi, type AdminHealth, type AdminStats } from '../../api/admin'
import { messageFor } from '../../api/client'
import { Skeleton } from '../../design/Skeleton'
import { cn } from '../../lib/cn'

import { shortMoment } from './format'

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">{label}</dt>
      <dd className="mt-1.5 font-mono text-[26px] leading-none tabular-nums text-ink">{value}</dd>
    </div>
  )
}

function HealthRow({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-rule py-2.5">
      <dt className="text-[13px] text-muted">{label}</dt>
      <dd className={cn('font-mono text-[13px] tabular-nums', tone ?? 'text-ink')}>{value}</dd>
    </div>
  )
}

function drillState(drill: AdminHealth['drill']): { label: string; tone: string } {
  if (drill.stale) return { label: 'stale', tone: 'text-ochre-text' }
  if (drill.passed === true) return { label: 'passed', tone: 'text-sage-text' }
  if (drill.passed === false) return { label: 'failed', tone: 'text-danger' }
  return { label: 'unclear', tone: 'text-ink' }
}

export function AdminOverviewPage() {
  const [stats, setStats] = useState<AdminStats | null>(null)
  const [health, setHealth] = useState<AdminHealth | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    Promise.all([adminApi.stats(), adminApi.health()])
      .then(([loadedStats, loadedHealth]) => {
        if (!alive) return
        setStats(loadedStats)
        setHealth(loadedHealth)
      })
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
    return () => {
      alive = false
    }
  }, [])

  if (error) {
    return (
      <p role="alert" className="border-t border-rule pt-4 text-[13px] text-danger">
        {error}
      </p>
    )
  }

  if (!stats || !health) {
    return (
      <div aria-busy="true">
        <Skeleton lines={3} />
        <Skeleton className="mt-8" lines={2} />
      </div>
    )
  }

  const backup = health.backup
  const drill = health.drill
  const state = drillState(drill)

  return (
    <div className="flex flex-col gap-10">
      <section aria-labelledby="accounts">
        <h2 id="accounts" className="eyebrow">
          Accounts
        </h2>
        <dl className="mt-3 grid grid-cols-2 gap-x-8 gap-y-7 border-t border-rule pt-5 sm:grid-cols-4">
          <Figure label="Accounts" value={String(stats.users_total)} />
          <Figure label="Active" value={String(stats.users_active)} />
          <Figure label="Suspended" value={String(stats.users_suspended)} />
          <Figure label="Admins" value={String(stats.admins)} />
        </dl>
        <dl className="mt-7 grid grid-cols-2 gap-x-8 gap-y-7 sm:grid-cols-4">
          <Figure label="With a factor" value={String(stats.mfa_enabled)} />
          <Figure label="Joined this week" value={String(stats.new_users_7d)} />
          <Figure label="Sessions open" value={String(stats.active_sessions)} />
          <Figure label="Failed sign-ins" value={String(stats.failed_logins_24h)} />
        </dl>
      </section>

      <section aria-labelledby="health" className="border-t border-rule pt-7">
        <div className="flex items-baseline justify-between gap-4">
          <h2 id="health" className="text-[20px] text-ink">
            Health
          </h2>
          <span
            className={cn(
              'font-mono text-[10px] uppercase tracking-[0.1em]',
              health.status === 'ok' ? 'text-sage-text' : 'text-danger',
            )}
          >
            {health.status === 'ok' ? 'Nominal' : 'Degraded'}
          </span>
        </div>

        <dl className="mt-3 border-t border-rule">
          <HealthRow label="Database" value={health.database} tone={health.database === 'up' ? 'text-teal' : 'text-danger'} />
          <HealthRow label="Version" value={health.version} />
          <HealthRow label="Open sessions" value={String(health.active_sessions)} />
          <HealthRow label="Audit rows" value={String(health.audit_events)} />
        </dl>

        <div className="mt-6 border-l-2 border-ochre bg-surface px-4 py-3">
          <p className="eyebrow">Last backup</p>
          {backup.recorded_at ? (
            <>
              <p className="mt-1 font-mono text-[13px] tabular-nums text-ink">
                {shortMoment(backup.recorded_at)}
              </p>
              {backup.dump ? (
                <p className="mt-1 font-mono text-[12px] text-muted">
                  {backup.dump}
                  {backup.byte_size ? ` · ${(backup.byte_size / 1024 / 1024).toFixed(1)} MB` : ''}
                </p>
              ) : null}
            </>
          ) : (
            <p className="mt-1 text-[13px] leading-relaxed text-muted">{backup.note}</p>
          )}
          <p className="mt-1.5 text-[12px] leading-relaxed text-muted">
            A restore point is written by the backup scripts; until one exists this panel says so
            rather than showing a date.
          </p>
        </div>

        <div className="mt-4 border-l-2 border-ochre bg-surface px-4 py-3">
          <p className="eyebrow">Last restore drill</p>
          {drill.run_at ? (
            <>
              <p className="mt-1 font-mono text-[13px] tabular-nums text-ink">
                {shortMoment(drill.run_at)} ·{' '}
                <span className={state.tone}>{state.label}</span>
              </p>
              <p className="mt-1 text-[13px] leading-relaxed text-muted">{drill.note}</p>
            </>
          ) : (
            <p className="mt-1 text-[13px] leading-relaxed text-muted">{drill.note}</p>
          )}
          <p className="mt-1.5 text-[12px] leading-relaxed text-muted">
            Written by restore-drill.sh after restoring the newest backup into a scratch database
            and comparing row counts, finance totals and media checksums. A drill older than the
            newest backup is marked stale: a failed or stale drill means the newest backup is not
            proven.
          </p>
        </div>
      </section>
    </div>
  )
}
