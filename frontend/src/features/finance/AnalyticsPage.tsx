import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useState } from 'react'

import { messageFor } from '../../api/client'
import { todayIn } from '../../api/diary'
import {
  financeApi,
  type CategoryTotals,
  type MonthPoint,
  type SavingsPoint,
} from '../../api/finance'
import { useSession } from '../../app/session'
import { cn } from '../../lib/cn'
import {
  dayLabel,
  formatMoney,
  monthLabel,
  shiftMonth,
  toMinor,
} from '../../lib/money'
import { FinanceNav } from './FinanceNav'

function lastDay(month: string): string {
  const [year, mon] = month.split('-').map(Number)
  const total = new Date(Date.UTC(year ?? 0, mon ?? 1, 0)).getUTCDate()
  return `${month}-${String(total).padStart(2, '0')}`
}

export function AnalyticsPage() {
  const { user } = useSession()
  const currency = user?.currency ?? 'BDT'
  const today = todayIn(user?.timezone ?? 'Asia/Dhaka')

  const [year, setYear] = useState(Number(today.slice(0, 4)))
  const [month, setMonth] = useState(today.slice(0, 7))
  const [points, setPoints] = useState<MonthPoint[]>([])
  const [breakdown, setBreakdown] = useState<CategoryTotals | null>(null)
  const [savings, setSavings] = useState<SavingsPoint[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    Promise.all([
      financeApi.monthly(year),
      financeApi.byCategory({ from: `${month}-01`, to: lastDay(month) }),
      financeApi.savings(12),
    ])
      .then(([monthly, categories, cumulative]) => {
        if (!alive) return
        setPoints(monthly.months)
        setBreakdown(categories)
        setSavings(cumulative)
      })
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [month, year])

  const money = (value: string) => formatMoney(toMinor(value), currency)
  const scale = Math.max(
    1,
    ...points.flatMap((point) => [Math.abs(toMinor(point.income)), Math.abs(toMinor(point.expense))]),
  )
  const totals = points.reduce(
    (sum, point) => ({
      income: sum.income + toMinor(point.income),
      expense: sum.expense + toMinor(point.expense),
    }),
    { income: 0, expense: 0 },
  )

  function changeYear(delta: number) {
    const next = year + delta
    setYear(next)
    setMonth(next === Number(today.slice(0, 4)) ? today.slice(0, 7) : `${next}-01`)
  }

  return (
    <div className="mx-auto w-full max-w-[1120px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <FinanceNav />

      <header className="mt-7 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="eyebrow">Analytics</p>
          <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
            The shape of a year.
          </h1>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="Previous year"
            onClick={() => changeYear(-1)}
            className="flex h-8 w-8 items-center justify-center text-muted hover:text-ink"
          >
            <ChevronLeft size={16} strokeWidth={1.5} aria-hidden="true" />
          </button>
          <span className="min-w-[72px] text-center font-mono text-[11px] tracking-[0.12em] text-ink">
            {year}
          </span>
          <button
            type="button"
            aria-label="Next year"
            onClick={() => changeYear(1)}
            className="flex h-8 w-8 items-center justify-center text-muted hover:text-ink"
          >
            <ChevronRight size={16} strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>
      </header>

      {error ? (
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      {loading && points.length === 0 ? (
        <div aria-busy="true" className="mt-8 min-h-[240px]" />
      ) : (
        <>
          <div className="mt-6 flex flex-wrap items-baseline gap-x-10 gap-y-2 border-b border-rule pb-4 font-mono text-[12px] tabular-nums">
            <span className="text-teal">+{formatMoney(totals.income, currency)}</span>
            <span className="text-ink">−{formatMoney(totals.expense, currency)}</span>
            <span
              className={cn(
                totals.income - totals.expense < 0 ? 'text-danger' : 'text-muted',
              )}
            >
              {formatMoney(totals.income - totals.expense, currency)} kept
            </span>
          </div>

          <section aria-labelledby="months" className="pt-7">
            <div className="flex items-baseline justify-between gap-4">
              <h2 id="months" className="text-[20px] text-ink">
                Month by month
              </h2>
              <p className="flex gap-4 font-mono text-[9px] uppercase tracking-[0.12em] text-muted">
                <span className="flex items-center gap-1.5">
                  <span aria-hidden="true" className="h-2 w-2 bg-teal" />
                  in
                </span>
                <span className="flex items-center gap-1.5">
                  <span aria-hidden="true" className="h-2 w-2 bg-ochre" />
                  out
                </span>
              </p>
            </div>

            <div className="mt-4 flex h-[176px] items-end gap-1.5 border-b border-rule pb-px sm:gap-3">
              {points.map((point) => {
                const income = Math.abs(toMinor(point.income))
                const expense = Math.abs(toMinor(point.expense))
                return (
                  <button
                    key={point.month}
                    type="button"
                    onClick={() => setMonth(point.month)}
                    aria-label={`${monthLabel(point.month)}: in ${money(point.income)}, out ${money(
                      point.expense,
                    )}`}
                    aria-pressed={point.month === month}
                    className={cn(
                      'group flex h-full flex-1 flex-col justify-end gap-1 border-b-2 pb-1 transition-colors',
                      point.month === month ? 'border-ink' : 'border-transparent hover:border-rule-strong',
                    )}
                  >
                    <div className="flex h-[132px] w-full items-end justify-center gap-[3px]">
                      <span
                        className="w-2 bg-teal"
                        style={{ height: `${Math.max(1, (income / scale) * 100)}%` }}
                      />
                      <span
                        className="w-2 bg-ochre"
                        style={{ height: `${Math.max(1, (expense / scale) * 100)}%` }}
                      />
                    </div>
                    <span className="font-mono text-[9px] uppercase tracking-[0.04em] text-muted">
                      {point.month.slice(5)}
                    </span>
                  </button>
                )
              })}
            </div>
          </section>

          <div className="grid gap-10 pt-9 lg:grid-cols-[1.2fr_1fr] lg:gap-14">
            <section aria-labelledby="categories">
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <h2 id="categories" className="text-[20px] text-ink">
                  Where {monthLabel(month)} went
                </h2>
                <span className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label="Previous month"
                    onClick={() => {
                      const previous = shiftMonth(month, -1)
                      setMonth(previous)
                      if (Number(previous.slice(0, 4)) !== year) setYear(Number(previous.slice(0, 4)))
                    }}
                    className="flex h-7 w-7 items-center justify-center text-muted hover:text-ink"
                  >
                    <ChevronLeft size={14} strokeWidth={1.5} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    aria-label="Next month"
                    onClick={() => {
                      const next = shiftMonth(month, 1)
                      setMonth(next)
                      if (Number(next.slice(0, 4)) !== year) setYear(Number(next.slice(0, 4)))
                    }}
                    className="flex h-7 w-7 items-center justify-center text-muted hover:text-ink"
                  >
                    <ChevronRight size={14} strokeWidth={1.5} aria-hidden="true" />
                  </button>
                </span>
              </div>

              {breakdown && breakdown.items.length > 0 ? (
                <>
                  <p className="mt-1 font-mono text-[11px] text-muted">
                    {dayLabel(breakdown.from_date)} – {dayLabel(breakdown.to_date)} ·{' '}
                    {money(breakdown.total)}
                  </p>
                  <ul className="mt-3 border-t border-rule">
                    {breakdown.items.map((row) => (
                      <li key={row.category_id} className="border-b border-rule py-3">
                        <div className="flex items-baseline justify-between gap-4">
                          <p className="text-[13.5px] text-ink">{row.name}</p>
                          <p className="font-mono text-[12px] tabular-nums text-muted">
                            {money(row.total)}{' '}
                            <span className="text-muted/70">{Math.round(row.share * 100)}%</span>
                          </p>
                        </div>
                        <div aria-hidden="true" className="mt-1.5 h-[2px] w-full bg-sunk">
                          <div
                            className="h-full bg-ochre"
                            style={{ width: `${Math.round(row.share * 100)}%` }}
                          />
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p className="mt-3 border-t border-rule pt-4 text-[13px] text-muted">
                  Nothing spent in {monthLabel(month)}.
                </p>
              )}
            </section>

            <section aria-labelledby="savings">
              <h2 id="savings" className="text-[20px] text-ink">
                Kept, cumulatively
              </h2>
              <p className="mt-1 text-[12px] text-muted">
                Twelve months, each added to the last. Negative months draw it down.
              </p>
              {savings.length === 0 ? (
                <p className="mt-3 border-t border-rule pt-4 text-[13px] text-muted">
                  No history yet.
                </p>
              ) : (
                <ul className="mt-3 border-t border-rule">
                  {savings.map((point) => (
                    <li
                      key={point.month}
                      className="flex items-baseline justify-between gap-4 border-b border-rule py-2.5"
                    >
                      <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-muted">
                        {monthLabel(point.month)}
                      </span>
                      <span className="flex items-baseline gap-4">
                        <span
                          className={cn(
                            'font-mono text-[12px] tabular-nums',
                            toMinor(point.savings) < 0 ? 'text-danger' : 'text-teal',
                          )}
                        >
                          {money(point.savings)}
                        </span>
                        <span className="w-[104px] text-right font-mono text-[12px] tabular-nums text-ink">
                          {money(point.cumulative)}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  )
}
