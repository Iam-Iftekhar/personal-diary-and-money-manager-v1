import { request } from './client'

export type AccountKind = 'cash' | 'bank' | 'mobile_wallet' | 'card'
export type TxKind = 'income' | 'expense'
export type Frequency = 'daily' | 'weekly' | 'monthly' | 'yearly'
export type PaymentMethod = 'cash' | 'card' | 'bank_transfer' | 'mobile_wallet' | 'other'
export type BudgetState = 'under' | 'near' | 'over'

export type Account = {
  id: string
  name: string
  kind: AccountKind
  currency: string
  opening_balance: string
  credit_limit: string | null
  balance: string
  available_credit: string | null
  is_archived: boolean
  created_at: string
}

export type Category = {
  id: string
  name: string
  kind: TxKind
  color: string | null
  is_archived: boolean
}

export type Transaction = {
  id: string
  account_id: string
  account_name: string
  category_id: string
  category_name: string
  kind: TxKind
  amount: string
  occurred_on: string
  description: string
  notes: string | null
  payment_method: PaymentMethod | null
  recurring_rule_id: string | null
  created_at: string
}

export type Transfer = {
  id: string
  from_account_id: string
  from_account_name: string
  to_account_id: string
  to_account_name: string
  amount: string
  occurred_on: string
  note: string | null
  created_at: string
}

export type Budget = {
  id: string
  period_month: string
  category_id: string | null
  category_name: string | null
  amount_limit: string
  spent: string
  remaining: string
  ratio: number
  state: BudgetState
}

export type Bill = {
  id: string
  name: string
  amount: string
  due_on: string
  category_id: string | null
  category_name: string | null
  is_paid: boolean
  paid_transaction_id: string | null
  overdue: boolean
  due_in_days: number
  notes: string | null
}

export type RecurringRule = {
  id: string
  kind: TxKind
  frequency: Frequency
  interval_count: number
  starts_on: string
  ends_on: string | null
  account_id: string
  account_name: string
  category_id: string
  category_name: string
  amount: string
  description: string
  payment_method: PaymentMethod | null
  is_active: boolean
  last_error: string | null
  last_error_at: string | null
  next_due_on: string | null
  generated_late: number
}

export type MonthFigures = { income: string; expense: string; savings: string }

export type Overview = {
  month: string
  currency: string
  balance: string
  available_credit: string
  current: MonthFigures
  previous: MonthFigures
  unbudgeted_spend: string
  budget_total: string
  budget_spent: string
}

export type MonthPoint = { month: string; income: string; expense: string; savings: string }
export type Monthly = { year: number; months: MonthPoint[] }
export type CategoryTotal = {
  category_id: string
  name: string
  kind: TxKind
  color: string | null
  total: string
  share: number
}
export type CategoryTotals = {
  from_date: string
  to_date: string
  kind: TxKind
  total: string
  items: CategoryTotal[]
}
export type SavingsPoint = { month: string; savings: string; cumulative: string }

