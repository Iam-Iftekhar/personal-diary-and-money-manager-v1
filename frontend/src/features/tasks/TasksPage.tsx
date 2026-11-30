import { Check, Plus } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'

import { messageFor } from '../../api/client'
import {
  PRIORITIES,
  PRIORITY_RULE,
  tasksApi,
  type Task,
  type TaskCategory,
  type TaskPriority,
  type TaskSummary,
  type TaskView,
} from '../../api/tasks'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { EmptyState } from '../../design/EmptyState'
import { Input, Select } from '../../design/Field'
import { cn } from '../../lib/cn'
import { dueText, toInstant, whenLabel } from '../../lib/tasks'
import { TaskEditSheet } from './TaskEditSheet'
import { TasksNav } from './TasksNav'

const HEADINGS: Record<TaskView, { label: string; title: string; empty: string; note: string }> = {
  today: {
    label: 'Today',
    title: 'What today asks.',
    empty: 'Nothing due today.',
    note: 'Tasks dated before midnight in your timezone. Overdue ones sit under Overdue.',
  },
  week: {
    label: 'Week',
    title: 'The week ahead.',
    empty: 'The week is clear.',
    note: 'Seven days from the first day of your week, as set in preferences.',
  },
  all: {
    label: 'All',
    title: 'Everything still open.',
    empty: 'No open tasks.',
    note: 'Every pending task, dated first and undated last.',
  },
  overdue: {
    label: 'Overdue',
    title: 'What slipped.',
    empty: 'Nothing has slipped.',
    note: 'Past its due time and still pending. Computed from the clock, never stored.',
  },
  completed: {
    label: 'Done',
    title: 'Recently finished.',
    empty: 'Nothing finished yet.',
    note: 'Most recently completed first. Uncheck one to bring it back.',
  },
}

