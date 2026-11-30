import { Link, NavLink, Outlet } from 'react-router-dom'

import { useSession } from '../../app/session'
import { cn } from '../../lib/cn'

const SECTIONS = [
  { to: '/settings/profile', label: 'Profile' },
  { to: '/settings/preferences', label: 'Preferences' },
  { to: '/settings/security', label: 'Security' },
  { to: '/settings/data', label: 'Data' },
]

export function SettingsLayout() {
  const { user } = useSession()

  return (
    <div className="mx-auto w-full max-w-[820px] px-5 pb-16 pt-7 md:px-10 md:pb-20 md:pt-10">
      <p className="eyebrow">Account</p>
      <h1 className="display mt-3 text-[36px] text-ink md:text-[42px]">Settings</h1>

      <nav
        aria-label="Settings sections"
        className="mt-7 flex items-center gap-6 overflow-x-auto border-b border-rule"
      >
        {SECTIONS.map((section) => (
          <NavLink
            key={section.to}
            to={section.to}
            className={({ isActive }) =>
              cn(
                '-mb-px shrink-0 border-b-2 pb-3 text-[13px] transition-colors',
                isActive
                  ? 'border-ochre text-ink'
                  : 'border-transparent text-muted hover:text-ink',
              )
            }
          >
            {section.label}
          </NavLink>
        ))}
        {user?.role === 'admin' ? (
          <Link
            to="/admin"
            className="ml-auto shrink-0 pb-3 font-mono text-[10px] uppercase tracking-[0.12em] text-muted underline underline-offset-4 hover:text-ink"
          >
            Operator panel
          </Link>
        ) : null}
      </nav>

      <div className="mt-9">
        <Outlet />
      </div>
    </div>
  )
}
