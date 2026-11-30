import { ChevronLeft, ChevronRight, Plus, RotateCcw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { messageFor } from '../../api/client'
import { todayIn } from '../../api/diary'
import {
  FREQUENCIES,
  financeApi,
  type Account,
  type Bill,
  type Category,
  type Budget,
  type Frequency,
  type RecurringRule,
  type TxKind,
} from '../../api/finance'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input, Select } from '../../design/Field'
import { cn } from '../../lib/cn'
import {
  dayLabel,
  formatMoney,
  monthLabel,
  monthStart,
  parseMinor,
  shiftMonth,
  toMinor,
  toWire,
} from '../../lib/money'
import { BillPayDialog } from './BillPayDialog'
import { BudgetBar } from './BudgetBar'
import { FinanceNav } from './FinanceNav'

type Panel = 'budget' | 'bill' | 'rule' | null

const errorText: Record<string, string> = {
  account_in_use: 'That account has entries. Archive it instead, so the history stays whole.',
  category_in_use: 'That category has entries. Archive it instead.',
  budget_exists: 'A budget already exists for that category this month.',
  account_archived: 'The rule\u2019s account is archived. Restore it or point the rule elsewhere.',
}

function reasonFor(raw: string): string {
  return errorText[raw] ?? raw
}

export function PlanPage() {
  const { user } = useSession()
  const currency = user?.currency ?? 'BDT'
  const today = todayIn(user?.timezone ?? 'Asia/Dhaka')

  const [month, setMonth] = useState(today.slice(0, 7))
  const [budgets, setBudgets] = useState<Budget[]>([])
  const [bills, setBills] = useState<Bill[]>([])
  const [rules, setRules] = useState<RecurringRule[]>([])
  const [accounts, setAccounts] = useState<Account[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [panel, setPanel] = useState<Panel>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [paying, setPaying] = useState<Bill | null>(null)
  const [reload, setReload] = useState(0)

  const [limit, setLimit] = useState('')
  const [budgetCategory, setBudgetCategory] = useState('')

  const [billName, setBillName] = useState('')
  const [billAmount, setBillAmount] = useState('')
  const [billDue, setBillDue] = useState(today)
  const [billCategory, setBillCategory] = useState('')

  const [ruleKind, setRuleKind] = useState<TxKind>('expense')
  const [ruleDescription, setRuleDescription] = useState('')
  const [ruleAmount, setRuleAmount] = useState('')
  const [ruleFrequency, setRuleFrequency] = useState<Frequency>('monthly')
  const [ruleStart, setRuleStart] = useState(today)
  const [ruleAccount, setRuleAccount] = useState('')
  const [ruleCategory, setRuleCategory] = useState('')

  useEffect(() => {
    let alive = true
    setError(null)
    Promise.all([
      financeApi.budgets(month),
      financeApi.bills({ upcoming_days: 120 }),
      financeApi.recurring(),
      financeApi.accounts(),
      financeApi.categories(),
    ])
      .then(([budgetList, billList, ruleList, accountList, categoryList]) => {
        if (!alive) return
        setBudgets(budgetList)
        setBills(billList)
        setRules(ruleList)
        setAccounts(accountList)
        setCategories(categoryList)
        setRuleAccount((current) => current || accountList.find((row) => !row.is_archived)?.id || '')
      })
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
    return () => {
      alive = false
    }
  }, [month, reload])

  const refresh = useCallback(() => setReload((value) => value + 1), [])
  const expenseCategories = categories.filter((row) => row.kind === 'expense' && !row.is_archived)
  const ruleCategories = categories.filter((row) => row.kind === ruleKind && !row.is_archived)
  const openAccounts = accounts.filter((row) => !row.is_archived)
  const unpaid = bills.filter((bill) => !bill.is_paid)
  const money = (value: string) => formatMoney(toMinor(value), currency)

  async function addBudget() {
    setError(null)
    const minor = parseMinor(limit)
    if (minor === null || minor <= 0) {
      setError('Write a monthly limit like 12000.00.')
      return
    }
    try {
      await financeApi.createBudget({
        period_month: monthStart(month),
        category_id: budgetCategory || null,
        amount_limit: toWire(minor),
      })
      setLimit('')
      setBudgetCategory('')
      setPanel(null)
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function addBill() {
    setError(null)
    const minor = parseMinor(billAmount)
    if (!billName.trim() || minor === null || minor <= 0) {
      setError('A bill needs a name and an amount.')
      return
    }
    try {
      await financeApi.createBill({
        name: billName.trim(),
        amount: toWire(minor),
        due_on: billDue,
        category_id: billCategory || null,
      })
      setBillName('')
      setBillAmount('')
      setPanel(null)
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function addRule() {
    setError(null)
    const minor = parseMinor(ruleAmount)
    if (!ruleDescription.trim() || minor === null || minor <= 0) {
      setError('A schedule needs a description and an amount.')
      return
    }
    if (!ruleAccount || !ruleCategory) {
      setError('Choose the account and the category the schedule writes to.')
      return
    }
    try {
      await financeApi.createRecurring({
        kind: ruleKind,
        frequency: ruleFrequency,
        starts_on: ruleStart,
        account_id: ruleAccount,
        category_id: ruleCategory,
        amount: toWire(minor),
        description: ruleDescription.trim(),
      })
      setRuleDescription('')
      setRuleAmount('')
      setPanel(null)
      setNotice('Scheduled. It writes itself on the due date, once per date.')
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function toggleRule(rule: RecurringRule) {
    try {
      await financeApi.updateRecurring(rule.id, { is_active: !rule.is_active })
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function drop(kind: 'budget' | 'bill' | 'rule', id: string) {
    try {
      if (kind === 'budget') await financeApi.removeBudget(id)
      if (kind === 'bill') await financeApi.removeBill(id)
      if (kind === 'rule') await financeApi.removeRecurring(id)
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  return (
    <div className="mx-auto w-full max-w-[1120px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <FinanceNav />

      <header className="mt-7 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="eyebrow">Plan</p>
          <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
            Limits, bills and repeats.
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
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p role="status" className="mt-4 text-[13px] text-teal">
          {notice}
        </p>
      ) : null}

      <div className="grid gap-12 pt-8 lg:grid-cols-2 lg:gap-14">
        <section aria-labelledby="budgets">
          <div className="flex items-center justify-between gap-4 border-b border-rule pb-3">
            <h2 id="budgets" className="text-[20px] text-ink">
              Budgets
            </h2>
            <Button
              size="sm"
              variant="ghost"
              icon={<Plus size={13} strokeWidth={1.5} />}
              onClick={() => setPanel(panel === 'budget' ? null : 'budget')}
            >
              Add
            </Button>
          </div>

          {panel === 'budget' ? (
            <div className="mt-4 grid gap-4 border border-rule bg-surface/40 p-4 sm:grid-cols-2">
              <Select
                label="Category"
                value={budgetCategory}
                onChange={(event) => setBudgetCategory(event.target.value)}
                options={[
                  { value: '', label: 'All spending' },
                  ...expenseCategories.map((row) => ({ value: row.id, label: row.name })),
                ]}
              />
              <Input
                label={`Limit for ${monthLabel(month)}`}
                inputMode="decimal"
                placeholder="0.00"
                value={limit}
                onChange={(event) => setLimit(event.target.value)}
                className="font-mono tabular-nums"
              />
              <div className="sm:col-span-2">
                <Button size="sm" onClick={() => void addBudget()}>
                  Set budget
                </Button>
              </div>
            </div>
          ) : null}

          {budgets.length === 0 ? (
            <p className="mt-4 text-[13px] leading-relaxed text-muted">
              No budget for {monthLabel(month)}. Set one per category — or one for everything —
              and the overview will show how much of it is gone.
            </p>
          ) : (
            <ul className="mt-4">
              {budgets.map((budget) => (
                <li key={budget.id} className="border-b border-rule py-3">
                  <div className="flex items-baseline justify-between gap-4">
                    <p className="text-[14px] text-ink">{budget.category_name ?? 'Everything'}</p>
                    <div className="flex items-baseline gap-3">
                      <span className="font-mono text-[12px] tabular-nums text-muted">
                        {money(budget.spent)} of {money(budget.amount_limit)}
                      </span>
                      <button
                        type="button"
                        aria-label={`Remove budget for ${budget.category_name ?? 'everything'}`}
                        onClick={() => void drop('budget', budget.id)}
                        className="text-[11px] text-muted hover:text-danger"
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                  <BudgetBar budget={budget} />
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="bills">
          <div className="flex items-center justify-between gap-4 border-b border-rule pb-3">
            <h2 id="bills" className="text-[20px] text-ink">
              Bills
            </h2>
            <Button
              size="sm"
              variant="ghost"
              icon={<Plus size={13} strokeWidth={1.5} />}
              onClick={() => setPanel(panel === 'bill' ? null : 'bill')}
            >
              Add
            </Button>
          </div>

          {panel === 'bill' ? (
            <div className="mt-4 grid gap-4 border border-rule bg-surface/40 p-4 sm:grid-cols-2">
              <Input
                label="Name"
                value={billName}
                onChange={(event) => setBillName(event.target.value)}
                placeholder="Electricity"
              />
              <Input
                label="Amount"
                inputMode="decimal"
                placeholder="0.00"
                value={billAmount}
                onChange={(event) => setBillAmount(event.target.value)}
                className="font-mono tabular-nums"
              />
              <Input
                label="Due"
                type="date"
                value={billDue}
                onChange={(event) => setBillDue(event.target.value)}
              />
              <Select
                label="Category"
                value={billCategory}
                onChange={(event) => setBillCategory(event.target.value)}
                options={[
                  { value: '', label: 'Choose when paying' },
                  ...expenseCategories.map((row) => ({ value: row.id, label: row.name })),
                ]}
              />
              <div className="sm:col-span-2">
                <Button size="sm" onClick={() => void addBill()}>
                  Add bill
                </Button>
              </div>
            </div>
          ) : null}

          {unpaid.length === 0 ? (
            <p className="mt-4 text-[13px] leading-relaxed text-muted">
              Nothing outstanding. A bill here is a date and an amount; paying it writes the
              expense.
            </p>
          ) : (
            <ul className="mt-4">
              {unpaid.map((bill) => (
                <li
                  key={bill.id}
                  className="flex flex-wrap items-baseline justify-between gap-3 border-b border-rule py-3"
                >
                  <div className="min-w-0">
                    <p className="text-[14px] text-ink">{bill.name}</p>
                    <p
                      className={cn(
                        'mt-0.5 font-mono text-[10px] uppercase tracking-[0.1em]',
                        bill.overdue ? 'text-danger' : 'text-muted',
                      )}
                    >
                      {dayLabel(bill.due_on)}
                      {bill.overdue
                        ? ` · ${Math.abs(bill.due_in_days)} days late`
                        : bill.due_in_days === 0
                          ? ' · today'
                          : ` · in ${bill.due_in_days} days`}
                    </p>
                  </div>
                  <div className="flex items-baseline gap-3">
                    <span className="font-mono text-[13px] tabular-nums text-ink">
                      {money(bill.amount)}
                    </span>
                    <Button size="sm" variant="secondary" onClick={() => setPaying(bill)}>
                      Pay
                    </Button>
                    <button
                      type="button"
                      aria-label={`Remove ${bill.name}`}
                      onClick={() => void drop('bill', bill.id)}
                      className="text-[11px] text-muted hover:text-danger"
                    >
                      Remove
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section aria-labelledby="rules" className="pt-12">
        <div className="flex items-center justify-between gap-4 border-b border-rule pb-3">
          <div>
            <h2 id="rules" className="text-[20px] text-ink">
              Repeating
            </h2>
            <p className="mt-1 text-[12px] text-muted">
              Rent, a subscription, a salary. Each due date writes one transaction, even if the
              tick runs twice.
            </p>
          </div>
          <Button
            size="sm"
            variant="ghost"
            icon={<Plus size={13} strokeWidth={1.5} />}
            onClick={() => setPanel(panel === 'rule' ? null : 'rule')}
          >
            Add
          </Button>
        </div>

        {panel === 'rule' ? (
          <div className="mt-4 grid gap-4 border border-rule bg-surface/40 p-4 sm:grid-cols-2 lg:grid-cols-4">
            <Select
              label="Kind"
              value={ruleKind}
              onChange={(event) => {
                setRuleKind(event.target.value as TxKind)
                setRuleCategory('')
              }}
              options={[
                { value: 'expense', label: 'Spending' },
                { value: 'income', label: 'Income' },
              ]}
            />
            <Input
              label="Description"
              value={ruleDescription}
              onChange={(event) => setRuleDescription(event.target.value)}
              placeholder="Rent"
            />
            <Input
              label="Amount"
              inputMode="decimal"
              placeholder="0.00"
              value={ruleAmount}
              onChange={(event) => setRuleAmount(event.target.value)}
              className="font-mono tabular-nums"
            />
            <Select
              label="How often"
              value={ruleFrequency}
              onChange={(event) => setRuleFrequency(event.target.value as Frequency)}
              options={FREQUENCIES}
            />
            <Input
              label="First on"
              type="date"
              value={ruleStart}
              onChange={(event) => setRuleStart(event.target.value)}
            />
            <Select
              label="Account"
              value={ruleAccount}
              onChange={(event) => setRuleAccount(event.target.value)}
              options={openAccounts.map((row) => ({ value: row.id, label: row.name }))}
            />
            <Select
              label="Category"
              value={ruleCategory}
              onChange={(event) => setRuleCategory(event.target.value)}
              options={[
                { value: '', label: 'Choose a category' },
                ...ruleCategories.map((row) => ({ value: row.id, label: row.name })),
              ]}
            />
            <div className="flex items-end">
              <Button size="sm" onClick={() => void addRule()}>
                Schedule
              </Button>
            </div>
          </div>
        ) : null}

        {rules.length === 0 ? (
          <p className="mt-4 text-[13px] leading-relaxed text-muted">
            Nothing repeats yet.
          </p>
        ) : (
          <ul className="mt-4">
            {rules.map((rule) => (
              <li key={rule.id} className="border-b border-rule py-3.5">
                <div className="flex flex-wrap items-baseline justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[14px] text-ink">
                      {rule.description}{' '}
                      <span className="text-[12px] text-muted">
                        · {rule.category_name} · {rule.account_name}
                      </span>
                    </p>
                    <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                      {rule.frequency}
                      {rule.interval_count > 1 ? ` ×${rule.interval_count}` : ''} ·{' '}
                      {rule.next_due_on ? `next ${dayLabel(rule.next_due_on)}` : 'paused'}
                      {rule.generated_late > 0
                        ? ` · ${rule.generated_late} caught up late`
                        : ''}
                    </p>
                  </div>
                  <div className="flex items-baseline gap-3">
                    <span
                      className={cn(
                        'font-mono text-[13px] tabular-nums',
                        rule.kind === 'income' ? 'text-teal' : 'text-ink',
                      )}
                    >
                      {rule.kind === 'income' ? '+' : '−'}
                      {money(rule.amount)}
                    </span>
                    <button
                      type="button"
                      onClick={() => void toggleRule(rule)}
                      className="inline-flex items-center gap-1.5 text-[11px] text-muted hover:text-ink"
                    >
                      <RotateCcw size={12} strokeWidth={1.5} aria-hidden="true" />
                      {rule.is_active ? 'Pause' : 'Resume'}
                    </button>
                    <button
                      type="button"
                      aria-label={`Remove ${rule.description}`}
                      onClick={() => void drop('rule', rule.id)}
                      className="text-[11px] text-muted hover:text-danger"
                    >
                      Remove
                    </button>
                  </div>
                </div>
                {rule.last_error ? (
                  <p className="mt-2 border-l-2 border-ochre pl-3 text-[12px] leading-relaxed text-ochre-text">
                    Not writing: {reasonFor(rule.last_error)}. Nothing was generated until this is
                    fixed.
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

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
