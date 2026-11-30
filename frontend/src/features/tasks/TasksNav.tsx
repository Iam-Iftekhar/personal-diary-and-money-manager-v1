import { NavLink } from 'react-router-dom'

import { cn } from '../../lib/cn'

const TABS = [
  { to: '/tasks', label: 'Today', end: true },
  { to: '/tasks/week', label: 'Week' },
  { to: '/tasks/all', label: 'All' },
  { to: '/tasks/overdue', label: 'Overdue' },
  { to: '/tasks/done', label: 'Done' },
  { to: '/tasks/categories', label: 'Categories' },
]

/** The five ways to look at the checklist, as a hairline row of tabs. */
export function TasksNav() {
  return (
    <nav aria-label="Task views" className="flex flex-wrap gap-x-6 gap-y-1 border-b border-rule">
      {TABS.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) =>
            cn(
              '-mb-px border-b pb-3 pt-0.5 font-mono text-[10px] uppercase tracking-[0.14em] transition-colors',
              isActive ? 'border-sage text-ink' : 'border-transparent text-muted hover:text-ink',
            )
          }
        >
          {tab.label}
        </NavLink>
      ))}
    </nav>
  )
}
