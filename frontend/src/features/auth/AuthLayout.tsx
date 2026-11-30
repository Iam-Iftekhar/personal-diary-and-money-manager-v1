import { Link, Navigate, Outlet, useLocation } from 'react-router-dom'

import { ThemeToggle } from '../../design/ThemeToggle'
import { useSession } from '../../app/session'
import { useTheme } from '../../app/useTheme'

export function AuthLayout() {
  const { theme, toggleTheme } = useTheme()
  const { user, loading } = useSession()
  const location = useLocation()

  if (!loading && user && location.pathname !== '/auth/mfa') {
    return <Navigate to="/" replace />
  }

  return (
    <div className="flex min-h-dvh flex-col bg-paper text-ink">
      <header className="flex items-center justify-between border-b border-rule px-5 py-4 md:px-10">
        <Link to="/" className="font-serif text-[21px] tracking-[-0.02em] text-ink">
          Ifty
        </Link>
        <ThemeToggle theme={theme} onToggle={toggleTheme} className="-mr-2" />
      </header>

      <main className="flex flex-1 justify-center px-5 py-12 md:py-20">
        <div className="w-full max-w-[420px]">
          <Outlet />
        </div>
      </main>

      <footer className="border-t border-rule px-5 py-4 md:px-10">
        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
          Private by default · your notebook, your entries
        </p>
      </footer>
    </div>
  )
}
