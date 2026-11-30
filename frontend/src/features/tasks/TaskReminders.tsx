import { useEffect, useState } from 'react'

import { tasksApi, type Task } from '../../api/tasks'
import { useSession } from '../../app/session'
import { whenLabel } from '../../lib/tasks'

const POLL_MS = 60_000

/**
 * In-app reminders: pending tasks whose remind time has passed.
 *
 * There is no push transport and none is pretended. The strip polls once a
 * minute while the app is open, and dismissing a reminder clears its instant on
 * the server, so a dismissed reminder does not return on the next poll.
 */
export function TaskReminders() {
  const { user } = useSession()
  const timezone = user?.timezone ?? 'Asia/Dhaka'
  const [reminders, setReminders] = useState<Task[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)

  useEffect(() => {
    if (!user) {
      setReminders([])
      return
    }
    let alive = true
    const load = () => {
      tasksApi
        .reminders()
        .then((rows) => {
          if (alive) setReminders(rows)
        })
        .catch(() => undefined)
    }
    load()
    const timer = window.setInterval(load, POLL_MS)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [user?.id])

  async function act(task: Task, action: 'done' | 'later') {
    setBusyId(task.id)
    try {
      await tasksApi.updateTask(
        task.id,
        action === 'done' ? { status: 'completed' } : { remind_at: null },
      )
      setReminders((rows) => rows.filter((row) => row.id !== task.id))
    } catch {
      // The next poll retries; a reminder is not worth an error banner.
    } finally {
      setBusyId(null)
    }
  }

  if (reminders.length === 0) return null

  return (
    <div
      aria-live="polite"
      className="fixed bottom-[calc(4.5rem+env(safe-area-inset-bottom))] right-4 z-40 w-[min(360px,calc(100vw-2rem))] border-l-2 border-sage bg-surface p-4 shadow-[0_24px_60px_rgba(20,19,16,0.18)] md:bottom-6"
    >
      <p className="eyebrow text-sage-text">Reminders</p>
      <ul className="mt-2">
        {reminders.map((task) => (
          <li key={task.id} className="border-t border-rule py-2.5 first:border-t-0 first:pt-1">
            <p className="text-[13.5px] leading-snug text-ink">{task.title}</p>
            <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
              {task.due_at ? `due ${whenLabel(task.due_at, timezone)}` : 'no due date'}
            </p>
            <div className="mt-1.5 flex items-baseline gap-4">
              <button
                type="button"
                onClick={() => void act(task, 'done')}
                disabled={busyId === task.id}
                className="text-[11px] text-ink underline underline-offset-4 hover:text-sage-text"
              >
                Mark done
              </button>
              <button
                type="button"
                onClick={() => void act(task, 'later')}
                disabled={busyId === task.id}
                className="text-[11px] text-muted hover:text-ink"
              >
                Not now
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
