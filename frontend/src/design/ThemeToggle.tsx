import { Moon, Sun } from 'lucide-react'

import { cn } from '../lib/cn'
import type { Theme } from '../app/useTheme'

type ThemeToggleProps = {
  theme: Theme
  onToggle: () => void
  className?: string
}

export function ThemeToggle({ theme, onToggle, className }: ThemeToggleProps) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={theme === 'dark' ? 'Use light appearance' : 'Use dark appearance'}
      className={cn(
        'flex h-9 w-9 items-center justify-center rounded-sm text-muted transition-colors hover:bg-sunk hover:text-ink',
        className,
      )}
    >
      {theme === 'dark' ? (
        <Sun size={17} strokeWidth={1.5} aria-hidden="true" />
      ) : (
        <Moon size={17} strokeWidth={1.5} aria-hidden="true" />
      )}
    </button>
  )
}
