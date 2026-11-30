import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { accountApi } from '../../api/auth'
import { ApiError, messageFor } from '../../api/client'
import { exportApi, type ExportJob } from '../../api/export'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'

import { ReauthDialog } from './ReauthDialog'

function megabytes(bytes: number | null): string {
  if (!bytes) return ''
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function DataPage() {
  const { user } = useSession()
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [job, setJob] = useState<ExportJob | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const [exportBusy, setExportBusy] = useState(false)
  const [reauthOpen, setReauthOpen] = useState(false)

  if (!user) return null

  async function prepareExport() {
    setExportBusy(true)
    setExportError(null)
    try {
      setJob(await exportApi.create())
    } catch (caught) {
      if (caught instanceof ApiError && caught.isReauthRequired) {
        setReauthOpen(true)
      } else {
        setExportError(messageFor(caught))
      }
    } finally {
      setExportBusy(false)
    }
  }

  async function refreshExport() {
    if (!job) return
    try {
      setJob(await exportApi.read(job.id))
    } catch (caught) {
      setExportError(messageFor(caught))
    }
  }

  async function deleteExport() {
    if (!job) return
    setExportBusy(true)
    setExportError(null)
    try {
      await exportApi.remove(job.id)
      setJob(await exportApi.read(job.id))
    } catch (caught) {
      setExportError(messageFor(caught))
    } finally {
      setExportBusy(false)
    }
  }

  async function handleDelete(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!confirmed) {
      setError('Tick the box to confirm the deletion.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await accountApi.deleteAccount({ password })
      navigate('/auth/login', {
        replace: true,
        state: { notice: 'The account and everything in it were deleted.' },
      })
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="max-w-[560px]">
      <h2 className="text-[22px] text-ink">Your data</h2>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
        What the notebook holds about you, and how to take it away or remove it.
      </p>

      <div className="mt-8 border-t border-rule pt-6">
        <p className="text-[14px] text-ink">Export everything</p>
        <p className="mt-1.5 max-w-[52ch] text-[13px] leading-relaxed text-muted">
          A zip of your entries, images, ledger and tasks, with a README that explains the layout.
          The link works once and expires an hour after the archive is built. One export per day.
        </p>

        {job ? (
          <div className="mt-4 border-l-2 border-ochre bg-surface px-4 py-3">
            <p className="font-mono text-[11px] uppercase tracking-[0.1em] text-muted">
              {job.status === 'ready'
                ? 'Ready to download'
                : job.status === 'failed'
                  ? 'Could not be prepared'
                  : 'No longer available'}
            </p>
            {job.status === 'ready' && job.download_url ? (
              <>
                <p className="mt-1 text-[13px] leading-relaxed text-muted">
                  {megabytes(job.byte_size)}
                  {job.byte_size ? ' · ' : ''}
                  sha256 {job.sha256?.slice(0, 12)}…
                </p>
                <a
                  href={job.download_url}
                  download
                  onClick={() => window.setTimeout(refreshExport, 2000)}
                  className="mt-3 inline-flex h-10 items-center rounded-sm bg-ink px-4 text-sm font-medium text-paper hover:bg-ink-soft"
                >
                  Download the archive
                </a>
                <p className="mt-2 text-[12px] leading-relaxed text-muted">
                  The file is removed as soon as it is sent. The link stops working an hour after
                  the archive was built.
                </p>
              </>
            ) : (
              <p className="mt-1 text-[13px] leading-relaxed text-muted">
                {job.status === 'failed'
                  ? 'The archive could not be built. Try again, or ask the operator to check the logs.'
                  : 'This archive was downloaded, deleted or expired. Prepare a new one when you need it.'}
              </p>
            )}
            <div className="mt-3 flex gap-2">
              {job.status === 'ready' ? (
                <Button variant="danger" size="sm" onClick={deleteExport} disabled={exportBusy}>
                  Delete the archive
                </Button>
              ) : null}
              <Button variant="ghost" size="sm" onClick={refreshExport} disabled={exportBusy}>
                Check status
              </Button>
            </div>
          </div>
        ) : null}

        {exportError ? (
          <p role="alert" className="mt-3 text-[13px] leading-snug text-danger">
            {exportError}
          </p>
        ) : null}

        <div className="mt-4">
          <Button variant="secondary" onClick={prepareExport} disabled={exportBusy}>
            {exportBusy ? 'Preparing…' : job ? 'Prepare a new export' : 'Prepare an export'}
          </Button>
        </div>
      </div>

      <div className="mt-8 border-t border-rule pt-6">
        <p className="text-[14px] text-ink">Delete this account</p>
        <p className="mt-1.5 max-w-[52ch] text-[13px] leading-relaxed text-muted">
          Every entry, transaction, task and image is removed with it, immediately and
          without a copy. The audit trail keeps the deletion record but not your content.
        </p>

        <form onSubmit={handleDelete} className="mt-5 flex flex-col gap-6">
          <Input
            label="Password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />

          <label className="flex items-start gap-3 text-[13px] leading-relaxed text-ink">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
              className="mt-1 h-3.5 w-3.5 shrink-0"
            />
            I understand this cannot be undone.
          </label>

          {error ? (
            <p role="alert" className="text-[13px] leading-snug text-danger">
              {error}
            </p>
          ) : null}

          <div>
            <Button type="submit" variant="danger" disabled={busy}>
              {busy ? 'Deleting…' : 'Delete my account'}
            </Button>
          </div>
        </form>
      </div>

      <ReauthDialog
        open={reauthOpen}
        needsCode={user.mfa_state === 'enabled'}
        onClose={() => setReauthOpen(false)}
        onConfirmed={() => {
          setReauthOpen(false)
          void prepareExport()
        }}
      />
    </section>
  )
}