export type TransactionQuery = {
  kind?: TxKind
  category?: string
  account?: string
  from?: string
  to?: string
  q?: string
  limit?: number
  cursor?: string
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const financeApi = {
  accounts() {
    return request<Account[]>('/finance/accounts')
  },
  createAccount(body: {
    name: string
    kind: AccountKind
    opening_balance?: string
    credit_limit?: string | null
  }) {
    return request<Account>('/finance/accounts', { method: 'POST', body })
  },
  updateAccount(
    id: string,
    body: {
      name?: string
      opening_balance?: string
      credit_limit?: string | null
      is_archived?: boolean
      clear_credit_limit?: boolean
    },
  ) {
    return request<Account>(`/finance/accounts/${id}`, { method: 'PATCH', body })
  },
  removeAccount(id: string) {
    return request<void>(`/finance/accounts/${id}`, { method: 'DELETE' })
  },

  categories() {
    return request<Category[]>('/finance/categories')
  },
  createCategory(body: { name: string; kind: TxKind; color?: string | null }) {
    return request<Category>('/finance/categories', { method: 'POST', body })
  },
  updateCategory(id: string, body: { name?: string; color?: string | null; is_archived?: boolean }) {
    return request<Category>(`/finance/categories/${id}`, { method: 'PATCH', body })
  },
  removeCategory(id: string) {
    return request<void>(`/finance/categories/${id}`, { method: 'DELETE' })
  },

  transactions(params: TransactionQuery = {}) {
    return request<{ items: Transaction[]; next_cursor: string | null }>(
      `/finance/transactions${query({ ...params })}`,
    )
  },
  createTransaction(body: {
    account_id: string
    category_id: string
    kind: TxKind
    amount: string
    occurred_on: string
    description: string
    notes?: string | null
    payment_method?: PaymentMethod | null
  }) {
    return request<Transaction>('/finance/transactions', { method: 'POST', body })
  },
  removeTransaction(id: string) {
    return request<void>(`/finance/transactions/${id}`, { method: 'DELETE' })
  },
  exportUrl(params: TransactionQuery = {}) {
    return `/api/v1/finance/transactions/export.csv${query({ ...params })}`
  },

  transfers(limit = 50) {
    return request<Transfer[]>(`/finance/transfers${query({ limit })}`)
  },
  createTransfer(body: {
    from_account_id: string
    to_account_id: string
    amount: string
    occurred_on: string
    note?: string | null
  }) {
    return request<Transfer>('/finance/transfers', { method: 'POST', body })
  },
  removeTransfer(id: string) {
    return request<void>(`/finance/transfers/${id}`, { method: 'DELETE' })
  },

  budgets(month: string) {
    return request<Budget[]>(`/finance/budgets${query({ month })}`)
  },
  createBudget(body: { period_month: string; category_id?: string | null; amount_limit: string }) {
    return request<Budget>('/finance/budgets', { method: 'POST', body })
  },
  removeBudget(id: string) {
    return request<void>(`/finance/budgets/${id}`, { method: 'DELETE' })
  },

  bills(params: { upcoming_days?: number; include_paid?: boolean } = {}) {
    return request<Bill[]>(
      `/finance/bills${query({
        upcoming_days: params.upcoming_days ?? 60,
        include_paid: params.include_paid ? 'true' : 'false',
      })}`,
    )
  },
  createBill(body: {
    name: string
    amount: string
    due_on: string
    category_id?: string | null
    notes?: string | null
  }) {
    return request<Bill>('/finance/bills', { method: 'POST', body })
  },
  payBill(id: string, body: { account_id: string; category_id?: string | null; paid_on?: string }) {
    return request<Bill>(`/finance/bills/${id}/pay`, { method: 'POST', body })
  },
  removeBill(id: string) {
    return request<void>(`/finance/bills/${id}`, { method: 'DELETE' })
  },

  recurring() {
    return request<RecurringRule[]>('/finance/recurring')
  },
  createRecurring(body: {
    kind: TxKind
    frequency: Frequency
    interval_count?: number
    starts_on: string
    ends_on?: string | null
    account_id: string
    category_id: string
    amount: string
    description: string
    payment_method?: PaymentMethod | null
  }) {
    return request<RecurringRule>('/finance/recurring', { method: 'POST', body })
  },
  updateRecurring(id: string, body: { amount?: string; is_active?: boolean; ends_on?: string | null }) {
    return request<RecurringRule>(`/finance/recurring/${id}`, { method: 'PATCH', body })
  },
  removeRecurring(id: string) {
    return request<void>(`/finance/recurring/${id}`, { method: 'DELETE' })
  },

  overview(month: string) {
    return request<Overview>(`/finance/overview${query({ month })}`)
  },

  monthly(year: number) {
    return request<Monthly>(`/analytics/monthly${query({ year })}`)
  },
  savings(months = 12) {
    return request<SavingsPoint[]>(`/analytics/savings${query({ months })}`)
  },
  byCategory(params: { from: string; to: string; kind?: TxKind }) {
    return request<CategoryTotals>(
      `/analytics/categories${query({ from: params.from, to: params.to, kind: params.kind ?? 'expense' })}`,
    )
  },
}

export const ACCOUNT_KINDS: Array<{ value: AccountKind; label: string }> = [
  { value: 'cash', label: 'Cash' },
  { value: 'bank', label: 'Bank' },
  { value: 'mobile_wallet', label: 'Mobile wallet' },
  { value: 'card', label: 'Credit card' },
]

export const PAYMENT_METHODS: Array<{ value: PaymentMethod; label: string }> = [
  { value: 'cash', label: 'Cash' },
  { value: 'card', label: 'Card' },
  { value: 'bank_transfer', label: 'Bank transfer' },
  { value: 'mobile_wallet', label: 'Mobile wallet' },
  { value: 'other', label: 'Other' },
]

export const FREQUENCIES: Array<{ value: Frequency; label: string }> = [
  { value: 'daily', label: 'Every day' },
  { value: 'weekly', label: 'Every week' },
  { value: 'monthly', label: 'Every month' },
  { value: 'yearly', label: 'Every year' },
]
