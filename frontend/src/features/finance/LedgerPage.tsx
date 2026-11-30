import { ChevronLeft, ChevronRight, Download, Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import { messageFor } from '../../api/client'
import { todayIn } from '../../api/diary'
import {
  PAYMENT_METHODS,
  financeApi,
  type Account,
  type Category,
  type PaymentMethod,
  type Transfer,
  type Transaction,
  type TxKind,
} from '../../api/finance'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input, Select } from '../../design/Field'
import { Dialog } from '../../design/Sheet'
import { cn } from '../../lib/cn'
import {
  dayLabel,
  formatMoney,
  monthLabel,
  parseMinor,
  shiftMonth,
  toMinor,
  toWire,
} from '../../lib/money'
import { FinanceNav } from './FinanceNav'

type View = TxKind | 'transfer'
const PAGE = 40

function lastDay(month: string): string {
  const [year, mon] = month.split('-').map(Number)
  const total = new Date(Date.UTC(year ?? 0, mon ?? 1, 0)).getUTCDate()
  return `${month}-${String(total).padStart(2, '0')}`
}

export function LedgerPage() {
  const { user } = useSession()
  const currency = user?.currency ?? 'BDT'
  const today = todayIn(user?.timezone ?? 'Asia/Dhaka')

  const [view, setView] = useState<View>('expense')
  const [month, setMonth] = useState(today.slice(0, 7))
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [rows, setRows] = useState<Transaction[]>([])
  const [transfers, setTransfers] = useState<Transfer[]>([])
  const [next, setNext] = useState<string | null>(null)
  const [accounts, setAccounts] = useState<Account[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [removing, setRemoving] = useState<Transaction | Transfer | null>(null)
  const [reload, setReload] = useState(0)

  const [amount, setAmount] = useState('')
  const [description, setDescription] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [toAccountId, setToAccountId] = useState('')
  const [day, setDay] = useState(today)
  const [method, setMethod] = useState('')

  const from = `${month}-01`
  const to = lastDay(month)

  useEffect(() => {
    const timeout = window.setTimeout(() => setQuery(search.trim()), 280)
    return () => window.clearTimeout(timeout)
  }, [search])

  useEffect(() => {
    let alive = true
    Promise.all([financeApi.accounts(), financeApi.categories()])
      .then(([accountList, categoryList]) => {
        if (!alive) return
        setAccounts(accountList)
        setCategories(categoryList)
        setAccountId((current) => current || accountList.find((row) => !row.is_archived)?.id || '')
        setToAccountId((current) => current || accountList.find((row) => !row.is_archived)?.id || '')
      })
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
    return () => {
      alive = false
    }
  }, [])

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    const load =
      view === 'transfer'
        ? financeApi.transfers(60).then((list) => {
            if (alive) setTransfers(list)
          })
        : financeApi
            .transactions({ kind: view, from, to, q: query || undefined, limit: PAGE })
            .then((page) => {
              if (!alive) return
              setRows(page.items)
              setNext(page.next_cursor)
            })
    load
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [from, query, reload, to, view])

  const choices = useMemo(
    () => categories.filter((row) => row.kind === view && !row.is_archived),
    [categories, view],
  )
  const openAccounts = accounts.filter((row) => !row.is_archived)

  useEffect(() => {
    setCategoryId('')
  }, [view])

  const refresh = useCallback(() => setReload((value) => value + 1), [])

  async function record() {
    setNotice(null)
    setError(null)
    const minor = parseMinor(amount)
    if (minor === null || minor <= 0) {
      setError('Write an amount like 1250.50.')
      return
    }
    if (!accountId) {
      setError('Choose an account.')
      return
    }
    try {
      if (view === 'transfer') {
        if (!toAccountId || toAccountId === accountId) {
          setError('A transfer needs two different accounts.')
          return
        }
        await financeApi.createTransfer({
          from_account_id: accountId,
          to_account_id: toAccountId,
          amount: toWire(minor),
          occurred_on: day,
          note: description.trim() || null,
        })
        setNotice('Moved between accounts. No income or expense was touched.')
      } else {
        if (!categoryId) {
          setError('Choose a category.')
          return
        }
        await financeApi.createTransaction({
          account_id: accountId,
          category_id: categoryId,
          kind: view,
          amount: toWire(minor),
          occurred_on: day,
          description: description.trim() || (view === 'income' ? 'Income' : 'Expense'),
          payment_method: method ? (method as PaymentMethod) : null,
        })
        setNotice('Recorded.')
      }
      setAmount('')
      setDescription('')
      setMethod('')
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function remove() {
    if (!removing) return
    try {
      if (view === 'transfer') {
        await financeApi.removeTransfer(removing.id)
      } else {
        await financeApi.removeTransaction(removing.id)
      }
      setRemoving(null)
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
      setRemoving(null)
    }
  }

  async function more() {
    if (!next || view === 'transfer') return
    try {
      const page = await financeApi.transactions({
        kind: view,
        from,
        to,
        q: query || undefined,
        limit: PAGE,
        cursor: next,
      })
      setRows((current) => [...current, ...page.items])
      setNext(page.next_cursor)
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  const total = rows.reduce(
    (sum, row) => sum + (row.kind === 'income' ? toMinor(row.amount) : -toMinor(row.amount)),
    0,
  )

  return (
    <div className="mx-auto w-full max-w-[1120px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <FinanceNav />

      <header className="mt-7 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="eyebrow">Ledger</p>
          <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
            Every movement.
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

      <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex border border-rule" role="group" aria-label="Ledger">
          {(['expense', 'income', 'transfer'] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={view === value}
              onClick={() => setView(value)}
              className={cn(
                'px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.12em] transition-colors',
                view === value ? 'bg-ink text-paper' : 'text-muted hover:text-ink',
              )}
            >
              {value === 'expense' ? 'Spending' : value === 'income' ? 'Income' : 'Transfers'}
            </button>
          ))}
        </div>

        {view === 'transfer' ? (
          <p className="text-[12px] text-muted">Money moving between your own accounts.</p>
        ) : (
          <div className="flex flex-wrap items-center gap-4">
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search descriptions"
              aria-label="Search the ledger"
              className="w-[190px] border-0 border-b border-field-line bg-transparent py-1.5 text-[13px] text-ink placeholder:text-muted/60 focus:border-ochre focus:outline-none"
            />
            <a
              href={financeApi.exportUrl({ kind: view, from, to })}
              download
              className="inline-flex items-center gap-1.5 text-[12px] text-muted underline underline-offset-4 hover:text-ink"
            >
              <Download size={13} strokeWidth={1.5} aria-hidden="true" />
              CSV
            </a>
          </div>
        )}
      </div>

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

      <section aria-labelledby="record" className="mt-6 border border-rule bg-surface/40 p-4 md:p-5">
        <h2 id="record" className="eyebrow">
          {view === 'transfer' ? 'Move money' : `Record ${view === 'income' ? 'income' : 'spending'}`}
        </h2>
        <div className="mt-3 grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
          <Input
            label="Amount"
            inputMode="decimal"
            placeholder="0.00"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            className="font-mono tabular-nums"
          />
          <Input
            label="Date"
            type="date"
            value={day}
            onChange={(event) => setDay(event.target.value)}
          />
          {view === 'transfer' ? (
            <>
              <Select
                label="From"
                value={accountId}
                onChange={(event) => setAccountId(event.target.value)}
                options={openAccounts.map((row) => ({ value: row.id, label: row.name }))}
              />
              <Select
                label="To"
                value={toAccountId}
                onChange={(event) => setToAccountId(event.target.value)}
                options={[
                  { value: '', label: 'Choose an account' },
                  ...openAccounts.map((row) => ({ value: row.id, label: row.name })),
                ]}
              />
            </>
          ) : (
            <>
              <Select
                label="Category"
                value={categoryId}
                onChange={(event) => setCategoryId(event.target.value)}
                options={[
                  { value: '', label: 'Choose a category' },
                  ...choices.map((row) => ({ value: row.id, label: row.name })),
                ]}
              />
              <Select
                label="Account"
                value={accountId}
                onChange={(event) => setAccountId(event.target.value)}
                options={openAccounts.map((row) => ({ value: row.id, label: row.name }))}
              />
            </>
          )}
          <Input
            label={view === 'transfer' ? 'Note' : 'Description'}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder={view === 'transfer' ? 'To savings' : 'What it was for'}
            className="text-[14px]"
          />
          {view === 'transfer' ? null : (
            <Select
              label="Paid with"
              value={method}
              onChange={(event) => setMethod(event.target.value)}
              options={[{ value: '', label: 'Not recorded' }, ...PAYMENT_METHODS]}
            />
          )}
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Button onClick={() => void record()} icon={<Plus size={14} strokeWidth={1.5} />}>
            Record
          </Button>
          <span className="text-[11px] text-muted">
            Amounts are held to the paisa; the server stores exact decimals.
          </span>
        </div>
      </section>

      <section aria-labelledby="rows" className="mt-8">
        <div className="flex items-baseline justify-between gap-4">
          <h2 id="rows" className="text-[20px] text-ink">
            {monthLabel(month)}
          </h2>
          {view === 'transfer' ? (
            <span className="font-mono text-[11px] text-muted">{transfers.length} moves</span>
          ) : (
            <span
              className={cn(
                'font-mono text-[12px] tabular-nums',
                total < 0 ? 'text-ink' : 'text-teal',
              )}
            >
              {total < 0 ? '−' : '+'}
              {formatMoney(Math.abs(total), currency)} net
            </span>
          )}
        </div>

        {loading ? (
          <div aria-busy="true" className="mt-3 min-h-[120px] border-t border-rule" />
        ) : view === 'transfer' ? (
          transfers.length === 0 ? (
            <p className="mt-3 border-t border-rule pt-4 text-[13px] text-muted">
              No transfers yet.
            </p>
          ) : (
            <ul className="mt-3 border-t border-rule">
              {transfers.map((row) => (
                <li
                  key={row.id}
                  className="flex items-baseline justify-between gap-4 border-b border-rule py-3"
                >
                  <div className="min-w-0">
                    <p className="text-[13.5px] text-ink">
                      {row.from_account_name} → {row.to_account_name}
                    </p>
                    <p className="mt-0.5 text-[11px] text-muted">
                      {dayLabel(row.occurred_on)}
                      {row.note ? ` · ${row.note}` : ''}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-baseline gap-3">
                    <span className="font-mono text-[13px] tabular-nums text-ink">
                      {formatMoney(toMinor(row.amount), currency)}
                    </span>
                    <button
                      type="button"
                      aria-label="Delete transfer"
                      onClick={() => setRemoving(row)}
                      className="text-muted hover:text-danger"
                    >
                      <Trash2 size={13} strokeWidth={1.5} aria-hidden="true" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )
        ) : rows.length === 0 ? (
          <p className="mt-3 border-t border-rule pt-4 text-[13px] text-muted">
            Nothing {view === 'income' ? 'received' : 'spent'} in {monthLabel(month)}.
          </p>
        ) : (
          <>
            <ul className="mt-3 border-t border-rule">
              {rows.map((row) => (
                <li
                  key={row.id}
                  className="flex items-baseline justify-between gap-4 border-b border-rule py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate text-[13.5px] text-ink">{row.description}</p>
                    <p className="mt-0.5 text-[11px] text-muted">
                      {dayLabel(row.occurred_on)} · {row.category_name} · {row.account_name}
                      {row.recurring_rule_id ? ' · scheduled' : ''}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-baseline gap-3">
                    <span
                      className={cn(
                        'font-mono text-[13px] tabular-nums',
                        row.kind === 'income' ? 'text-teal' : 'text-ink',
                      )}
                    >
                      {row.kind === 'income' ? '+' : '−'}
                      {formatMoney(toMinor(row.amount), currency)}
                    </span>
                    <button
                      type="button"
                      aria-label={`Delete ${row.description}`}
                      onClick={() => setRemoving(row)}
                      className="text-muted hover:text-danger"
                    >
                      <Trash2 size={13} strokeWidth={1.5} aria-hidden="true" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
            {next ? (
              <Button variant="secondary" size="sm" className="mt-4" onClick={() => void more()}>
                Older entries
              </Button>
            ) : null}
          </>
        )}
      </section>

      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title="Remove this row?"
        description="The ledger returns to what it was before. Balances follow immediately."
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              Keep it
            </Button>
            <Button variant="danger" onClick={() => void remove()}>
              Remove
            </Button>
          </>
        }
      >
        <p className="text-[13px] text-muted">
          {removing && 'description' in removing
            ? `${removing.description} · ${formatMoney(toMinor(removing.amount), currency)}`
            : removing
              ? `${removing.from_account_name} → ${removing.to_account_name} · ${formatMoney(
                  toMinor(removing.amount),
                  currency,
                )}`
              : null}
        </p>
      </Dialog>

    </div>
  )
}
