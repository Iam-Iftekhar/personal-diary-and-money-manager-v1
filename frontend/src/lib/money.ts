/**
 * Money in the browser is an integer number of minor units (paisa).
 *
 * The wire carries decimal strings; parsing and formatting happen here without
 * ever letting a binary float near an amount, so 0.1 + 0.2 is not a question
 * this interface has to answer.
 */

const SYMBOLS: Record<string, string> = {
  BDT: '৳',
  USD: '$',
  EUR: '€',
  GBP: '£',
  INR: '₹',
}

export function symbolFor(currency: string): string {
  return SYMBOLS[currency] ?? `${currency} `
}

/** "1,250.50" → 125050. Null when the text is not an amount. */
export function parseMinor(input: string): number | null {
  const cleaned = input.replace(/[,\s]/g, '')
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(cleaned)
  if (!match) return null
  const sign = match[1] ? -1 : 1
  const whole = Number(match[2])
  const fraction = Number((match[3] ?? '').padEnd(2, '0'))
  if (!Number.isSafeInteger(whole)) return null
  return sign * (whole * 100 + fraction)
}

/** A wire string ("1250.00") as minor units. */
export function toMinor(value: string): number {
  const parsed = parseMinor(value)
  if (parsed === null) throw new Error(`Not an amount: ${value}`)
  return parsed
}

/** Minor units back to the string the API expects. */
export function toWire(minor: number): string {
  const sign = minor < 0 ? '-' : ''
  const abs = Math.abs(Math.trunc(minor))
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, '0')}`
}

/** Grouped digits with two decimals: "৳1,250.50" (a minus sign, not a hyphen). */
export function formatMoney(minor: number, currency = 'BDT'): string {
  const abs = Math.abs(Math.trunc(minor))
  const grouped = new Intl.NumberFormat('en-GB').format(Math.floor(abs / 100))
  const cents = String(abs % 100).padStart(2, '0')
  const sign = minor < 0 ? '−' : ''
  return `${sign}${symbolFor(currency)}${grouped}.${cents}`
}

/** "2026-11-28" → "28 Nov 2026" without timezone drift. */
export function dayLabel(iso: string): string {
  const [year, month, day] = iso.split('-').map(Number)
  if (!year || !month || !day) return iso
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(year, month - 1, day)))
}

/** "2026-11" → "November 2026". */
export function monthLabel(month: string): string {
  const [year, mon] = month.split('-').map(Number)
  if (!year || !mon) return month
  return new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(
    new Date(Date.UTC(year, mon - 1, 1)),
  )
}

export function monthKey(date: Date): string {
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`
}

export function shiftMonth(month: string, delta: number): string {
  const [year, mon] = month.split('-').map(Number)
  if (!year || !mon) return month
  return monthKey(new Date(Date.UTC(year, mon - 1 + delta, 1)))
}

/** The first day of a month, which is what the budget API stores. */
export function monthStart(month: string): string {
  return `${month}-01`
}
