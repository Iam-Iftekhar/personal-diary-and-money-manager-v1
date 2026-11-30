import { useEffect, useState } from 'react'

import { messageFor } from '../../api/client'
import { financeApi, type Account, type Bill, type Category } from '../../api/finance'
import { Button } from '../../design/Button'
import { Select } from '../../design/Field'
import { Dialog } from '../../design/Sheet'
import { formatMoney, toMinor } from '../../lib/money'

type Props = {
  bill: Bill | null
  accounts: Account[]
  currency: string
  onClose: () => void
  onPaid: () => void
}

/**
 * Paying a bill writes one expense and marks the bill paid in the same request,
 * so the ledger and the bill can never disagree about whether it was paid.
 */
export function BillPayDialog({ bill, accounts, currency, onClose, onPaid }: Props) {
  const open = accounts.filter((account) => !account.is_archived)
  const [accountId, setAccountId] = useState('')
  const [categories, setCategories] = useState<Category[]>([])
  const [categoryId, setCategoryId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!bill) return
    setAccountId(open[0]?.id ?? '')
    setCategoryId(bill.category_id ?? '')
    setError(null)
    if (!bill.category_id) {
      void financeApi
        .categories()
        .then((rows) => setCategories(rows.filter((row) => row.kind === 'expense' && !row.is_archived)))
        .catch(() => undefined)
    }
    // The bill identity is what resets the form.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bill?.id])

  async function pay() {
    if (!bill) return
    if (!accountId) {
      setError('Choose the account the money leaves.')
      return
    }
    if (!bill.category_id && !categoryId) {
      setError('This bill has no category yet. Choose one for its expense.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await financeApi.payBill(bill.id, {
        account_id: accountId,
        category_id: bill.category_id ? undefined : categoryId,
      })
      onPaid()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={bill !== null}
      onClose={onClose}
      title={bill ? `Pay ${bill.name}` : 'Pay bill'}
      description="One expense is written to the ledger and the bill is marked paid, together."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Not now
          </Button>
          <Button onClick={() => void pay()} disabled={busy || !accountId || open.length === 0}>
            {busy ? 'Paying…' : 'Mark paid'}
          </Button>
        </>
      }
    >
      {bill ? (
        <div className="flex flex-col gap-5">
          <p className="font-mono text-[22px] tabular-nums text-ink">
            {formatMoney(toMinor(bill.amount), currency)}
          </p>
          {open.length === 0 ? (
            <p className="text-[13px] text-danger">
              There is no account to pay from. Add one on the accounts page first.
            </p>
          ) : (
            <Select
              label="From"
              value={accountId}
              onChange={(event) => setAccountId(event.target.value)}
              options={open.map((account) => ({ value: account.id, label: account.name }))}
            />
          )}
          {!bill.category_id ? (
            <Select
              label="Category"
              value={categoryId}
              onChange={(event) => setCategoryId(event.target.value)}
              options={[
                { value: '', label: 'Choose a category' },
                ...categories.map((category) => ({ value: category.id, label: category.name })),
              ]}
            />
          ) : (
            <p className="text-[12px] text-muted">Filed under {bill.category_name}.</p>
          )}
          {error ? (
            <p role="alert" className="text-[12px] text-danger">
              {error}
            </p>
          ) : null}
        </div>
      ) : null}
    </Dialog>
  )
}
