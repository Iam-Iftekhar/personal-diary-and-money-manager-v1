import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { messageFor } from '../../api/client'
import { todayIn } from '../../api/diary'
import {
  financeApi,
  type Account,
  type Bill,
  type Budget,
  type Overview,
  type Transaction,
} from '../../api/finance'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { cn } from '../../lib/cn'
import { formatMoney, monthLabel, shiftMonth, toMinor } from '../../lib/money'
import { BillPayDialog } from './BillPayDialog'
import { BudgetBar } from './BudgetBar'
import { FinanceNav } from './FinanceNav'

function Figure({
  label,
  value,
  note,
  tone,
}: {
  label: string
  value: string
  note?: string
  tone?: string
}) {
  return (
    <div>
      <dt className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">{label}</dt>
      <dd
        className={cn(
          'mt-2 font-mono text-[21px] leading-none tabular-nums md:text-[24px]',
          tone ?? 'text-ink',
        )}
      >
        {value}
      </dd>
      {note ? <p className="mt-2 text-[11px] leading-snug text-muted">{note}</p> : null}
    </div>
  )
}

export function FinanceOverviewPage() {
  const { user } = useSession()
  const currency = user?.currency ?? 'BDT'
  const [month, setMonth] = useState(() => todayIn(user?.timezone ?? 'Asia/Dhaka').slice(0, 7))
  const [overview, setOverview] = useState<Overview | null>(null)
  const [budgets, setBudgets] = useState<Budget[]>([])
  const [bills, setBills] = useState<Bill[]>([])
  const [recent, setRecent] = useState<Transaction[]>([])
  const [accounts, setAccounts] = useState<Account[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [paying, setPaying] = useState<Bill | null>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    Promise.all([
      financeApi.overview(month),
      financeApi.budgets(month),
      financeApi.bills({ upcoming_days: 45 }),
      financeApi.transactions({ limit: 8 }),
      financeApi.accounts(),
    ])
      .then(([figures, budgetList, billList, ledger, accountList]) => {
        if (!alive) return
        setOverview(figures)
        setBudgets(budgetList)
        setBills(billList)
        setRecent(ledger.items)
        setAccounts(accountList)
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
  }, [month, reload])

  const refresh = useCallback(() => setReload((value) => value + 1), [])

  const money = (value: string) => formatMoney(toMinor(value), currency)
  const unpaid = bills.filter((bill) => !bill.is_paid)

  return (
    <div className="mx-auto w-full max-w-[1120px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <FinanceNav />

      <header className="mt-7 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="eyebrow">Money</p>
          <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
            What the month holds.
          </h1>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="Previous month"
            onClick={() => setMonth((value) => shiftMonth(value, -1))}
            className="flex h-8 w-8 items-center justify-center text-muted hover:text-ink"
          >
            <ChevronLeft size={16} strokeWidth={1.5} aria-hidden="true" />
          </button>
          <span className="min-w-[132px] text-center font-mono text-[11px] uppercase tracking-[0.12em] text-ink">
            {monthLabel(month)}
          </span>
          <button
            type="button"
            aria-label="Next month"
            onClick={() => setMonth((value) => shiftMonth(value, 1))}
            className="flex h-8 w-8 items-center justify-center text-muted hover:text-ink"
          >
            <ChevronRight size={16} strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>
      </header>

      {error ? (
        <p role="alert" className="mt-5 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      {loading && !overview ? (
        <div aria-busy="true" className="mt-8 min-h-[240px]" />
      ) : overview ? (
        <>
          <dl className="mt-8 grid grid-cols-2 gap-x-8 gap-y-7 border-b border-rule pb-7 sm:grid-cols-4">
            <Figure
              label="Came in"
              value={money(overview.current.income)}
              note={`${money(overview.previous.income)} last month`}
              tone="text-teal"
            />
            <Figure
              label="Went out"
              value={money(overview.current.expense)}
              note={`${money(overview.previous.expense)} last month`}
            />
            <Figure
              label="Kept"
              value={money(overview.current.savings)}
              note={toMinor(overview.current.savings) < 0 ? 'Spent more than came in' : 'Income less spending'}
              tone={toMinor(overview.current.savings) < 0 ? 'text-danger' : 'text-ink'}
            />
            <Figure
              label="Net worth"
              value={money(overview.balance)}
              note={
                toMinor(overview.available_credit) > 0
                  ? `${money(overview.available_credit)} credit available`
                  : 'Across every account'
              }
            />
          </dl>

          <div className="grid gap-10 pt-9 lg:grid-cols-[1.3fr_1fr] lg:gap-14">
            <section aria-labelledby="budgets">
              <div className="flex items-baseline justify-between gap-4">
                <h2 id="budgets" className="text-[20px] text-ink">
                  Budgets
                </h2>
                <Link
                  to="/finance/plan"
                  className="text-[12px] text-muted underline underline-offset-4 hover:text-ink"
                >
                  Set one
                </Link>
              </div>
              {budgets.length === 0 ? (
                <p className="mt-3 border-t border-rule pt-4 text-[13px] leading-relaxed text-muted">
                  No budget for {monthLabel(month)}. A monthly limit per category turns the
                  spending above into a line you can watch.
                </p>
              ) : (
                <ul className="mt-3 border-t border-rule">
                  {budgets.map((budget) => (
                    <li key={budget.id} className="border-b border-rule py-3.5">
                      <div className="flex items-baseline justify-between gap-4">
                        <p className="text-[14px] text-ink">
                          {budget.category_name ?? 'Everything'}
                        </p>
                        <p className="font-mono text-[12px] tabular-nums text-muted">
                          {money(budget.spent)}{' '}
                          <span className="text-muted/60">of {money(budget.amount_limit)}</span>
                        </p>
                      </div>
                      <BudgetBar budget={budget} />
                      <p
                        className={cn(
                          'mt-1.5 font-mono text-[10px] uppercase tracking-[0.1em]',
                          budget.state === 'over'
                            ? 'text-danger'
                            : budget.state === 'near'
                              ? 'text-ochre-text'
                              : 'text-muted',
                        )}
                      >
                        {budget.state === 'over'
                          ? `${formatMoney(Math.abs(toMinor(budget.remaining)), currency)} over`
                          : `${money(budget.remaining)} left`}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
              {toMinor(overview.unbudgeted_spend) > 0 ? (
                <p className="mt-3 text-[12px] text-muted">
                  {money(overview.unbudgeted_spend)} of this month&rsquo;s spending has no budget.
                </p>
              ) : null}
            </section>

            <section aria-labelledby="bills">
              <div className="flex items-baseline justify-between gap-4">
                <h2 id="bills" className="text-[20px] text-ink">
                  Bills
                </h2>
                <Link
                  to="/finance/plan"
                  className="text-[12px] text-muted underline underline-offset-4 hover:text-ink"
                >
                  Add
                </Link>
              </div>
              {unpaid.length === 0 ? (
                <p className="mt-3 border-t border-rule pt-4 text-[13px] leading-relaxed text-muted">
                  Nothing due in the next six weeks.
                </p>
              ) : (
                <ul className="mt-3 border-t border-rule">
                  {unpaid.map((bill) => (
                    <li
                      key={bill.id}
                      className="flex items-baseline justify-between gap-3 border-b border-rule py-3"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-[14px] text-ink">{bill.name}</p>
                        <p
                          className={cn(
                            'mt-0.5 font-mono text-[10px] uppercase tracking-[0.1em]',
                            bill.overdue ? 'text-danger' : 'text-muted',
                          )}
                        >
                          {bill.overdue
                            ? `${Math.abs(bill.due_in_days)} days late`
                            : bill.due_in_days === 0
                              ? 'today'
                              : `in ${bill.due_in_days} days`}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-baseline gap-3">
                        <span className="font-mono text-[13px] tabular-nums text-ink">
                          {money(bill.amount)}
                        </span>
                        <Button size="sm" variant="secondary" onClick={() => setPaying(bill)}>
                          Pay
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <section aria-labelledby="recent" className="pt-10">
            <div className="flex items-baseline justify-between gap-4">
              <h2 id="recent" className="text-[20px] text-ink">
                Recent
              </h2>
              <Link
                to="/finance/ledger"
                className="text-[12px] text-muted underline underline-offset-4 hover:text-ink"
              >
                The whole ledger
              </Link>
            </div>
            {recent.length === 0 ? (
              <p className="mt-3 border-t border-rule pt-4 text-[13px] leading-relaxed text-muted">
                Nothing recorded yet. The ledger is where money enters the notebook.
              </p>
            ) : (
              <ul className="mt-3 border-t border-rule">
                {recent.map((row) => (
                  <li
                    key={row.id}
                    className="flex items-baseline justify-between gap-4 border-b border-rule py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-[13.5px] text-ink">{row.description}</p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        {row.category_name} · {row.account_name}
                      </p>
                    </div>
                    <span
                      className={cn(
                        'shrink-0 font-mono text-[13px] tabular-nums',
                        row.kind === 'income' ? 'text-teal' : 'text-ink',
                      )}
                    >
                      {row.kind === 'income' ? '+' : '−'}
                      {money(row.amount)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {accounts.length === 0 ? (
            <p className="mt-8 text-[13px] text-muted">
              <Link to="/finance/accounts" className="underline underline-offset-4">
                Add an account
              </Link>{' '}
              to start keeping money here.
            </p>
          ) : null}
        </>
      ) : null}

      <BillPayDialog
        bill={paying}
        accounts={accounts}
        currency={currency}
        onClose={() => setPaying(null)}
        onPaid={() => {
          setPaying(null)
          refresh()
        }}
      />
    </div>
  )
}
