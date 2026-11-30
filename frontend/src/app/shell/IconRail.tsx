import { LogOut } from 'lucide-react'
import { Link } from 'react-router-dom'

import { ThemeToggle } from '../../design/ThemeToggle'
import { cn } from '../../lib/cn'
import type { Theme } from '../useTheme'
import { NAV_ITEMS, type NavKey } from './nav'

type IconRailProps = {
  active: NavKey
  theme: Theme
  onToggleTheme: () => void
  onSignOut: () => void
  initials: string
}

export function IconRail({ active, theme, onToggleTheme, onSignOut, initials }: IconRailProps) {
  return (
    <nav
      aria-label="Sections"
      className="sticky top-0 hidden h-dvh w-[72px] shrink-0 flex-col items-center border-r border-rule bg-paper py-5 md:flex"
    >
      <Link
        to="/"
        aria-label="Ifty home"
        className="flex h-9 w-9 items-center justify-center border border-rule-strong"
      >
        <span className="font-serif text-[19px] leading-none text-ink">i</span>
      </Link>

      <ul className="mt-9 flex w-full flex-col gap-1">
        {NAV_ITEMS.map((item) => {
          const isActive = item.key === active
          const Icon = item.icon
          const shared = cn(
            'group relative mx-auto flex h-11 w-11 items-center justify-center rounded-sm transition-colors duration-150',
            isActive ? 'text-ochre-text' : 'text-muted hover:bg-sunk hover:text-ink',
          )
          const marker = isActive ? (
            <span aria-hidden="true" className="absolute left-0 top-3 h-6 w-[2px] bg-ochre" />
          ) : null
          const label = (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute left-[50px] z-30 whitespace-nowrap border border-rule bg-surface px-2 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-ink-soft opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100"
            >
              {item.label}
            </span>
          )

          return (
            <li key={item.key} className="relative w-full">
              {marker}
              {item.to ? (
                <Link
                  to={item.to}
                  aria-current={isActive ? 'page' : undefined}
                  aria-label={item.label}
                  className={shared}
                >
                  <Icon size={19} strokeWidth={1.5} aria-hidden="true" />
                  {label}
                </Link>
              ) : (
                <span
                  aria-label={`${item.label} — not built yet`}
                  title="Not built yet"
                  className="mx-auto flex h-11 w-11 cursor-not-allowed items-center justify-center rounded-sm text-muted/40"
                >
                  <Icon size={19} strokeWidth={1.5} aria-hidden="true" />
                </span>
              )}
            </li>
          )
        })}
      </ul>

      <div className="mt-auto flex flex-col items-center gap-3">
        <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        <button
          type="button"
          onClick={onSignOut}
          aria-label="Sign out"
          title="Sign out"
          className="flex h-9 w-9 items-center justify-center rounded-sm text-muted transition-colors hover:bg-sunk hover:text-ink"
        >
          <LogOut size={17} strokeWidth={1.5} aria-hidden="true" />
        </button>
        <Link
          to="/settings/profile"
          aria-label="Your account"
          className="flex h-8 w-8 items-center justify-center border border-rule bg-surface font-serif text-[13px] text-ink"
        >
          {initials}
        </Link>
      </div>
    </nav>
  )
}
