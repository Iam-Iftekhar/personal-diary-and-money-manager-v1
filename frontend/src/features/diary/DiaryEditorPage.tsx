import { EditorContent, useEditor } from '@tiptap/react'
import type { JSONContent } from '@tiptap/core'
import Highlight from '@tiptap/extension-highlight'
import StarterKit from '@tiptap/starter-kit'
import {
  ArrowLeft,
  Clock3,
  History,
  Loader2,
  Pin,
  RotateCcw,
  Trash2,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { sendKeepalive, messageFor, ApiError } from '../../api/client'
import {
  diaryApi,
  emptyDocument,
  mediaApi,
  todayIn,
  type Doc,
  type Entry,
  type TagWithCount,
  type VersionSummary,
} from '../../api/diary'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { Dialog, Sheet } from '../../design/Sheet'
import { Toast } from '../../design/Toast'
import { clearDraft, readDraft, writeDraft, type DraftSnapshot } from '../../lib/idb'
import { EditorToolbar } from './editor/EditorToolbar'
import { ImageBlock } from './editor/ImageBlock'

const EXTENSIONS = [
  StarterKit.configure({
    heading: { levels: [1, 2, 3] },
    link: { openOnClick: false, autolink: true, protocols: ['http', 'https', 'mailto'] },
  }),
  Highlight,
  ImageBlock,
]

function readingTime(words: number): string {
  return `${Math.max(1, Math.round(words / 200))} min read`
}

/** How old a draft is, in the unit a person would say it in. */
function ageLabel(iso: string): string {
  const format = new Intl.RelativeTimeFormat('en-GB', { numeric: 'auto' })
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return format.format(-minutes, 'minute')
  const hours = Math.round(minutes / 60)
  if (hours < 24) return format.format(-hours, 'hour')
  const days = Math.round(hours / 24)
  if (days < 7) return format.format(-days, 'day')
  return format.format(-Math.round(days / 7), 'week')
}

/** The clock time, with the date once it is no longer today. */
function stampLabel(iso: string): string {
  const date = new Date(iso)
  const today = date.toDateString() === new Date().toDateString()
  return new Intl.DateTimeFormat(
    'en-GB',
    today
      ? { hour: '2-digit', minute: '2-digit' }
      : { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' },
  ).format(date)
}

/**
 * A page that exists only in this tab until something is written on it.
 *
 * Nothing is sent to the server on mount: opening a new entry and leaving
 * without typing must not leave an empty "Untitled" behind. The writer creates
 * the entry on the first save, then points the address bar at it — without a
 * navigation, so the editor keeps its text and its place.
 */
function blankEntry(timezone: string): Entry {
  const stamp = new Date().toISOString()
  return {
    id: `new-${crypto.randomUUID()}`,
    title: 'Untitled',
    entry_date: todayIn(timezone),
    status: 'draft',
    is_pinned: false,
    is_archived: false,
    word_count: 0,
    version: 0,
    created_at: stamp,
    updated_at: stamp,
    excerpt: '',
    tags: [],
    document: emptyDocument(),
  }
}

export function DiaryNewPage() {
  const { user } = useSession()
  const [entry] = useState(() => blankEntry(user?.timezone ?? 'Asia/Dhaka'))
  return <EntryWriter key={entry.id} entry={entry} />
}

export function DiaryEditorPage() {
  const { id } = useParams<{ id: string }>()
  const [entry, setEntry] = useState<Entry | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!id) return
    let alive = true
    diaryApi
      .get(id)
      .then((loaded) => {
        if (alive) setEntry(loaded)
      })
      .catch((caught) => {
        if (alive) setError(messageFor(caught))
      })
    return () => {
      alive = false
    }
  }, [id])

  if (error) {
    return (
      <div className="mx-auto w-full max-w-[820px] px-5 py-16 md:px-10">
        <p className="eyebrow">Diary</p>
        <h1 className="mt-3 text-[30px] text-ink">This entry did not load.</h1>
        <p role="alert" className="mt-3 text-[13px] text-danger">
          {error}
        </p>
        <Link to="/diary" className="mt-6 inline-block text-[13px] underline underline-offset-4">
          Back to the diary
        </Link>
      </div>
    )
  }

  if (!entry) {
    return <div aria-busy="true" className="min-h-[60vh] bg-paper" />
  }

  return <EntryWriter key={entry.id} entry={entry} />
}

