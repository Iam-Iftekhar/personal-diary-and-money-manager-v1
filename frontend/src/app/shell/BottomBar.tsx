import { Link } from 'react-router-dom'

import { cn } from '../../lib/cn'
import { NAV_ITEMS, type NavKey } from './nav'

type BottomBarProps = {
  active: NavKey
}

export function BottomBar({ active }: BottomBarProps) {
  return (
    <nav
      aria-label="Sections"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-rule bg-paper pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      <ul className="grid grid-cols-5">
        {NAV_ITEMS.map((item) => {
          const isActive = item.key === active
          const Icon = item.icon
          const content = (
            <>
              <Icon size={18} strokeWidth={1.5} aria-hidden="true" />
              <span className="text-[10px] tracking-[0.04em]">{item.label}</span>
            </>
          )
          const shared = cn(
            'flex h-14 w-full flex-col items-center justify-center gap-1 transition-colors',
            isActive ? 'text-ochre-text' : 'text-muted',
          )

          return (
            <li key={item.key}>
              {item.to ? (
                <Link
                  to={item.to}
                  aria-current={isActive ? 'page' : undefined}
                  className={cn(shared, !isActive && 'active:bg-sunk')}
                >
                  {content}
                </Link>
              ) : (
                <span
                  aria-label={`${item.label} — not built yet`}
                  className={cn(shared, 'cursor-not-allowed opacity-45')}
                >
                  {content}
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
