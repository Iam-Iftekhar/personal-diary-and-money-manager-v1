import type { Budget } from '../../api/finance'
import { cn } from '../../lib/cn'

/** A 3px rule showing how much of a limit is gone, shared by both budget views. */
export function BudgetBar({ budget }: { budget: Budget }) {
  const shown = Math.min(100, Math.round(budget.ratio * 100))
  return (
    <div aria-hidden="true" className="mt-2 h-[3px] w-full bg-sunk" title={`${shown}% of the limit`}>
      <div
        className={cn(
          'h-full',
          budget.state === 'over' ? 'bg-danger' : budget.state === 'near' ? 'bg-ochre' : 'bg-teal',
        )}
        style={{ width: `${shown}%` }}
      />
    </div>
  )
}
