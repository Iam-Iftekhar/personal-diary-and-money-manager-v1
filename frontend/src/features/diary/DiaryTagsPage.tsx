import { ArrowLeft, Check, Pencil, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { messageFor } from '../../api/client'
import { diaryApi, type TagWithCount } from '../../api/diary'
import { Button } from '../../design/Button'
import { Input } from '../../design/Field'
import { Dialog } from '../../design/Sheet'

export function DiaryTagsPage() {
  const [tags, setTags] = useState<TagWithCount[]>([])
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [pendingDelete, setPendingDelete] = useState<TagWithCount | null>(null)
  const [busy, setBusy] = useState(false)

  async function load() {
    try {
      setTags(await diaryApi.tags())
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function create(event: React.FormEvent) {
    event.preventDefault()
    if (!name.trim()) return
    setBusy(true)
    setError(null)
    try {
      await diaryApi.createTag({ name: name.trim() })
      setName('')
      await load()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  async function rename(tag: TagWithCount) {
    if (!draft.trim()) return
    setError(null)
    try {
      await diaryApi.updateTag(tag.id, { name: draft.trim() })
      setEditing(null)
      await load()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function remove(tag: TagWithCount) {
    setError(null)
    try {
      await diaryApi.removeTag(tag.id)
      setPendingDelete(null)
      await load()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  return (
    <div className="mx-auto w-full max-w-[820px] px-5 pb-20 pt-7 md:px-10 md:pt-10">
      <Link
        to="/diary"
        className="inline-flex items-center gap-1.5 text-[12px] text-muted transition-colors hover:text-ink"
      >
        <ArrowLeft size={14} strokeWidth={1.5} aria-hidden="true" />
        Diary
      </Link>

      <header className="mt-5 border-b border-rule pb-6">
        <p className="eyebrow">Notebook</p>
        <h1 className="display mt-2 text-[36px] text-ink md:text-[44px]">Tags</h1>
        <p className="mt-2 max-w-[52ch] text-[13px] leading-relaxed text-muted">
          Tags are how a diary becomes searchable by theme. Renaming one updates every entry that
          carries it; deleting one never deletes an entry.
        </p>
      </header>

      <form onSubmit={(event) => void create(event)} className="mt-8 flex items-end gap-3">
        <div className="flex-1">
          <Input
            label="New tag"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="rain, work, the balcony"
            maxLength={40}
          />
        </div>
        <Button type="submit" disabled={busy || !name.trim()} className="mb-0.5">
          Add
        </Button>
      </form>

      {error ? (
        <p role="alert" className="mt-5 text-[13px] text-danger">
          {error}
        </p>
      ) : null}

      <ul className="mt-8 border-t border-rule">
        {tags.length === 0 ? (
          <li className="border-b border-rule py-6 text-[13px] text-muted">
            No tags yet. The first one takes a word.
          </li>
        ) : (
          tags.map((tag) => (
            <li key={tag.id} className="flex items-center gap-3 border-b border-rule py-3">
              {editing === tag.id ? (
                <>
                  <input
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') void rename(tag)
                      if (event.key === 'Escape') setEditing(null)
                    }}
                    autoFocus
                    aria-label={`Rename ${tag.name}`}
                    className="min-w-0 flex-1 border-0 border-b border-ochre bg-transparent py-1 text-[15px] text-ink focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => void rename(tag)}
                    aria-label="Save name"
                    className="flex h-8 w-8 items-center justify-center text-sage-text hover:bg-sunk"
                  >
                    <Check size={15} strokeWidth={2} aria-hidden="true" />
                  </button>
                </>
              ) : (
                <>
                  <span className="min-w-0 flex-1 text-[15px] text-ink">{tag.name}</span>
                  <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                    {tag.entry_count} {tag.entry_count === 1 ? 'entry' : 'entries'}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setEditing(tag.id)
                      setDraft(tag.name)
                    }}
                    aria-label={`Rename ${tag.name}`}
                    className="flex h-8 w-8 items-center justify-center text-muted hover:bg-sunk hover:text-ink"
                  >
                    <Pencil size={14} strokeWidth={1.5} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setPendingDelete(tag)}
                    aria-label={`Delete ${tag.name}`}
                    className="flex h-8 w-8 items-center justify-center text-muted hover:bg-sunk hover:text-danger"
                  >
                    <Trash2 size={14} strokeWidth={1.5} aria-hidden="true" />
                  </button>
                </>
              )}
            </li>
          ))
        )}
      </ul>

      <Dialog
        open={pendingDelete !== null}
        onClose={() => setPendingDelete(null)}
        title={`Delete “${pendingDelete?.name ?? ''}”?`}
        description="The tag is removed from every entry. No entry is deleted."
        footer={
          <>
            <Button variant="ghost" onClick={() => setPendingDelete(null)}>
              Keep it
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                if (pendingDelete) void remove(pendingDelete)
              }}
            >
              Delete tag
            </Button>
          </>
        }
      >
        <p className="text-[13px] leading-relaxed text-muted">
          {pendingDelete?.entry_count ?? 0} entries carry this tag now.
        </p>
      </Dialog>
    </div>
  )
}
