import { request } from './client'

export type TaskPriority = 'low' | 'normal' | 'high' | 'urgent'
export type TaskStatus = 'pending' | 'completed'
export type TaskView = 'today' | 'week' | 'all' | 'overdue' | 'completed'

export type TaskCategory = {
  id: string
  name: string
  color: string | null
  created_at: string
}

export type Task = {
  id: string
  title: string
  notes: string | null
  priority: TaskPriority
  status: TaskStatus
  due_at: string | null
  remind_at: string | null
  completed_at: string | null
  category_id: string | null
  category_name: string | null
  overdue: boolean
  created_at: string
  updated_at: string
}

export type TaskSummary = {
  overdue: number
  today: number
  week: number
  pending: number
  completed_today: number
}

export type TaskQuery = {
  view?: TaskView
  priority?: TaskPriority
  category?: string
  q?: string
  limit?: number
}

export type TaskPatch = {
  title?: string
  notes?: string | null
  priority?: TaskPriority
  status?: TaskStatus
  due_at?: string | null
  remind_at?: string | null
  category_id?: string | null
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const tasksApi = {
  tasks(params: TaskQuery = {}) {
    return request<Task[]>(`/tasks${query({ ...params })}`)
  },
  createTask(body: {
    title: string
    notes?: string | null
    priority?: TaskPriority
    due_at?: string | null
    remind_at?: string | null
    category_id?: string | null
  }) {
    return request<Task>('/tasks', { method: 'POST', body })
  },
  updateTask(id: string, body: TaskPatch) {
    return request<Task>(`/tasks/${id}`, { method: 'PATCH', body })
  },
  removeTask(id: string) {
    return request<void>(`/tasks/${id}`, { method: 'DELETE' })
  },
  summary() {
    return request<TaskSummary>('/tasks/summary')
  },
  reminders() {
    return request<Task[]>('/tasks/reminders')
  },

  categories() {
    return request<TaskCategory[]>('/tasks/categories')
  },
  createCategory(body: { name: string; color?: string | null }) {
    return request<TaskCategory>('/tasks/categories', { method: 'POST', body })
  },
  updateCategory(id: string, body: { name?: string; color?: string | null }) {
    return request<TaskCategory>(`/tasks/categories/${id}`, { method: 'PATCH', body })
  },
  removeCategory(id: string) {
    return request<void>(`/tasks/categories/${id}`, { method: 'DELETE' })
  },
}

export const PRIORITIES: Array<{ value: TaskPriority; label: string }> = [
  { value: 'low', label: 'Low' },
  { value: 'normal', label: 'Normal' },
  { value: 'high', label: 'High' },
  { value: 'urgent', label: 'Urgent' },
]

/** A priority's mark, used as the row's left rule. */
export const PRIORITY_RULE: Record<TaskPriority, string> = {
  low: 'border-l-rule',
  normal: 'border-l-rule',
  high: 'border-l-ochre',
  urgent: 'border-l-danger',
}
