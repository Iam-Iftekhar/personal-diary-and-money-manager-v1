import { ChevronLeft, ChevronRight, Pin, Plus, Search, Tag as TagIcon } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { messageFor } from '../../api/client'
import {
  diaryApi,
  formatDay,
  todayIn,
  type CalendarDay,
  type EntrySummary,
  type TagWithCount,
} from '../../api/diary'
import { useSession } from '../../app/session'
import { Button } from '../../design/Button'
import { EmptyState } from '../../design/EmptyState'
import { Skeleton } from '../../design/Skeleton'
import { cn } from '../../lib/cn'

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const PAGE_SIZE = 30

function monthParts(month: string): { year: number; mon: number } {
  const [rawYear, rawMonth] = month.split('-')
  return { year: Number(rawYear ?? 0), mon: Number(rawMonth ?? 0) }
}

function monthLabel(month: string): string {
  const { year, mon } = monthParts(month)
  if (!year || !mon) return month
  return new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric' }).format(
    new Date(Date.UTC(year, mon - 1, 1, 12)),
  )
}

function shiftMonth(month: string, delta: number): string {
  const { year, mon } = monthParts(month)
  const shifted = new Date(Date.UTC(year, mon - 1 + delta, 1))
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}`
}

function monthCells(month: string, weekStart: number): Array<string | null> {
  const { year, mon } = monthParts(month)
  const first = new Date(Date.UTC(year, mon - 1, 1))
  const offset = (first.getUTCDay() - weekStart + 7) % 7
  const total = new Date(Date.UTC(year, mon, 0)).getUTCDate()
  const cells: Array<string | null> = Array.from({ length: offset }, () => null)
  for (let day = 1; day <= total; day += 1) {
    cells.push(`${year}-${String(mon).padStart(2, '0')}-${String(day).padStart(2, '0')}`)
  }
  while (cells.length % 7 !== 0) cells.push(null)
  return cells
}

export function DiaryIndexPage() {
  const { user } = useSession()
  const weekStart = user?.week_starts_on ?? 0

  const [month, setMonth] = useState(() =>
    user ? todayIn(user.timezone).slice(0, 7) : new Date().toISOString().slice(0, 7),
  )
  const [day, setDay] = useState<string | null>(null)
  const [tag, setTag] = useState<string | null>(null)
  const [archived, setArchived] = useState(false)
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [items, setItems] = useState<EntrySummary[]>([])
  const [next, setNext] = useState<string | null>(null)
  const [days, setDays] = useState<CalendarDay[]>([])
  const [tags, setTags] = useState<TagWithCount[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const timeout = window.setTimeout(() => setQuery(search.trim()), 280)
    return () => window.clearTimeout(timeout)
  }, [search])

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    Promise.all([
      diaryApi.list({
        q: query || undefined,
        from: day ?? undefined,
        to: day ?? undefined,
        tag: tag ?? undefined,
        archived,
        limit: PAGE_SIZE,
      }),
      diaryApi.calendar(month),
      diaryApi.tags(),
    ])
      .then(([list, calendar, tagList]) => {
        if (!alive) return
        setItems(list.items)
        setNext(list.next_cursor)
        setDays(calendar.days)
        setTags(tagList)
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
  }, [archived, day, month, query, tag])

  const counts = useMemo(() => {
    const map = new Map<string, number>()
    for (const entry of days) map.set(entry.date, entry.count)
    return map
  }, [days])

  const cells = useMemo(() => monthCells(month, weekStart), [month, weekStart])
  const labels = useMemo(() => {
    const rotated = [...WEEKDAYS.slice(weekStart), ...WEEKDAYS.slice(0, weekStart)]
    return rotated
  }, [weekStart])

  async function loadMore() {
    if (!next) return
    try {
      const list = await diaryApi.list({
        q: query || undefined,
        from: day ?? undefined,
        to: day ?? undefined,
        tag: tag ?? undefined,
        archived,
        limit: PAGE_SIZE,
        cursor: next,
      })
      setItems((current) => [...current, ...list.items])
      setNext(list.next_cursor)
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  return (
    <div className="mx-auto w-full max-w-[1180px] px-5 pb-20 pt-7 md:px-10 md:pt-10">
      <header className="flex flex-wrap items-end justify-between gap-5 border-b border-rule pb-7">
        <div>
          <p className="eyebrow">Notebook</p>
          <h1 className="display mt-2 text-[40px] text-ink md:text-[52px]">Diary</h1>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/diary/tags"
            className="inline-flex h-10 items-center gap-1.5 border border-field-line px-3 text-[13px] text-ink transition-colors hover:border-ink hover:bg-surface"
          >
            <TagIcon size={14} strokeWidth={1.5} aria-hidden="true" />
            Tags
          </Link>
          <Link to="/diary/new">
            <Button icon={<Plus size={15} strokeWidth={1.75} aria-hidden="true" />}>
              New entry
            </Button>
          </Link>
        </div>
      </header>

      <div className="mt-8 grid gap-10 lg:grid-cols-[300px_minmax(0,1fr)] lg:gap-14">
        <aside className="self-start lg:sticky lg:top-8">
          <label className="flex items-center gap-2 border-b border-field-line pb-2 focus-within:border-ochre">
            <Search size={15} strokeWidth={1.5} aria-hidden="true" className="text-muted" />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search the diary"
              aria-label="Search the diary"
              className="w-full border-0 bg-transparent p-0 text-[14px] text-ink placeholder:text-muted/60 focus:outline-none"
            />
          </label>

          <section aria-label="Calendar" className="mt-7">
            <div className="flex items-center justify-between">
              <button
                type="button"
                onClick={() => {
                  setMonth((current) => shiftMonth(current, -1))
                  setDay(null)
                }}
                aria-label="Previous month"
                className="flex h-7 w-7 items-center justify-center text-muted transition-colors hover:text-ink"
              >
                <ChevronLeft size={15} strokeWidth={1.5} aria-hidden="true" />
              </button>
              <p className="font-serif text-[16px] text-ink">{monthLabel(month)}</p>
              <button
                type="button"
                onClick={() => {
                  setMonth((current) => shiftMonth(current, 1))
                  setDay(null)
                }}
                aria-label="Next month"
                className="flex h-7 w-7 items-center justify-center text-muted transition-colors hover:text-ink"
              >
                <ChevronRight size={15} strokeWidth={1.5} aria-hidden="true" />
              </button>
            </div>

            <div className="mt-3 grid grid-cols-7 gap-y-1">
              {labels.map((label) => (
                <span
                  key={label}
                  className="pb-1 text-center font-mono text-[9px] uppercase tracking-[0.08em] text-muted"
                >
                  {label.slice(0, 1)}
                </span>
              ))}
              {cells.map((cell, index) => {
                if (!cell) return <span key={`blank-${index}`} />
                const count = counts.get(cell) ?? 0
                const selected = day === cell
                return (
                  <button
                    key={cell}
                    type="button"
                    aria-label={`${formatDay(cell, { day: 'numeric', month: 'long', year: 'numeric' })}${count ? `, ${count} entries` : ''}`}
                    aria-pressed={selected}
                    onClick={() => setDay((current) => (current === cell ? null : cell))}
                    className={cn(
                      'relative mx-auto flex h-8 w-8 items-center justify-center rounded-xs font-mono text-[11px] transition-colors',
                      selected
                        ? 'bg-ink text-paper'
                        : count
                          ? 'text-ink hover:bg-sunk'
                          : 'text-muted/70 hover:bg-sunk hover:text-ink',
                    )}
                  >
                    {Number(cell.slice(-2))}
                    {count && !selected ? (
                      <span
                        aria-hidden="true"
                        className="absolute bottom-1 h-1 w-1 rounded-full bg-ochre"
                      />
                    ) : null}
                  </button>
                )
              })}
            </div>

            {day ? (
              <button
                type="button"
                onClick={() => setDay(null)}
                className="mt-3 inline-flex items-center gap-1.5 text-[11px] text-ochre-text underline underline-offset-4"
              >
                {formatDay(day, { day: 'numeric', month: 'long' })} only — clear
              </button>
            ) : null}
          </section>

          <section aria-label="Tags" className="mt-8 border-t border-rule pt-5">
            <p className="eyebrow">Tags</p>
            {tags.length === 0 ? (
              <p className="mt-2 text-[12px] leading-relaxed text-muted">
                No tags yet. Add one from an entry.
              </p>
            ) : (
              <ul className="mt-2.5 flex flex-wrap gap-x-3 gap-y-1.5">
                {tags.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => setTag((current) => (current === item.id ? null : item.id))}
                      aria-pressed={tag === item.id}
                      className={cn(
                        'text-[12px] transition-colors',
                        tag === item.id
                          ? 'border-b border-ochre text-ink'
                          : 'text-muted hover:text-ink',
                      )}
                    >
                      {item.name}
                      <span className="ml-1 font-mono text-[9px] text-muted">{item.entry_count}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <div className="mt-8 flex items-center justify-between border-t border-rule pt-4">
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
              Archive
            </span>
            <button
              type="button"
              role="switch"
              aria-checked={archived}
              aria-label="Show archived entries"
              onClick={() => setArchived((value) => !value)}
              className={cn(
                'relative h-5 w-9 rounded-xs border transition-colors',
                archived ? 'border-ink bg-ink' : 'border-field-line bg-transparent',
              )}
            >
              <span
                aria-hidden="true"
                className={cn(
                  'absolute top-[3px] h-3 w-3.5 rounded-xs transition-all',
                  archived ? 'left-[18px] bg-paper' : 'left-[3px] bg-muted',
                )}
              />
            </button>
          </div>
        </aside>

        <section aria-label={archived ? 'Archived entries' : 'Entries'}>
          {error ? (
            <p role="alert" className="mb-4 text-[13px] text-danger">
              {error}
            </p>
          ) : null}

          {loading ? (
            <div className="space-y-6 border-t border-rule pt-6">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-6 w-2/3" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-5/6" />
            </div>
          ) : items.length === 0 ? (
            <EmptyState
              title={query || day || tag ? 'Nothing matches that.' : 'The first page is unwritten.'}
              description={
                query || day || tag
                  ? 'Clear a filter, or try a different word. Search reads the body of every entry, not just the title.'
                  : 'An entry can be a paragraph, a photograph with a caption, or a list of what happened. It autosaves as you write.'
              }
              action={
                <Link to="/diary/new">
                  <Button size="sm">Write the first entry</Button>
                </Link>
              }
            />
          ) : (
            <>
              <ul className="border-t border-rule">
                {items.map((entry) => (
                  <li key={entry.id} className="border-b border-rule">
                    <Link
                      to={`/diary/${entry.id}`}
                      className="group grid grid-cols-[64px_minmax(0,1fr)] gap-4 py-5 md:grid-cols-[92px_minmax(0,1fr)] md:gap-6"
                    >
                      <div>
                        <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted">
                          {formatDay(entry.entry_date, { weekday: 'short' })}
                        </p>
                        <p className="numeral mt-0.5 text-[22px] leading-none text-ink">
                          {entry.entry_date.slice(-2)}
                        </p>
                        <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.12em] text-muted">
                          {formatDay(entry.entry_date, { month: 'short' })}
                        </p>
                      </div>

                      <div className="min-w-0">
                        <div className="flex items-start gap-2">
                          {entry.is_pinned ? (
                            <Pin
                              size={12}
                              strokeWidth={1.5}
                              aria-label="Pinned"
                              className="mt-1.5 shrink-0 text-ochre"
                            />
                          ) : null}
                          <h2 className="font-serif text-[21px] leading-snug text-ink transition-colors group-hover:text-ochre-text md:text-[24px]">
                            {entry.title}
                          </h2>
                        </div>
                        <p className="mt-1 line-clamp-2 max-w-[68ch] text-[13px] leading-relaxed text-muted">
                          {entry.excerpt || 'An empty page, for now.'}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted">
                          {entry.status === 'draft' ? <span>Draft</span> : null}
                          {entry.is_archived ? <span>Archived</span> : null}
                          <span>{entry.word_count} words</span>
                          {entry.tags.map((item) => (
                            <span key={item.id}>#{item.name}</span>
                          ))}
                        </div>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>

              {next ? (
                <div className="mt-6">
                  <Button variant="secondary" size="sm" onClick={() => void loadMore()}>
                    Older entries
                  </Button>
                </div>
              ) : null}
            </>
          )}
        </section>
      </div>
    </div>
  )
}
