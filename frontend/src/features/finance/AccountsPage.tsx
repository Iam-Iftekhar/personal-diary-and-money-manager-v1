import { Plus } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { ApiError, messageFor } from '../../api/client'
import {
  ACCOUNT_KINDS,
  financeApi,
  type Account,
  type AccountKind,
  type Category,
  type TxKind,
} from '../../api/finance'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Input, Select } from '../../design/Field'
import { Dialog } from '../../design/Sheet'
import { cn } from '../../lib/cn'
import { formatMoney, parseMinor, toMinor, toWire } from '../../lib/money'
import { FinanceNav } from './FinanceNav'

const KIND_LABEL: Record<AccountKind, string> = {
  cash: 'Cash',
  bank: 'Bank',
  mobile_wallet: 'Mobile wallet',
  card: 'Credit card',
}

export function AccountsPage() {
  const { user } = useSession()
  const currency = user?.currency ?? 'BDT'

  const [rows, setRows] = useState<Account[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [error, setError] = useState<string | null>(null)
  const [removing, setRemoving] = useState<Account | null>(null)
  const [removingCategory, setRemovingCategory] = useState<Category | null>(null)
  const [reload, setReload] = useState(0)

  const [name, setName] = useState('')
  const [kind, setKind] = useState<AccountKind>('cash')
  const [opening, setOpening] = useState('')
  const [creditLimit, setCreditLimit] = useState('')

  const [categoryName, setCategoryName] = useState('')
  const [categoryKind, setCategoryKind] = useState<TxKind>('expense')

  useEffect(() => {
    let alive = true
    setError(null)
    Promise.all([financeApi.accounts(), financeApi.categories()])
      .then(([accountList, categoryList]) => {
        if (!alive) return
        setRows(accountList)
        setCategories(categoryList)
      })
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
    return () => {
      alive = false
    }
  }, [reload])

  const refresh = useCallback(() => setReload((value) => value + 1), [])
  const money = (value: string) => formatMoney(toMinor(value), currency)

  async function addAccount() {
    setError(null)
    if (!name.trim()) {
      setError('Give the account a name.')
      return
    }
    const openingMinor = opening.trim() ? parseMinor(opening) : 0
    if (openingMinor === null) {
      setError('The opening balance should look like 0.00 (or −5000.00 for card debt).')
      return
    }
    let limit: string | undefined
    if (kind === 'card' && creditLimit.trim()) {
      const limitMinor = parseMinor(creditLimit)
      if (limitMinor === null || limitMinor <= 0) {
        setError('A credit limit is a positive amount.')
        return
      }
      limit = toWire(limitMinor)
    }
    try {
      await financeApi.createAccount({
        name: name.trim(),
        kind,
        opening_balance: toWire(openingMinor),
        credit_limit: limit ?? null,
      })
      setName('')
      setOpening('')
      setCreditLimit('')
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function addCategory() {
    setError(null)
    if (!categoryName.trim()) {
      setError('Give the category a name.')
      return
    }
    try {
      await financeApi.createCategory({
        name: categoryName.trim(),
        kind: categoryKind,
      })
      setCategoryName('')
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function archive(account: Account) {
    try {
      await financeApi.updateAccount(account.id, { is_archived: !account.is_archived })
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function archiveCategory(category: Category) {
    try {
      await financeApi.updateCategory(category.id, { is_archived: !category.is_archived })
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function removeAccount() {
    if (!removing) return
    try {
      await financeApi.removeAccount(removing.id)
      setRemoving(null)
      refresh()
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.detail === 'account_in_use'
          ? 'That account has entries in the ledger. Archive it instead.'
          : messageFor(caught),
      )
      setRemoving(null)
    }
  }

  async function removeCategory() {
    if (!removingCategory) return
    try {
      await financeApi.removeCategory(removingCategory.id)
      setRemovingCategory(null)
      refresh()
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.detail === 'category_in_use'
          ? 'That category has entries in the ledger. Archive it instead.'
          : messageFor(caught),
      )
      setRemovingCategory(null)
    }
  }

  return (
    <div className="mx-auto w-full max-w-[1120px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <FinanceNav />

      <header className="mt-7 border-b border-rule pb-6">
        <p className="eyebrow">Accounts</p>
        <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
          Where the money sits.
        </h1>
        <p className="mt-3 max-w-[56ch] text-[13px] leading-relaxed text-muted">
          A card&rsquo;s debt is a negative opening balance. Every balance below is derived from
          the ledger and the opening figure — there is no stored total to drift.
        </p>
      </header>

      {error ? (
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      <section aria-labelledby="list" className="pt-8">
        <h2 id="list" className="text-[20px] text-ink">
          {rows.length} account{rows.length === 1 ? '' : 's'}
        </h2>
        {rows.length === 0 ? (
          <p className="mt-3 border-t border-rule pt-4 text-[13px] text-muted">
            No accounts yet. Add the cash in your pocket or the bank you use.
          </p>
        ) : (
          <ul className="mt-3 border-t border-rule">
            {rows.map((account) => (
              <li
                key={account.id}
                className="flex flex-wrap items-baseline justify-between gap-3 border-b border-rule py-3.5"
              >
                <div className="min-w-0">
                  <p className="text-[14px] text-ink">
                    {account.name}
                    {account.is_archived ? (
                      <span className="ml-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted">
                        archived
                      </span>
                    ) : null}
                  </p>
                  <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                    {KIND_LABEL[account.kind]}
                    {account.credit_limit
                      ? ` · ${money(account.available_credit ?? '0.00')} of ${money(
                          account.credit_limit,
                        )} available`
                      : ''}
                  </p>
                </div>
                <div className="flex items-baseline gap-4">
                  <span
                    className={cn(
                      'font-mono text-[15px] tabular-nums',
                      toMinor(account.balance) < 0 ? 'text-danger' : 'text-ink',
                    )}
                  >
                    {money(account.balance)}
                  </span>
                  <button
                    type="button"
                    onClick={() => void archive(account)}
                    className="text-[11px] text-muted underline underline-offset-4 hover:text-ink"
                  >
                    {account.is_archived ? 'Restore' : 'Archive'}
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${account.name}`}
                    onClick={() => setRemoving(account)}
                    className="text-[11px] text-muted underline underline-offset-4 hover:text-danger"
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        <div className="mt-6 grid gap-4 border border-rule bg-surface/40 p-4 sm:grid-cols-2 lg:grid-cols-5">
          <Input
            label="Name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Wallet"
          />
          <Select
            label="Kind"
            value={kind}
            onChange={(event) => setKind(event.target.value as AccountKind)}
            options={ACCOUNT_KINDS}
          />
          <Input
            label="Opening balance"
            inputMode="decimal"
            placeholder="0.00"
            value={opening}
            onChange={(event) => setOpening(event.target.value)}
            className="font-mono tabular-nums"
            hint={kind === 'card' ? 'Negative for money already owed' : undefined}
          />
          {kind === 'card' ? (
            <Input
              label="Credit limit"
              inputMode="decimal"
              placeholder="0.00"
              value={creditLimit}
              onChange={(event) => setCreditLimit(event.target.value)}
              className="font-mono tabular-nums"
            />
          ) : (
            <div />
          )}
          <div className="flex items-end">
            <Button onClick={() => void addAccount()} icon={<Plus size={14} strokeWidth={1.5} />}>
              Add account
            </Button>
          </div>
        </div>
      </section>

      <section aria-labelledby="categories" className="pt-12">
        <h2 id="categories" className="text-[20px] text-ink">
          Categories
        </h2>
        <p className="mt-1 text-[12px] text-muted">
          A transaction&rsquo;s kind must match its category&rsquo;s kind, so income can never be
          filed as spending.
        </p>

        <div className="mt-4 grid gap-10 sm:grid-cols-2">
          {(['expense', 'income'] as const).map((side) => (
            <div key={side}>
              <h3 className="eyebrow">{side === 'expense' ? 'Spending' : 'Income'}</h3>
              <ul className="mt-2 border-t border-rule">
                {categories
                  .filter((row) => row.kind === side)
                  .map((category) => (
                    <li
                      key={category.id}
                      className="flex items-baseline justify-between gap-3 border-b border-rule py-2.5"
                    >
                      <span
                        className={cn(
                          'text-[13.5px]',
                          category.is_archived ? 'text-muted line-through' : 'text-ink',
                        )}
                      >
                        {category.name}
                      </span>
                      <span className="flex shrink-0 items-baseline gap-3">
                        <button
                          type="button"
                          onClick={() => void archiveCategory(category)}
                          className="text-[11px] text-muted underline underline-offset-4 hover:text-ink"
                        >
                          {category.is_archived ? 'Restore' : 'Archive'}
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${category.name}`}
                          onClick={() => setRemovingCategory(category)}
                          className="text-[11px] text-muted underline underline-offset-4 hover:text-danger"
                        >
                          Delete
                        </button>
                      </span>
                    </li>
                  ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="mt-6 grid gap-4 border border-rule bg-surface/40 p-4 sm:grid-cols-3">
          <Input
            label="New category"
            value={categoryName}
            onChange={(event) => setCategoryName(event.target.value)}
            placeholder="Coffee"
          />
          <Select
            label="Kind"
            value={categoryKind}
            onChange={(event) => setCategoryKind(event.target.value as TxKind)}
            options={[
              { value: 'expense', label: 'Spending' },
              { value: 'income', label: 'Income' },
            ]}
          />
          <div className="flex items-end">
            <Button size="sm" onClick={() => void addCategory()}>
              Add category
            </Button>
          </div>
        </div>
      </section>

      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title="Delete this account?"
        description="Only an account with no entries can be deleted. Otherwise archive it."
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              Keep it
            </Button>
            <Button variant="danger" onClick={() => void removeAccount()}>
              Delete account
            </Button>
          </>
        }
      >
        <p className="text-[13px] text-muted">
          {removing ? `${removing.name} · ${money(removing.balance)}` : null}
        </p>
      </Dialog>

      <Dialog
        open={removingCategory !== null}
        onClose={() => setRemovingCategory(null)}
        title="Delete this category?"
        description="Only an unused category can be deleted. Otherwise archive it."
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemovingCategory(null)}>
              Keep it
            </Button>
            <Button variant="danger" onClick={() => void removeCategory()}>
              Delete category
            </Button>
          </>
        }
      >
        <p className="text-[13px] text-muted">{removingCategory?.name}</p>
      </Dialog>
    </div>
  )
}
