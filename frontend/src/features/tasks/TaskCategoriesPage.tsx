import { Plus } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { messageFor } from '../../api/client'
import { tasksApi, type TaskCategory } from '../../api/tasks'
import { Button } from '../../design/Button'
import { EmptyState } from '../../design/EmptyState'
import { Input } from '../../design/Field'

export function TaskCategoriesPage() {
  const [categories, setCategories] = useState<TaskCategory[]>([])
  const [name, setName] = useState('')
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let alive = true
    setLoading(true)
    tasksApi
      .categories()
      .then((rows) => {
        if (alive) setCategories(rows)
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
  }, [reload])

  const refresh = useCallback(() => setReload((value) => value + 1), [])

  async function add(event: FormEvent) {
    event.preventDefault()
    const text = name.trim()
    if (!text || saving) return
    setSaving(true)
    setError(null)
    try {
      await tasksApi.createCategory({ name: text })
      setName('')
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setSaving(false)
    }
  }

  async function rename() {
    if (!editing) return
    const text = editing.name.trim()
    if (!text) return
    setSaving(true)
    setError(null)
    try {
      await tasksApi.updateCategory(editing.id, { name: text })
      setEditing(null)
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setSaving(false)
    }
  }

  async function remove(category: TaskCategory) {
    setSaving(true)
    setError(null)
    try {
      await tasksApi.removeCategory(category.id)
      refresh()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-[820px] px-5 pb-20 pt-7 md:px-10 md:pt-9 lg:px-14">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-6">
        <div>
          <p className="eyebrow">Tasks · Categories</p>
          <h1 className="display mt-2 text-[38px] leading-none text-ink md:text-[46px]">
            A place for each kind.
          </h1>
        </div>
        <p className="max-w-[34ch] text-[12px] leading-relaxed text-muted">
          Categories are yours alone. A category with tasks in it cannot be deleted until they
          move.
        </p>
      </header>

      {error ? (
        <p role="alert" className="mt-4 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      <form onSubmit={(event) => void add(event)} className="flex items-end gap-4 border-b border-rule py-4">
        <div className="min-w-0 flex-1">
          <Input
            label="New category"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Home, Work, Errands…"
          />
        </div>
        <Button type="submit" size="sm" icon={<Plus size={13} strokeWidth={1.5} />} disabled={!name.trim() || saving}>
          Add
        </Button>
      </form>

      {loading && categories.length === 0 ? (
        <div aria-busy="true" className="min-h-[160px]" />
      ) : categories.length === 0 ? (
        <EmptyState
          title="No categories yet."
          description="A category is a word you would use to gather a few tasks. Nothing depends on having one."
        />
      ) : (
        <ul className="mt-2">
          {categories.map((category) => (
            <li
              key={category.id}
              className="flex flex-wrap items-center justify-between gap-3 border-b border-rule py-3"
            >
              {editing?.id === category.id ? (
                <div className="flex min-w-0 flex-1 items-end gap-3">
                  <div className="min-w-0 flex-1">
                    <Input
                      label="Name"
                      value={editing.name}
                      onChange={(event) => setEditing({ id: category.id, name: event.target.value })}
                      autoFocus
                    />
                  </div>
                  <Button size="sm" onClick={() => void rename()} disabled={saving}>
                    Save
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
                    Cancel
                  </Button>
                </div>
              ) : (
                <>
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      aria-hidden="true"
                      className="h-[9px] w-[9px] shrink-0 rounded-xs"
                      style={{ backgroundColor: category.color ?? 'var(--rule)' }}
                    />
                    <span className="truncate text-[14px] text-ink">{category.name}</span>
                  </div>
                  <div className="flex items-baseline gap-4">
                    <button
                      type="button"
                      onClick={() => setEditing({ id: category.id, name: category.name })}
                      className="text-[11px] text-muted hover:text-ink"
                    >
                      Rename
                    </button>
                    <button
                      type="button"
                      onClick={() => void remove(category)}
                      disabled={saving}
                      aria-label={`Delete ${category.name}`}
                      className="text-[11px] text-muted hover:text-danger"
                    >
                      Delete
                    </button>
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
