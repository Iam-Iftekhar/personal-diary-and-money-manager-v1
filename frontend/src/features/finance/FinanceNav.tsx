import { NavLink } from 'react-router-dom'

import { cn } from '../../lib/cn'

const TABS = [
  { to: '/finance', label: 'Overview', end: true },
  { to: '/finance/ledger', label: 'Ledger' },
  { to: '/finance/plan', label: 'Plan' },
  { to: '/finance/accounts', label: 'Accounts' },
  { to: '/finance/analytics', label: 'Analytics' },
]

/** The five faces of the money section, as a hairline row of tabs. */
export function FinanceNav() {
  return (
    <nav aria-label="Money sections" className="flex flex-wrap gap-x-6 gap-y-1 border-b border-rule">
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
  )
}
