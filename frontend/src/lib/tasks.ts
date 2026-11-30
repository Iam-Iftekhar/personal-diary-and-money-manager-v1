/** Task times: instants in, account-local words out. */
import type { Task } from '../api/tasks'

function dayFmt(timeZone: string): Intl.DateTimeFormat {
  return new Intl.DateTimeFormat('en-CA', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    timeZone,
  })
}

function shortDayFmt(timeZone: string): Intl.DateTimeFormat {
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    timeZone,
  })
}

function clockFmt(timeZone: string): Intl.DateTimeFormat {
  return new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone,
  })
}

function dayIn(instant: Date, timeZone: string): string {
  return dayFmt(timeZone).format(instant)
}

function nextDay(day: string): string {
  const parts = day.split('-').map(Number)
  const year = parts[0]!
  const month = parts[1]!
  const date = parts[2]!
  const next = new Date(Date.UTC(year, month - 1, date + 1))
  return next.toISOString().slice(0, 10)
}

/** "today 17:00", "tomorrow 09:00", "3 Dec, 09:00" — in the account's zone. */
export function whenLabel(iso: string | null, timeZone: string): string {
  if (!iso) return ''
  const instant = new Date(iso)
  if (Number.isNaN(instant.getTime())) return ''
  const day = dayIn(instant, timeZone)
  const today = dayIn(new Date(), timeZone)
  const time = clockFmt(timeZone).format(instant)
  if (day === today) return `today ${time}`
  if (day === nextDay(today)) return `tomorrow ${time}`
  return `${shortDayFmt(timeZone).format(instant)}, ${time}`
}

type WallClock = {
  year: number
  month: number
  day: number
  hour: number
  minute: number
  second: number
}

/** The wall clock a zone was showing at an instant. */
function wallClock(instant: Date, timeZone: string): WallClock {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).formatToParts(instant)
  const read = (type: string) =>
    Number(parts.find((part) => part.type === type)?.value ?? '0')
  return {
    year: read('year'),
    month: read('month'),
    day: read('day'),
    hour: read('hour'),
    minute: read('minute'),
    second: read('second'),
  }
}

/** How far ahead of UTC a zone is at an instant, in milliseconds. */
function offsetAt(instant: Date, timeZone: string): number {
  const { year, month, day, hour, minute, second } = wallClock(instant, timeZone)
  const whole = Math.floor(instant.getTime() / 1000) * 1000
  return Date.UTC(year, month - 1, day, hour, minute, second) - whole
}

/**
 * A `datetime-local` value for an instant, read in the account's zone.
 *
 * The editor labels its times with the account's timezone, so it must not use
 * the browser's: on a laptop set to another zone the field would otherwise show
 * a different wall clock from the row beside it.
 */
export function toLocalInput(iso: string | null, timeZone: string): string {
  if (!iso) return ''
  const instant = new Date(iso)
  if (Number.isNaN(instant.getTime())) return ''
  const { year, month, day, hour, minute } = wallClock(instant, timeZone)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${year}-${pad(month)}-${pad(day)}T${pad(hour)}:${pad(minute)}`
}

/** The instant a wall-clock field names in the account's zone. */
export function toInstant(value: string, timeZone: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value)
  if (!match) return null
  const wall = Date.UTC(
    Number(match[1]),
    Number(match[2]) - 1,
    Number(match[3]),
    Number(match[4]),
    Number(match[5]),
  )
  if (Number.isNaN(wall)) return null
  // Two passes: the offset at the guessed instant can differ across a DST edge.
  const guess = wall - offsetAt(new Date(wall), timeZone)
  const instant = wall - offsetAt(new Date(guess), timeZone)
  return new Date(instant).toISOString()
}

export function dueText(task: Task, timeZone: string): string {
  if (!task.due_at) return ''
  const when = whenLabel(task.due_at, timeZone)
  return task.overdue ? `${when} · late` : when
}