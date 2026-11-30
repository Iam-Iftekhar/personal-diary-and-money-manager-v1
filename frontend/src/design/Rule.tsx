import { cn } from '../lib/cn'

type RuleProps = {
  label?: string
  className?: string
}

export function Rule({ label, className }: RuleProps) {
  if (!label) {
    return <hr className={cn('hairline', className)} />
  }

  return (
    <div className={cn('flex items-center gap-3', className)}>
      <span className="eyebrow shrink-0">{label}</span>
      <hr className="hairline min-w-0 flex-1" />
    </div>
  )
}
