import type { ReactNode } from 'react'

import { cn } from '../lib/cn'

type EmptyStateProps = {
  title: string
  description: string
  action?: ReactNode
  className?: string
}

export function EmptyState({ title, description, action, className }: EmptyStateProps) {
  return (
    <div className={cn('border-t border-rule py-10', className)}>
      <p className="font-serif text-[20px] leading-snug text-ink">{title}</p>
      <p className="mt-2 max-w-[52ch] text-sm leading-relaxed text-muted">{description}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  )
}
