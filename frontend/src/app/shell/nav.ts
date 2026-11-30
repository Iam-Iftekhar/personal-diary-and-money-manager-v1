import { BookOpen, ListChecks, MoreHorizontal, Sun, Wallet } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

export type NavKey = 'today' | 'diary' | 'money' | 'tasks' | 'more'

export type NavItem = {
  key: NavKey
  label: string
  icon: LucideIcon
  /** Where the section lives once it exists. Sections without a route are not built yet. */
  to?: string
}

export const NAV_ITEMS: NavItem[] = [
  { key: 'today', label: 'Today', icon: Sun, to: '/' },
  { key: 'diary', label: 'Diary', icon: BookOpen, to: '/diary' },
  { key: 'money', label: 'Money', icon: Wallet, to: '/finance' },
  { key: 'tasks', label: 'Tasks', icon: ListChecks, to: '/tasks' },
  { key: 'more', label: 'More', icon: MoreHorizontal, to: '/settings/profile' },
]

export function navKeyForPath(pathname: string): NavKey {
  if (pathname.startsWith('/settings')) return 'more'
  // The operator panel hangs off the same "More" tab as settings.
  if (pathname.startsWith('/admin')) return 'more'
  if (pathname.startsWith('/diary')) return 'diary'
  if (pathname.startsWith('/finance')) return 'money'
  if (pathname.startsWith('/tasks')) return 'tasks'
  return 'today'
}