function EntryWriter({ entry: initial }: { entry: Entry }) {
  const navigate = useNavigate()
  const [entry, setEntry] = useState(initial)
  const [title, setTitle] = useState(initial.title)
  const [entryDate, setEntryDate] = useState(initial.entry_date)
  const [status, setStatus] = useState<'draft' | 'published'>(initial.status)
  const [pinned, setPinned] = useState(initial.is_pinned)
  const [archived, setArchived] = useState(initial.is_archived)
  const [tagIds, setTagIds] = useState<string[]>(initial.tags.map((tag) => tag.id))
  const [allTags, setAllTags] = useState<TagWithCount[]>([])
  const [dirtyCount, setDirtyCount] = useState(0)
  const [saving, setSaving] = useState(false)
  const [savedAt, setSavedAt] = useState<Date | null>(
    initial.id.startsWith('new-') ? null : new Date(initial.updated_at),
  )
  const [error, setError] = useState<string | null>(null)
  const [conflict, setConflict] = useState(false)
  const [recovery, setRecovery] = useState<DraftSnapshot | null>(null)
  const [uploading, setUploading] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [versions, setVersions] = useState<VersionSummary[]>([])
  const [deleteOpen, setDeleteOpen] = useState(false)

  const versionRef = useRef(initial.version)
  const dirtyRef = useRef(0)
  const inFlightRef = useRef<Promise<void> | null>(null)
  // A page opened at /diary/new carries a client-side id until the first save
  // turns it into a row. Nothing exists on the server before that.
  const idRef = useRef(initial.id)
  const createdRef = useRef(!initial.id.startsWith('new-'))
  const [created, setCreated] = useState(createdRef.current)
  const draftRef = useRef(initial.id)
  draftRef.current = entry.id
  // The create-and-address change is this editor's own first save, not a
  // recovery from another tab, so it must not offer to restore a draft.
  const skipRecoveryRef = useRef(false)
  const titleField = useRef<HTMLTextAreaElement>(null)
  const metaRef = useRef({ title, entryDate, status, pinned, archived, tagIds })
  metaRef.current = { title, entryDate, status, pinned, archived, tagIds }
  dirtyRef.current = dirtyCount

  const editor = useEditor({
    extensions: EXTENSIONS,
    content: initial.document as unknown as JSONContent,
    editorProps: {
      attributes: {
        class: 'tiptap',
        'aria-label': 'Entry body',
        spellcheck: 'true',
      },
    },
    onUpdate: ({ editor: instance }) => {
      setDirtyCount((count) => count + 1)
      void writeDraft({
        entryId: draftRef.current,
        title: metaRef.current.title,
        document: instance.getJSON() as unknown as Doc,
        version: versionRef.current,
        pending: true,
        savedAt: new Date().toISOString(),
      })
    },
  })

  const dirty = dirtyCount > 0

  useEffect(() => {
    const field = titleField.current
    if (!field) return
    field.style.height = 'auto'
    field.style.height = `${field.scrollHeight}px`
  }, [title])

  const save = useCallback(
    async (keepalive = false): Promise<void> => {
      // One save at a time. A second request started before the first answers
      // carries the same version and loses the race with a 409, and clicking
      // Done starts a save while the page is already leaving. A caller that
      // needs the entry to exist (Done) awaits the save already running, so it
      // never navigates to an id that was not created.
      if (!editor || conflict) return
      const running = inFlightRef.current
      if (running) {
        if (!keepalive) await running
        return
      }

      const meta = metaRef.current
      const document = editor.getJSON() as unknown as Doc
      const titleToSave = meta.title.trim() || 'Untitled'
      const body = {
        title: titleToSave,
        entry_date: meta.entryDate,
        status: meta.status,
        is_pinned: meta.pinned,
        is_archived: meta.archived,
        tag_ids: meta.tagIds,
        document,
      }

      if (keepalive) {
        // The page is going away. A new entry becomes one now so the text is
        // not lost; an existing entry carries its last version with it.
        if (createdRef.current) {
          sendKeepalive(`/diary/entries/${idRef.current}`, {
            ...body,
            version: versionRef.current,
          })
        } else {
          sendKeepalive('/diary/entries', body, 'POST')
        }
        return
      }

      const revision = dirtyRef.current
      const draftKey = draftRef.current
      setSaving(true)
      setError(null)
      const task = (async () => {
        try {
          let target = idRef.current
          let version = versionRef.current
          if (!createdRef.current) {
            const fresh = await diaryApi.create(body)
            idRef.current = fresh.id
            target = fresh.id
            version = fresh.version
            versionRef.current = version
            createdRef.current = true
            setCreated(true)
            setEntry(fresh)
            // The address follows the row without a navigation, which would
            // remount this editor and lose whatever was typed during the save.
            window.history.replaceState(null, '', `/diary/${fresh.id}/edit`)
            skipRecoveryRef.current = true
            await clearDraft(draftKey)
          } else {
            const updated = await diaryApi.update(target, { ...body, version })
            version = updated.version
            versionRef.current = version
            setEntry(updated)
          }
          setSavedAt(new Date())
          setDirtyCount((count) => (count === revision ? 0 : count))
          await writeDraft({
            entryId: target,
            title: titleToSave,
            document,
            version,
            pending: false,
            savedAt: new Date().toISOString(),
          })
        } catch (caught) {
          if (caught instanceof ApiError && caught.detail === 'version_conflict') {
            setConflict(true)
          } else {
            setError(messageFor(caught))
          }
        } finally {
          setSaving(false)
        }
      })()
      inFlightRef.current = task
      try {
        await task
      } finally {
        inFlightRef.current = null
      }
    },
    [conflict, editor],
  )

  useEffect(() => {
    if (!dirty || conflict) return
    const timeout = window.setTimeout(() => void save(), 1500)
    return () => window.clearTimeout(timeout)
  }, [conflict, dirty, dirtyCount, save])

  useEffect(() => {
    const flush = (event: PageTransitionEvent) => {
      // A persisted pagehide is bfcache: the page comes back and keeps saving,
      // so writing now would only leave this editor on a stale version.
      if (event.persisted) return
      if (dirtyRef.current > 0) void save(true)
    }
    window.addEventListener('pagehide', flush)
    return () => {
      window.removeEventListener('pagehide', flush)
      if (dirtyRef.current > 0) void save(true)
    }
  }, [save])

  useEffect(() => {
    if (!dirty || !editor) return
    void writeDraft({
      entryId: entry.id,
      title,
      document: editor.getJSON() as unknown as Doc,
      version: versionRef.current,
      pending: true,
      savedAt: new Date().toISOString(),
    })
  }, [dirty, editor, entry.id, title, entryDate, status, pinned, archived, tagIds, dirtyCount])

  useEffect(() => {
    void diaryApi.tags().then(setAllTags).catch(() => undefined)
  }, [])

  useEffect(() => {
    if (skipRecoveryRef.current) {
      skipRecoveryRef.current = false
      return
    }
    let alive = true
    void readDraft(entry.id).then((snapshot) => {
      if (!alive || !snapshot || !snapshot.pending) return
      if (JSON.stringify(snapshot.document) === JSON.stringify(entry.document)) {
        void clearDraft(entry.id)
        return
      }
      setRecovery(snapshot)
    })
    return () => {
      alive = false
    }
    // Only the version that arrived from the server matters here.
  }, [entry.id, entry.version])

  async function insertImages(files: FileList) {
    if (!editor) return
    setUploading(true)
    setError(null)
    try {
      const assets = await mediaApi.upload(files)
      editor
        .chain()
        .focus()
        .insertContent(
          assets.map((asset) => ({
            type: 'imageBlock',
            attrs: {
              assetId: asset.id,
              widthPct: 100,
              align: 'center',
              caption: '',
              description: '',
            },
          })),
        )
        .run()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setUploading(false)
    }
  }

  async function openHistory() {
    setHistoryOpen(true)
    try {
      const listing = await diaryApi.versions(entry.id)
      setVersions(listing.versions)
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function restoreVersion(version: number) {
    if (!editor) return
    try {
      const restored = await diaryApi.restore(entry.id, version)
      versionRef.current = restored.version
      setEntry(restored)
      setTitle(restored.title)
      setDirtyCount(0)
      setSavedAt(new Date())
      editor.commands.setContent(restored.document as unknown as JSONContent, {
        emitUpdate: false,
      })
      setHistoryOpen(false)
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  function restoreDraft() {
    if (!editor || !recovery) return
    setTitle(recovery.title)
    editor.commands.setContent(recovery.document as unknown as JSONContent, { emitUpdate: false })
    setDirtyCount((count) => count + 1)
    setRecovery(null)
  }

  function discardDraft() {
    void clearDraft(entry.id)
    setRecovery(null)
  }

  async function finish() {
    await save()
    // A page that was never written to has no row to open; it just returns.
    navigate(createdRef.current ? `/diary/${idRef.current}` : '/diary')
  }

  async function deleteEntry() {
    try {
      await diaryApi.remove(entry.id)
      await clearDraft(entry.id)
      navigate('/diary', { replace: true })
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  const savedLabel = conflict
    ? 'Changed elsewhere'
    : saving
      ? 'Saving…'
      : dirty
        ? 'Unsaved changes'
        : savedAt
          ? `Saved ${new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' }).format(savedAt)}`
          : 'Not saved yet'

  return (
    <div className="mx-auto w-full max-w-[900px] px-5 pb-24 pt-6 md:px-10 md:pt-9">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-4">
        <Link
          to="/diary"
          className="inline-flex items-center gap-1.5 text-[12px] text-muted transition-colors hover:text-ink"
        >
          <ArrowLeft size={14} strokeWidth={1.5} aria-hidden="true" />
          Diary
        </Link>
        <div className="flex items-center gap-3">
          <span
            role="status"
            className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted"
          >
            {saving ? <Loader2 size={11} className="animate-spin" aria-hidden="true" /> : null}
            {savedLabel}
          </span>
          {created ? (
            <>
              <button
                type="button"
                onClick={() => void openHistory()}
                className="inline-flex h-8 items-center gap-1.5 px-2 text-[12px] text-muted transition-colors hover:text-ink"
              >
                <History size={14} strokeWidth={1.5} aria-hidden="true" />
                History
              </button>
              <button
                type="button"
                onClick={() => setDeleteOpen(true)}
                className="inline-flex h-8 items-center gap-1.5 px-2 text-[12px] text-muted transition-colors hover:text-danger"
              >
                <Trash2 size={14} strokeWidth={1.5} aria-hidden="true" />
                Delete
              </button>
            </>
          ) : null}
          <button
            type="button"
            onClick={() => void finish()}
            className="inline-flex h-8 items-center border border-field-line px-3 text-[12px] text-ink transition-colors hover:border-ink hover:bg-surface"
          >
            Done
          </button>
        </div>
      </div>

      {conflict ? (
        <div className="mt-4">
          <Toast tone="error" title="This entry changed in another tab">
            <span>
              The saved copy is newer than this page. Reload to keep both versions from being
              overwritten.
            </span>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="ml-2 underline underline-offset-4"
            >
              Reload
            </button>
          </Toast>
        </div>
      ) : null}

      {recovery ? (
        <div className="mt-4">
          <Toast tone="info" title="Unsaved changes were found on this device">
            <span>They survived a closed tab. Restore them, or discard them and keep the saved copy.</span>
            <span className="mt-2 flex gap-4">
              <button type="button" onClick={restoreDraft} className="underline underline-offset-4">
                Recover
              </button>
              <button type="button" onClick={discardDraft} className="underline underline-offset-4">
                Discard
              </button>
            </span>
          </Toast>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="mt-4 text-[13px] leading-snug text-danger">
          {error}
        </p>
      ) : null}

      <textarea
        ref={titleField}
        rows={1}
        value={title}
        onChange={(event) => {
          setTitle(event.target.value)
          setDirtyCount((count) => count + 1)
        }}
        onBlur={() => {
          if (!title.trim()) setTitle('Untitled')
        }}
        aria-label="Entry title"
        placeholder="Title"
        className="display mt-8 w-full resize-none overflow-hidden border-0 bg-transparent p-0 text-[34px] leading-[1.08] text-ink placeholder:text-muted/40 focus:outline-none md:text-[52px]"
      />

      <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3 border-b border-rule pb-4">
        <label className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
          Date
          <input
            type="date"
            value={entryDate}
            onChange={(event) => {
              setEntryDate(event.target.value)
              setDirtyCount((count) => count + 1)
            }}
            className="border-0 bg-transparent font-mono text-[12px] normal-case tracking-normal text-ink focus:outline-none"
          />
        </label>

        <div className="flex items-center border border-rule">
          {(['draft', 'published'] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={status === value}
              onClick={() => {
                setStatus(value)
                setDirtyCount((count) => count + 1)
              }}
              className={
                status === value
                  ? 'bg-ink px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-paper'
                  : 'px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-muted hover:text-ink'
              }
            >
              {value}
            </button>
          ))}
        </div>

        <button
          type="button"
          aria-pressed={pinned}
          onClick={() => {
            setPinned((value) => !value)
            setDirtyCount((count) => count + 1)
          }}
          className={
            pinned
              ? 'inline-flex items-center gap-1.5 text-[12px] text-ochre-text'
              : 'inline-flex items-center gap-1.5 text-[12px] text-muted hover:text-ink'
          }
        >
          <Pin size={13} strokeWidth={1.5} aria-hidden="true" />
          {pinned ? 'Pinned' : 'Pin'}
        </button>

        <button
          type="button"
          aria-pressed={archived}
          onClick={() => {
            setArchived((value) => !value)
            setDirtyCount((count) => count + 1)
          }}
          className={
            archived
              ? 'text-[12px] text-ochre-text'
              : 'text-[12px] text-muted hover:text-ink'
          }
        >
          {archived ? 'Archived' : 'Archive'}
        </button>

        <span className="ml-auto flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
          <Clock3 size={12} strokeWidth={1.5} aria-hidden="true" />
          {readingTime(entry.word_count)} · {entry.word_count} words
        </span>
      </div>

      {allTags.length ? (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">Tags</span>
          {allTags.map((tag) => {
            const active = tagIds.includes(tag.id)
            return (
              <button
                key={tag.id}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setTagIds((ids) =>
                    active ? ids.filter((id) => id !== tag.id) : [...ids, tag.id],
                  )
                  setDirtyCount((count) => count + 1)
                }}
                className={
                  active
                    ? 'border-b border-ochre text-[12px] text-ink'
                    : 'text-[12px] text-muted hover:text-ink'
                }
              >
                {tag.name}
              </button>
            )
          })}
          <Link to="/diary/tags" className="text-[11px] text-muted underline underline-offset-4">
            Manage
          </Link>
        </div>
      ) : null}

      <div className="mt-6">
        {editor ? (
          <>
            <EditorToolbar editor={editor} onImages={(files) => void insertImages(files)} uploading={uploading} />
            <div
              className="note-editor mt-6 min-h-[45vh]"
              onBlur={() => {
                if (dirtyRef.current > 0) void save()
              }}
            >
              <EditorContent editor={editor} />
            </div>
          </>
        ) : null}
      </div>

      <Sheet
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        title="Earlier drafts"
        description="While you write, the text each save replaces is kept about every five minutes. The last twenty drafts are kept."
      >
        {versions.length === 0 ? (
          <p className="text-[13px] leading-relaxed text-muted">
            No earlier drafts yet. One is kept about every five minutes while you write.
          </p>
        ) : (
          <ul className="border-t border-rule">
            {versions.map((version) => (
              <li
                key={version.version}
                className="flex items-center justify-between gap-4 border-b border-rule py-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-[14px] text-ink">{version.title}</p>
                  <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                    {ageLabel(version.created_at)}
                    <span aria-hidden="true"> · </span>
                    <span className="normal-case tracking-normal">
                      {stampLabel(version.created_at)}
                    </span>
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void restoreVersion(version.version)}
                  className="inline-flex items-center gap-1.5 text-[12px] text-ink underline underline-offset-4"
                >
                  <RotateCcw size={13} strokeWidth={1.5} aria-hidden="true" />
                  Restore
                </button>
              </li>
            ))}
          </ul>
        )}
      </Sheet>

      <Dialog
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        title="Delete this entry?"
        description="The entry, its images and its saved versions are removed. This cannot be undone."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteOpen(false)}>
              Keep it
            </Button>
            <Button variant="danger" onClick={() => void deleteEntry()}>
              Delete entry
            </Button>
          </>
        }
      >
        <p className="text-[13px] leading-relaxed text-muted">
          “{entry.title}” · {entry.word_count} words. Images still used only by this entry become
          removable afterwards.
        </p>
      </Dialog>

    </div>
  )
}
