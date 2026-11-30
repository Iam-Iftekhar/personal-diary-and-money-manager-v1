import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { adminApi, type AuditRow } from '../../api/admin'
import { messageFor } from '../../api/client'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'
import { Skeleton } from '../../design/Skeleton'

import { shortMoment } from './format'

const PAGE_SIZE = 40

export function AdminAuditPage() {
  const [draft, setDraft] = useState('')
  const [action, setAction] = useState('')
  const [rows, setRows] = useState<AuditRow[]>([])
  const [total, setTotal] = useState(0)
  const [next, setNext] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const page = await adminApi.audit({ action, limit: PAGE_SIZE })
      setRows(page.items)
      setTotal(page.total)
      setNext(page.next_cursor)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setLoading(false)
    }
  }, [action])

  useEffect(() => {
    void load()
  }, [load])

  async function more() {
    if (!next) return
    setLoading(true)
    try {
      const page = await adminApi.audit({ action, cursor: next, limit: PAGE_SIZE })
      setRows((current) => [...current, ...page.items])
      setNext(page.next_cursor)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setLoading(false)
    }
  }

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAction(draft.trim())
  }

  return (
    <div>
      <form onSubmit={apply} className="flex flex-col gap-4 sm:flex-row sm:items-end">
        <div className="w-full sm:max-w-[280px]">
          <Input
            label="Action"
            placeholder="admin.user"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
        </div>
        <Button type="submit" size="sm" variant="secondary">
          Filter
        </Button>
      </form>

      <p className="mt-6 border-b border-rule pb-2 font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
        {total} {total === 1 ? 'event' : 'events'}
      </p>

      {error ? (
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      {loading && rows.length === 0 ? (
        <div className="mt-5" aria-busy="true">
          <Skeleton lines={5} />
        </div>
      ) : rows.length === 0 ? (
        <p className="mt-5 text-[13px] leading-relaxed text-muted">Nothing recorded for that.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.id} className="grid gap-x-6 gap-y-1 border-b border-rule py-3 sm:grid-cols-[150px_1fr]">
              <p className="font-mono text-[11px] tabular-nums text-muted">
                {shortMoment(row.created_at)}
              </p>
              <div className="min-w-0">
                <p className="font-mono text-[12px] text-ink">{row.action}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-muted">
                  {row.actor_role ?? 'unknown'} · {row.target_type ?? 'no target'}
                  {row.actor_user_id ? ` · actor ${row.actor_user_id.slice(0, 8)}` : ''}
                  {row.target_id ? ` · target ${row.target_id.slice(0, 8)}` : ''}
                </p>
                {Object.keys(row.metadata).length > 0 ? (
                  <p className="mt-1 truncate font-mono text-[11px] text-muted/80">
                    {JSON.stringify(row.metadata)}
                  </p>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}

      {next ? (
        <Button
          variant="secondary"
          size="sm"
          className="mt-5"
          disabled={loading}
          onClick={() => void more()}
        >
          {loading ? 'Loading…' : 'More events'}
        </Button>
      ) : null}
    </div>
  )
}
