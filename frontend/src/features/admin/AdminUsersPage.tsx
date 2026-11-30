import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { adminApi, type AdminUser, type AdminUserSort } from '../../api/admin'
import { messageFor } from '../../api/client'
import { Button } from '../../design/Button'
import { Input, Select } from '../../design/Field'
import { Skeleton } from '../../design/Skeleton'
import { cn } from '../../lib/cn'

const PAGE_SIZE = 25

export function AdminUsersPage() {
  const [draft, setDraft] = useState('')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [role, setRole] = useState('')
  const [sort, setSort] = useState<AdminUserSort>('created_desc')
  const [rows, setRows] = useState<AdminUser[]>([])
  const [total, setTotal] = useState(0)
  const [next, setNext] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const page = await adminApi.users({
        q,
        status,
        role,
        sort,
        limit: PAGE_SIZE,
      })
      setRows(page.items)
      setTotal(page.total)
      setNext(page.next_cursor)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setLoading(false)
    }
  }, [q, status, role, sort])

  useEffect(() => {
    void load()
  }, [load])

  async function more() {
    if (!next) return
    setLoading(true)
    try {
      const page = await adminApi.users({ q, status, role, sort, cursor: next, limit: PAGE_SIZE })
      setRows((current) => [...current, ...page.items])
      setNext(page.next_cursor)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setLoading(false)
    }
  }

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setQ(draft.trim())
  }

  return (
    <div>
      <form onSubmit={search} className="grid gap-5 sm:grid-cols-[1.6fr_1fr_1fr_1fr] sm:items-end">
        <Input
          label="Search"
          placeholder="Email or name"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <Select
          label="Status"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
          options={[
            { value: '', label: 'Any' },
            { value: 'active', label: 'Active' },
            { value: 'suspended', label: 'Suspended' },
          ]}
        />
        <Select
          label="Role"
          value={role}
          onChange={(event) => setRole(event.target.value)}
          options={[
            { value: '', label: 'Any' },
            { value: 'user', label: 'User' },
            { value: 'admin', label: 'Admin' },
          ]}
        />
        <Select
          label="Order"
          value={sort}
          onChange={(event) => setSort(event.target.value as AdminUserSort)}
          options={[
            { value: 'created_desc', label: 'Newest' },
            { value: 'created_asc', label: 'Oldest' },
            { value: 'last_login_desc', label: 'Recent sign-in' },
            { value: 'email', label: 'Email' },
          ]}
        />
        <div className="sm:col-span-4">
          <Button type="submit" size="sm" variant="secondary">
            Apply
          </Button>
        </div>
      </form>

      <p className="mt-6 flex items-baseline justify-between gap-4 border-b border-rule pb-2 font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
        <span>{total} accounts</span>
        <span>Open sessions</span>
      </p>

      {error ? (
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      {loading && rows.length === 0 ? (
        <div className="mt-5" aria-busy="true">
          <Skeleton lines={4} />
        </div>
      ) : rows.length === 0 ? (
        <p className="mt-5 text-[13px] leading-relaxed text-muted">
          No account matches that.
        </p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.id}>
              <Link
                to={`/admin/users/${row.id}`}
                className="group grid grid-cols-[1fr_auto] items-baseline gap-x-4 gap-y-1 border-b border-rule py-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-[14px] text-ink group-hover:underline group-hover:underline-offset-4">
                    {row.display_name}
                  </p>
                  <p className="truncate text-[12px] text-muted">{row.email}</p>
                </div>
                <div className="text-right">
                  <p
                    className={cn(
                      'font-mono text-[10px] uppercase tracking-[0.1em]',
                      row.status === 'suspended' ? 'text-danger' : 'text-muted',
                    )}
                  >
                    {row.role} · {row.status}
                    {row.mfa_state === 'enabled' ? ' · 2fa' : ''}
                  </p>
                  <p className="mt-1 font-mono text-[11px] tabular-nums text-muted">
                    {row.session_count}
                  </p>
                </div>
              </Link>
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
          {loading ? 'Loading…' : 'More accounts'}
        </Button>
      ) : null}
    </div>
  )
}
