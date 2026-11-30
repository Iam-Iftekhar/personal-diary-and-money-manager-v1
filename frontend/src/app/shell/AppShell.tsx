import { useLocation, useNavigate } from 'react-router-dom'
import type { ReactNode } from 'react'

import { ThemeToggle } from '../../design/ThemeToggle'
import { TaskReminders } from '../../features/tasks/TaskReminders'
import { useSession } from '../session'
import { useTheme } from '../useTheme'
import { BottomBar } from './BottomBar'
import { IconRail } from './IconRail'
import { navKeyForPath } from './nav'

function initialsFor(name: string): string {
  const parts = name.trim().split(/\s+/).slice(0, 2)
  return parts.map((part) => part[0]?.toUpperCase() ?? '').join('') || 'I'
}

export function AppShell({ children }: { children: ReactNode }) {
  const { theme, toggleTheme } = useTheme()
  const { user, signOut } = useSession()
  const location = useLocation()
  const navigate = useNavigate()
  const active = navKeyForPath(location.pathname)

  async function handleSignOut() {
    await signOut()
    navigate('/auth/login', { replace: true })
  }

  return (
    <div className="flex min-h-dvh bg-paper text-ink">
      <IconRail
        active={active}
        theme={theme}
        onToggleTheme={toggleTheme}
        onSignOut={() => void handleSignOut()}
        initials={initialsFor(user?.display_name ?? 'Ifty')}
      />

      <div className="flex min-w-0 flex-1 flex-col pb-[calc(3.5rem+env(safe-area-inset-bottom))] md:pb-0">
        <header className="flex items-center justify-between border-b border-rule px-5 py-3 md:hidden">
          <span className="font-serif text-[19px] tracking-[-0.02em] text-ink">Ifty</span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void handleSignOut()}
              className="flex h-10 items-center px-2 text-[12px] text-muted transition-colors active:text-ink"
            >
              Sign out
            </button>
            <ThemeToggle theme={theme} onToggle={toggleTheme} className="-mr-2" />
          </div>
        </header>

        <TaskReminders />

        {children}
      </div>

      <BottomBar active={active} />
    </div>
  )
}
