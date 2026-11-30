/**
 * One IndexedDB snapshot per diary entry.
 *
 * The snapshot is written on every keystroke (debounced by the caller) and
 * marked clean only after a successful save. A crash, a closed tab or an
 * offline period therefore leaves a recoverable copy rather than a lost draft.
 */

import type { Doc } from '../api/diary'

const DB_NAME = 'ifty-diary'
const STORE = 'drafts'
const DB_VERSION = 1

export type DraftSnapshot = {
  entryId: string
  title: string
  document: Doc
  version: number
  pending: boolean
  savedAt: string
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('IndexedDB is unavailable'))
      return
    }
    const open = indexedDB.open(DB_NAME, DB_VERSION)
    open.onupgradeneeded = () => {
      const db = open.result
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: 'entryId' })
      }
    }
    open.onsuccess = () => resolve(open.result)
    open.onerror = () => reject(open.error ?? new Error('IndexedDB failed to open'))
  })
}

export async function readDraft(entryId: string): Promise<DraftSnapshot | null> {
  try {
    const db = await openDb()
    return await new Promise<DraftSnapshot | null>((resolve, reject) => {
      const request = db.transaction(STORE, 'readonly').objectStore(STORE).get(entryId)
      request.onsuccess = () => resolve((request.result as DraftSnapshot | undefined) ?? null)
      request.onerror = () => reject(request.error)
    })
  } catch {
    return null
  }
}

export async function writeDraft(snapshot: DraftSnapshot): Promise<void> {
  try {
    const db = await openDb()
    await new Promise<void>((resolve, reject) => {
      const request = db.transaction(STORE, 'readwrite').objectStore(STORE).put(snapshot)
      request.onsuccess = () => resolve()
      request.onerror = () => reject(request.error)
    })
  } catch {
    // A browser with IndexedDB disabled still has autosave; only recovery is lost.
  }
}

export async function clearDraft(entryId: string): Promise<void> {
  try {
    const db = await openDb()
    await new Promise<void>((resolve, reject) => {
      const request = db.transaction(STORE, 'readwrite').objectStore(STORE).delete(entryId)
      request.onsuccess = () => resolve()
      request.onerror = () => reject(request.error)
    })
  } catch {
    // Nothing to clear.
  }
}
