import { X } from 'lucide-react'
import type { ReactNode } from 'react'

import { cn } from '../lib/cn'

export type ToastTone = 'info' | 'success' | 'error'

const TONES: Record<ToastTone, string> = {
  info: 'border-ochre',
  success: 'border-sage',
  error: 'border-danger',
}

type ToastProps = {
  tone?: ToastTone
  title: string
  children?: ReactNode
  onDismiss?: () => void
  className?: string
}

export function Toast({ tone = 'info', title, children, onDismiss, className }: ToastProps) {
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={cn(
        'flex items-start gap-3 border-l-2 bg-surface py-3 pl-4 pr-2.5',
        'shadow-[0_1px_0_rgba(28,27,23,0.06)]',
        TONES[tone],
        className,
      )}
    >
      <div className="min-w-0 flex-1">
        <p className="text-[13px] font-medium text-ink">{title}</p>
        {children ? (
          <div className="mt-0.5 text-[13px] leading-snug text-muted">{children}</div>
        ) : null}
      </div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss"
          className="rounded-sm p-1 text-muted transition-colors hover:bg-sunk hover:text-ink"
        >
          <X size={14} strokeWidth={1.5} aria-hidden="true" />
        </button>
      ) : null}
    </div>
  )
}
