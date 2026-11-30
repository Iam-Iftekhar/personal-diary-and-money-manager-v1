import type { EntrySummary } from './diary'
import type { Bill, Budget } from './finance'
import type { Task } from './tasks'
import { request } from './client'

/**
 * The whole front page in one response; every block names its module.
 *
 * Only what the page draws: the month name and available credit belong to the
 * money screen's own response, and the tasks module's open count is not shown
 * here.
 */
export type Dashboard = {
  local_date: string
  local_hour: number
  timezone: string
  currency: string
  tasks: {
    today: number
    overdue: number
    completed_today: number
    due_today: Task[]
  }
  entries: EntrySummary[]
  money: {
    income: string
    expense: string
    savings: string
    balance: string
  }
  budgets: Budget[]
  bills: Bill[]
}

export const dashboardApi = {
  today() {
    return request<Dashboard>('/dashboard')
  },
}
