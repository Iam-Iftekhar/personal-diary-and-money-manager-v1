import { twMerge } from 'tailwind-merge'

/**
 * Join class names, resolving Tailwind conflicts so the last one wins.
 *
 * Without this, `cn('bg-ink', 'bg-transparent')` emits both and the winner is
 * decided by stylesheet order rather than by the call site.
 */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return twMerge(parts.filter(Boolean).join(' '))
}
