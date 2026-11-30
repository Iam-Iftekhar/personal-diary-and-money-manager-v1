import { useState } from 'react'

import { accountApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { useTheme } from '../../app/useTheme'
import { cn } from '../../lib/cn'

const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

export function PreferencesPage() {
  const { user, setUser } = useSession()
  const { theme, toggleTheme } = useTheme()
  const [weekStart, setWeekStart] = useState(user?.week_starts_on ?? 0)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!user) return null

  async function saveWeekStart(next: number) {
    setWeekStart(next)
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await accountApi.update({ week_starts_on: next })
      setUser(updated)
      setNotice('Saved.')
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="max-w-[520px]">
      <h2 className="text-[22px] text-ink">Preferences</h2>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
        How the notebook looks, and how its weeks are arranged.
      </p>

      <div className="mt-8 border-t border-rule pt-6">
        <p className="eyebrow">Appearance</p>
        <div className="mt-3 inline-flex border border-field-line">
          <button
            type="button"
            onClick={() => {
              if (theme === 'dark') toggleTheme()
            }}
            aria-pressed={theme === 'light'}
            className={cn(
              'px-4 py-2 text-[13px] transition-colors',
              theme === 'light' ? 'bg-ink text-paper' : 'text-muted hover:text-ink',
            )}
          >
            Paper
          </button>
          <button
            type="button"
            onClick={() => {
              if (theme === 'light') toggleTheme()
            }}
            aria-pressed={theme === 'dark'}
            className={cn(
              'border-l border-field-line px-4 py-2 text-[13px] transition-colors',
              theme === 'dark' ? 'bg-ink text-paper' : 'text-muted hover:text-ink',
            )}
          >
            Ink
          </button>
        </div>
        <p className="mt-2 text-[12px] text-muted">
          Kept on this device; the notebook opens in the last one used.
        </p>
      </div>

      <div className="mt-8 border-t border-rule pt-6">
        <p className="eyebrow">Week starts on</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {WEEKDAYS.map((day, index) => (
            <button
              key={day}
              type="button"
              onClick={() => void saveWeekStart(index)}
              disabled={busy}
              aria-pressed={weekStart === index}
              className={cn(
                'border px-3 py-1.5 text-[13px] transition-colors',
                weekStart === index
                  ? 'border-ink bg-ink text-paper'
                  : 'border-field-line text-muted hover:border-ink hover:text-ink',
              )}
            >
              {day.slice(0, 3)}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-8 border-t border-rule pt-6">
        <p className="eyebrow">Currency</p>
        <p className="mt-2 text-[15px] text-ink">Bangladeshi taka · ৳</p>
        <p className="mt-1.5 text-[12px] text-muted">
          The ledger stores one currency in this version; adding another is a later decision,
          not a preference.
        </p>
      </div>

      {error ? (
        <p role="alert" className="mt-6 text-[13px] leading-snug text-danger">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p role="status" className="mt-6 text-[13px] text-sage-text">
          {notice}
        </p>
      ) : null}
    </section>
  )
}
