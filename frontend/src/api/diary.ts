export type Mark = {
  type: 'bold' | 'italic' | 'underline' | 'strike' | 'link' | 'code' | 'highlight'
  attrs?: { href?: string; color?: string }
}

export type BlockNode = {
  type: string
  attrs?: Record<string, unknown>
  content?: BlockNode[]
  text?: string
  marks?: Mark[]
}

export type Doc = {
  type: 'doc'
  schemaVersion: 1
  content: BlockNode[]
}

export type Tag = {
  id: string
  name: string
  color: string | null
}

export type TagWithCount = Tag & { entry_count: number }

export type EntrySummary = {
  id: string
  title: string
  entry_date: string
  status: 'draft' | 'published'
  is_pinned: boolean
  is_archived: boolean
  word_count: number
  version: number
  created_at: string
  updated_at: string
  excerpt: string
  tags: Tag[]
}

export type Entry = EntrySummary & { document: Doc }

export type MediaAsset = {
  id: string
  mime: string
  width: number
  height: number
  byte_size: number
  original_name: string | null
}

export type EntryList = {
  items: EntrySummary[]
  next_cursor: string | null
}

export type CalendarDay = { date: string; count: number }
export type Calendar = { month: string; days: CalendarDay[] }

export type VersionSummary = { version: number; title: string; created_at: string }
export type Version = VersionSummary & { document: Doc }

export type EntryQuery = {
  q?: string
  from?: string
  to?: string
  tag?: string
  pinned?: boolean
  archived?: boolean
  status?: 'draft' | 'published'
  limit?: number
  cursor?: string
}

type Params = Record<string, string | number | boolean | undefined>

function queryString(params: Params): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    search.set(key, String(value))
  }
  const encoded = search.toString()
  return encoded ? `?${encoded}` : ''
}

export function emptyDocument(): Doc {
  return {
    type: 'doc',
    schemaVersion: 1,
    content: [{ type: 'paragraph' }],
  }
}

export const diaryApi = {
  list(query: EntryQuery = {}) {
    return request<EntryList>(`/diary/entries${queryString(query)}`)
  },

  create(body: {
    title: string
    entry_date?: string
    document?: Doc
    status?: 'draft' | 'published'
    is_pinned?: boolean
    is_archived?: boolean
    tag_ids?: string[]
  }) {
    return request<Entry>('/diary/entries', { method: 'POST', body })
  },

  get(id: string) {
    return request<Entry>(`/diary/entries/${id}`)
  },

  update(
    id: string,
    body: {
      title?: string
      entry_date?: string
      document?: Doc
      status?: 'draft' | 'published'
      is_pinned?: boolean
      is_archived?: boolean
      tag_ids?: string[]
      version?: number
    },
  ) {
    return request<Entry>(`/diary/entries/${id}`, { method: 'PATCH', body })
  },

  remove(id: string) {
    return request<void>(`/diary/entries/${id}`, { method: 'DELETE' })
  },

  versions(id: string) {
    return request<{ versions: VersionSummary[] }>(`/diary/entries/${id}/versions`)
  },

  version(id: string, version: number) {
    return request<Version>(`/diary/entries/${id}/versions/${version}`)
  },

  restore(id: string, version: number) {
    return request<Entry>(`/diary/entries/${id}/versions/${version}/restore`, {
      method: 'POST',
    })
  },

  calendar(month?: string) {
    return request<Calendar>(`/diary/calendar${queryString({ month })}`)
  },

  tags() {
    return request<TagWithCount[]>('/diary/tags')
  },

  createTag(body: { name: string; color?: string | null }) {
    return request<Tag>('/diary/tags', { method: 'POST', body })
  },

  updateTag(id: string, body: { name?: string; color?: string | null }) {
    return request<Tag>(`/diary/tags/${id}`, { method: 'PATCH', body })
  },

  removeTag(id: string) {
    return request<void>(`/diary/tags/${id}`, { method: 'DELETE' })
  },
}

import { request, requestForm } from '../api/client'

export const mediaApi = {
  async upload(files: FileList | File[]): Promise<MediaAsset[]> {
    const form = new FormData()
    for (const file of Array.from(files)) {
      form.append('files', file)
    }
    const response = await requestForm<{ assets: MediaAsset[] }>('/media/images', form)
    return response.assets
  },

  remove(id: string) {
    return request<void>(`/media/${id}`, { method: 'DELETE' })
  },

  src(id: string) {
    return `/api/v1/media/${id}`
  },
}

export function formatDay(day: string, options?: Intl.DateTimeFormatOptions): string {
  const [year, month, date] = day.split('-').map(Number)
  if (!year || !month || !date) return day
  return new Intl.DateTimeFormat('en-GB', options ?? { day: 'numeric', month: 'long' }).format(
    new Date(Date.UTC(year, month - 1, date, 12)),
  )
}

export function todayIn(timezone: string): string {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(new Date())
    return parts
  } catch {
    return new Date().toISOString().slice(0, 10)
  }
}
