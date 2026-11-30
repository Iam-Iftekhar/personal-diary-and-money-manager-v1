import { useState } from 'react'

import { messageFor } from '../../api/client'
import {
  PRIORITIES,
  tasksApi,
  type Task,
  type TaskCategory,
  type TaskPatch,
  type TaskPriority,
} from '../../api/tasks'
import { Button } from '../../design/Button'
import { Checkbox, Input, Select, Textarea } from '../../design/Field'
import { Sheet } from '../../design/Sheet'
import { toInstant, toLocalInput } from '../../lib/tasks'

type TaskEditSheetProps = {
  task: Task
  categories: TaskCategory[]
  timezone: string
  onClose: () => void
  onChanged: () => void
}

export function TaskEditSheet({
  task,
  categories,
  timezone,
  onClose,
  onChanged,
}: TaskEditSheetProps) {
  const [title, setTitle] = useState(task.title)
  const [notes, setNotes] = useState(task.notes ?? '')
  const [priority, setPriority] = useState<TaskPriority>(task.priority)
  const [category, setCategory] = useState(task.category_id ?? '')
  const [due, setDue] = useState(toLocalInput(task.due_at, timezone))
  const [remind, setRemind] = useState(toLocalInput(task.remind_at, timezone))
  const [done, setDone] = useState(task.status === 'completed')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const categoryOptions = categories.map((row) => ({ value: row.id, label: row.name }))

  async function save() {
    const text = title.trim()
    if (!text) {
      setError('A task needs a title.')
      return
    }
    const patch: TaskPatch = {
      title: text,
      notes: notes.trim() ? notes.trim() : null,
      priority,
      due_at: toInstant(due, timezone),
      remind_at: toInstant(remind, timezone),
      category_id: category || null,
    }
    const wasDone = task.status === 'completed'
    if (done !== wasDone) patch.status = done ? 'completed' : 'pending'

    setSaving(true)
    setError(null)
    try {
      await tasksApi.updateTask(task.id, patch)
      onChanged()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    setSaving(true)
    setError(null)
    try {
      await tasksApi.removeTask(task.id)
      onChanged()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Sheet
      open
      onClose={onClose}
      title="The task"
      description={`Times are read in ${timezone}.`}
      footer={
        <>
          <Button
            variant="danger"
            size="sm"
            className="mr-auto"
            onClick={() => void remove()}
            disabled={saving}
          >
            Delete
          </Button>
          <Button variant="ghost" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => void save()} disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-5">
        {error ? (
          <p role="alert" className="text-[13px] text-danger">
            {error}
          </p>
        ) : null}

        <Input
          label="Title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          autoFocus
        />

        <Textarea
          label="Notes"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Anything worth remembering about it"
        />

        <div className="grid gap-5 sm:grid-cols-2">
          <Input
            label="Due"
            type="datetime-local"
            value={due}
            onChange={(event) => setDue(event.target.value)}
            hint="Clear the field to remove the date."
          />
          <Input
            label="Remind"
            type="datetime-local"
            value={remind}
            onChange={(event) => setRemind(event.target.value)}
            hint="Shown in the app once this time has passed."
          />
        </div>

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
          options={[{ value: '', label: 'No category' }, ...categoryOptions]}
        />

        <Checkbox
          label={done ? 'Done' : 'Not done yet'}
          checked={done}
          onChange={(event) => setDone(event.target.checked)}
        />
      </div>
    </Sheet>
  )
}