function TaskRow({
  task,
  timezone,
  busy,
  onToggle,
  onEdit,
}: {
  task: Task
  timezone: string
  busy: boolean
  onToggle: () => void
  onEdit: () => void
}) {
  const done = task.status === 'completed'
  return (
    <li
      className={cn(
        'flex items-start gap-3 border-b border-rule border-l-2 py-3 pl-3.5',
        PRIORITY_RULE[task.priority],
      )}
    >
      <button
        type="button"
        role="checkbox"
        aria-checked={done}
        aria-label={done ? `Reopen ${task.title}` : `Complete ${task.title}`}
        disabled={busy}
        onClick={onToggle}
        className={cn(
          'mt-[2px] flex h-[17px] w-[17px] shrink-0 items-center justify-center rounded-xs border transition-colors',
          done
            ? 'border-sage bg-sage text-paper'
            : 'border-field-line text-transparent hover:border-sage',
        )}
      >
        <Check size={12} strokeWidth={2.5} aria-hidden="true" />
      </button>

      <div className="min-w-0 flex-1">
        <button
          type="button"
          onClick={onEdit}
          className={cn(
            'block w-full text-left text-[14.5px] leading-snug transition-colors hover:text-sage-text',
            done ? 'text-muted line-through decoration-rule' : 'text-ink',
          )}
        >
          {task.title}
        </button>
        {task.due_at || task.remind_at || task.category_name || task.priority !== 'normal' ? (
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] uppercase tracking-[0.1em]">
            {task.due_at ? (
              <span className={task.overdue ? 'text-danger' : 'text-muted'}>
                {dueText(task, timezone)}
              </span>
            ) : null}
            {task.remind_at ? (
              <span className="text-sage-text">remind {whenLabel(task.remind_at, timezone)}</span>
            ) : null}
            {task.category_name ? (
              <span className="text-sage-text">{task.category_name}</span>
            ) : null}
            {task.priority !== 'normal' ? (
              <span className={task.priority === 'urgent' ? 'text-danger' : 'text-ochre-text'}>
                {task.priority}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  )
}

export function TasksPage({ view }: { view: TaskView }) {
  const { user } = useSession()
  const timezone = user?.timezone ?? 'Asia/Dhaka'
  const heading = HEADINGS[view]

  const [tasks, setTasks] = useState<Task[]>([])
  const [categories, setCategories] = useState<TaskCategory[]>([])
  const [summary, setSummary] = useState<TaskSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reload, setReload] = useState(0)

  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const [priority, setPriority] = useState<TaskPriority>('normal')
  const [category, setCategory] = useState('')
  const [details, setDetails] = useState(false)
  const [saving, setSaving] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [editing, setEditing] = useState<Task | null>(null)
  const titleRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    Promise.all([tasksApi.tasks({ view }), tasksApi.categories(), tasksApi.summary()])
      .then(([list, categoryList, counts]) => {
        if (!alive) return
        setTasks(list)
        setCategories(categoryList)
        setSummary(counts)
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
  }, [view, reload])

  const refresh = useCallback(() => setReload((value) => value + 1), [])

  async function add(event: FormEvent) {
    event.preventDefault()
    const text = title.trim()
    if (!text || saving) return
    setSaving(true)
    setError(null)
    try {
      await tasksApi.createTask({
        title: text,
        priority,
        due_at: toInstant(due, timezone),
        category_id: category || null,
      })
      setTitle('')
      setDue('')
      setPriority('normal')
      setCategory('')
      titleRef.current?.focus()
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setSaving(false)
    }
  }

  async function toggle(task: Task) {
    setBusyId(task.id)
    setError(null)
    try {
      await tasksApi.updateTask(task.id, {
        status: task.status === 'pending' ? 'completed' : 'pending',
      })
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusyId(null)
    }
  }

  const openCategories = categories.map((row) => ({ value: row.id, label: row.name }))

  return (
    <div className="mx-auto w-full max-w-[1000px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <TasksNav />

      <header className="mt-7 flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="eyebrow">Tasks · {heading.label}</p>
          <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
            {heading.title}
          </h1>
        </div>
        {summary ? (
          <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
            {summary.pending} open · {summary.today} today · {summary.overdue} overdue
          </p>
        ) : null}
      </header>

      {error ? (
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      <form onSubmit={(event) => void add(event)} className="border-b border-rule py-4">
        <div className="flex items-center gap-3">
          <Plus size={16} strokeWidth={1.5} aria-hidden="true" className="shrink-0 text-sage-text" />
          <input
            ref={titleRef}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            aria-label="New task"
            placeholder="Add a task and press Enter"
            className="min-w-0 flex-1 border-0 bg-transparent py-1 text-[15px] text-ink placeholder:text-muted/70 focus:outline-none"
          />
          <button
            type="button"
            onClick={() => setDetails((value) => !value)}
            aria-expanded={details}
            className="shrink-0 font-mono text-[10px] uppercase tracking-[0.1em] text-muted transition-colors hover:text-ink"
          >
            {details ? 'Fewer details' : 'Due & category'}
          </button>
          <Button type="submit" size="sm" variant="ghost" disabled={!title.trim() || saving}>
            {saving ? 'Adding…' : 'Add'}
          </Button>
        </div>

        {details ? (
          <div className="mt-4 grid gap-4 pl-7 sm:grid-cols-3">
            <Input
              label="Due"
              type="datetime-local"
              value={due}
              onChange={(event) => setDue(event.target.value)}
            />
            <Select
              label="Priority"
              value={priority}
              onChange={(event) => setPriority(event.target.value as TaskPriority)}
              options={PRIORITIES}
            />
            <Select
              label="Category"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              options={[{ value: '', label: 'No category' }, ...openCategories]}
            />
          </div>
        ) : null}
      </form>

      {loading && tasks.length === 0 ? (
        <div aria-busy="true" className="min-h-[200px]" />
      ) : tasks.length === 0 ? (
        <EmptyState
          title={heading.empty}
          description={heading.note}
          action={
            view === 'completed' ? undefined : (
              <Button variant="secondary" size="sm" onClick={() => titleRef.current?.focus()}>
                Add the first one
              </Button>
            )
          }
        />
      ) : (
        <ul className="mt-2">
          {tasks.map((task) => (
            <TaskRow
              key={task.id}
              task={task}
              timezone={timezone}
              busy={busyId === task.id}
              onToggle={() => void toggle(task)}
              onEdit={() => setEditing(task)}
            />
          ))}
        </ul>
      )}

      {tasks.length > 0 ? (
        <p className="mt-4 text-[12px] leading-relaxed text-muted">{heading.note}</p>
      ) : null}

      {editing ? (
        <TaskEditSheet
          task={editing}
          categories={categories}
          timezone={timezone}
          onClose={() => setEditing(null)}
          onChanged={() => {
            setEditing(null)
            refresh()
          }}
        />
      ) : null}
    </div>
  )
}
