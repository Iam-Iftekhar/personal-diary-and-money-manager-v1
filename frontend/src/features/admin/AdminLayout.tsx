import { NavLink, Outlet } from 'react-router-dom'

import { cn } from '../../lib/cn'

const TABS = [
  { to: '/admin', label: 'Overview', end: true },
  { to: '/admin/users', label: 'People' },
  { to: '/admin/audit', label: 'Audit' },
]

export function AdminLayout() {
  return (
    <div className="mx-auto w-full max-w-[1000px] px-5 pb-16 pt-7 md:px-10 md:pb-20 md:pt-10">
      <p className="eyebrow">Operator</p>
      <h1 className="display mt-3 text-[36px] text-ink md:text-[42px]">Admin</h1>
      <p className="mt-2 max-w-[64ch] text-[13px] leading-relaxed text-muted">
        Accounts, sessions and the audit trail. Counts and metadata only — no diary text,
        amounts or notes cross this boundary.
      </p>

      <nav
        aria-label="Admin sections"
        className="mt-6 flex flex-wrap gap-x-6 gap-y-1 border-b border-rule"
      >
        {TABS.map((tab) => (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              cn(
                '-mb-px border-b pb-3 pt-0.5 font-mono text-[10px] uppercase tracking-[0.14em] transition-colors',
                isActive ? 'border-ink text-ink' : 'border-transparent text-muted hover:text-ink',
              )
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>

      <div className="mt-8">
        <Outlet />
      </div>
    </div>
  )
}
