import { ArrowLeft, Pencil, Pin } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { messageFor } from '../../api/client'
import { diaryApi, formatDay, type Entry } from '../../api/diary'
import { DocumentView } from './DocumentView'

export function DiaryEntryPage() {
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
        <h1 className="mt-3 text-[30px] text-ink">This page is not here.</h1>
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

  const minutes = Math.max(1, Math.round(entry.word_count / 200))

  return (
    <div className="mx-auto w-full max-w-[1180px] px-5 pb-24 pt-6 md:px-10 md:pt-9">
      <div className="flex items-center justify-between gap-4 border-b border-rule pb-4">
        <Link
          to="/diary"
          className="inline-flex items-center gap-1.5 text-[12px] text-muted transition-colors hover:text-ink"
        >
          <ArrowLeft size={14} strokeWidth={1.5} aria-hidden="true" />
          Diary
        </Link>
        <Link
          to={`/diary/${entry.id}/edit`}
          className="inline-flex h-8 items-center gap-1.5 border border-field-line px-3 text-[12px] text-ink transition-colors hover:border-ink hover:bg-surface"
        >
          <Pencil size={13} strokeWidth={1.5} aria-hidden="true" />
          Edit
        </Link>
      </div>

      <div className="lg:grid lg:grid-cols-[190px_minmax(0,1fr)] lg:gap-12 xl:grid-cols-[220px_minmax(0,720px)_1fr]">
        <aside className="mt-8 self-start border-t border-rule pt-4 lg:sticky lg:top-8 lg:mt-14">
          <p className="eyebrow">{formatDay(entry.entry_date, { weekday: 'long' })}</p>
          <p className="mt-1 font-serif text-[20px] text-ink">
            {formatDay(entry.entry_date, { day: 'numeric', month: 'long', year: 'numeric' })}
          </p>
          <dl className="mt-5 space-y-2.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
            <div className="flex items-baseline justify-between gap-3 border-t border-rule pt-2">
              <dt>Reading</dt>
              <dd className="text-ink-soft">{minutes} min</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-t border-rule pt-2">
              <dt>Words</dt>
              <dd className="numeral text-ink-soft">{entry.word_count}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-t border-rule pt-2">
              <dt>State</dt>
              <dd className="text-ink-soft">
                {entry.is_archived ? 'Archived' : entry.status}
              </dd>
            </div>
          </dl>

          {entry.is_pinned ? (
            <p className="mt-4 inline-flex items-center gap-1.5 text-[11px] text-ochre-text">
              <Pin size={12} strokeWidth={1.5} aria-hidden="true" />
              Pinned to the top
            </p>
          ) : null}

          {entry.tags.length ? (
            <ul className="mt-5 flex flex-wrap gap-x-3 gap-y-1">
              {entry.tags.map((tag) => (
                <li key={tag.id} className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted">
                  #{tag.name}
                </li>
              ))}
            </ul>
          ) : null}
        </aside>

        <article className="mt-8 min-w-0 lg:mt-14">
          <h1 className="display max-w-[18ch] text-[40px] leading-[1.02] text-ink md:text-[54px]">
            {entry.title}
          </h1>
          <div className="mt-3 h-px w-16 bg-ochre" aria-hidden="true" />

          <div className="mt-9">
            <DocumentView document={entry.document} />
          </div>

          <footer className="mt-14 border-t border-rule pt-4">
            <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
              Last saved{' '}
              {new Intl.DateTimeFormat('en-GB', {
                day: 'numeric',
                month: 'short',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
              }).format(new Date(entry.updated_at))}
            </p>
          </footer>
        </article>
      </div>
    </div>
  )
}
