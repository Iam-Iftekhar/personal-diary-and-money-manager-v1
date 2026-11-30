import { useState } from 'react'
import type { FormEvent } from 'react'

import { accountApi } from '../../api/auth'
import { messageFor } from '../../api/client'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input, Select } from '../../design/Field'

const TIMEZONES = [
  'Asia/Dhaka',
  'Asia/Kolkata',
  'Asia/Karachi',
  'Asia/Dubai',
  'Asia/Singapore',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'America/Chicago',
  'America/Los_Angeles',
  'Australia/Sydney',
  'UTC',
]

export function ProfilePage() {
  const { user, setUser } = useSession()
  const [displayName, setDisplayName] = useState(user?.display_name ?? '')
  const [timezone, setTimezone] = useState(user?.timezone ?? 'Asia/Dhaka')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!user) return null

  const zones = TIMEZONES.includes(user.timezone)
    ? TIMEZONES
    : [user.timezone, ...TIMEZONES]

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await accountApi.update({
        display_name: displayName,
        timezone,
      })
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
      <h2 className="text-[22px] text-ink">Profile</h2>
      <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
        The name the notebook greets you by, and the timezone every date is read in.
      </p>

      <form onSubmit={handleSubmit} className="mt-7 flex flex-col gap-7">
        <Input
          label="Name"
          autoComplete="name"
          required
          value={displayName}
          onChange={(event) => setDisplayName(event.target.value)}
        />

        <div>
          <p className="eyebrow">Email</p>
          <p className="mt-2 border-b border-field-line py-2 text-[15px] text-ink">{user.email}</p>
          <p className="mt-1.5 text-[12px] text-muted">
            Changing the address needs a confirmation round-trip, which no mail transport
            supports yet.
          </p>
        </div>

        <Select
          label="Timezone"
          value={timezone}
          onChange={(event) => setTimezone(event.target.value)}
          options={zones.map((zone) => ({ value: zone, label: zone.replace('_', ' ') }))}
          hint="Dates, “today” and reminders follow this."
        />

        {error ? (
          <p role="alert" className="text-[13px] leading-snug text-danger">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p role="status" className="text-[13px] text-sage-text">
            {notice}
          </p>
        ) : null}

        <div>
          <Button type="submit" disabled={busy}>
            {busy ? 'Saving…' : 'Save changes'}
          </Button>
        </div>
      </form>
    </section>
  )
}
